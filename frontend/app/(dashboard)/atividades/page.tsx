"use client";

import React, { useState, useEffect, useCallback, useMemo, useRef } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { ActivityTable } from "@/components/ActivityTable";
import {
  ActivityFiltersSidebar,
  ActiveFilterChips,
  ActiveFilterChipItem,
  MONTH_OPTIONS,
  isPeriodRangeInverted,
  isValidFilterYear,
} from "@/components/atividades/ActivityFiltersSidebar";
import { ActivitySummaryStrip } from "@/components/atividades/ActivitySummaryStrip";
import {
  exportFilteredAtividadesExcel,
  fetchPaginatedAtividades,
  ActivityKpis,
  ActivitySortDirection,
  ActivitySortField,
  Atividade,
} from "@/lib/api";
import {
  AlertTriangle,
  Download,
  Loader2,
  RefreshCw,
} from "lucide-react";

const EMPTY_KPIS: ActivityKpis = {
  total: 0,
  concluidas: 0,
  atrasadas: 0,
  em_andamento: 0,
  a_iniciar: 0,
};

const STATUS_LABELS: Record<string, string> = {
  pending: "A Iniciar",
  warn: "Em andamento",
  ok: "Concluído",
  late: "Atrasado",
};

const MONTH_NAME_BY_VALUE: Record<string, string> = Object.fromEntries(
  MONTH_OPTIONS.map((m) => [m.value, m.label])
);

function parseLegacyPeriodParam(
  rawMonth: string | null,
  rawYear: string | null
): { ano: string; mes: string } {
  const year = (rawYear || "").trim();
  const month = (rawMonth || "").trim();

  if (year) {
    const cleanMonth = month ? String(Number.parseInt(month, 10) || "") : "";
    return { ano: year, mes: cleanMonth };
  }

  if (month.includes("-")) {
    const [y, m] = month.split("-");
    return {
      ano: (y || "").trim(),
      mes: m ? String(Number.parseInt(m, 10) || "") : "",
    };
  }

  return { ano: "", mes: "" };
}

function formatPeriodChipLabel(prefix: string, ano: string, mes: string): string {
  if (mes && MONTH_NAME_BY_VALUE[mes]) {
    return `${prefix}: ${MONTH_NAME_BY_VALUE[mes]}/${ano}`;
  }
  return `${prefix}: ${ano}`;
}

function normalizeMultiParam(
  rawValues: string[],
  splitCommas = false
): string[] {
  const result: string[] = [];
  const seen = new Set<string>();
  for (const raw of rawValues) {
    const parts = splitCommas ? raw.split(",") : [raw];
    for (const part of parts) {
      const cleaned = part.trim();
      if (!cleaned) continue;
      const lower = cleaned.toLowerCase();
      if (lower === "todos" || lower === "todas") continue;
      if (!seen.has(lower)) {
        seen.add(lower);
        result.push(cleaned);
      }
    }
  }
  return result;
}

const VALID_SORT_FIELDS = new Set<ActivitySortField>([
  "projeto",
  "mrae",
  "instrument",
  "atividade",
  "sei_number",
  "sei_2",
  "object_summary",
  "responsavel",
  "data_inicio",
  "data_fim",
  "arpe_entry_date",
  "arpe_final_date",
  "status",
  "nature",
]);

function parseSortFieldParam(raw: string | null): ActivitySortField | "" {
  if (!raw) return "";
  const cleaned = raw.trim() as ActivitySortField;
  return VALID_SORT_FIELDS.has(cleaned) ? cleaned : "";
}

function parseSortDirParam(raw: string | null): ActivitySortDirection {
  return raw?.trim().toLowerCase() === "asc" ? "asc" : "desc";
}

interface UrlFilterOverrides {
  mrae?: string;
  instrumento?: string[];
  ano_inicial?: string;
  mes_inicial?: string;
  ano_final?: string;
  mes_final?: string;
  executor?: string[];
  project?: string;
  status?: string[];
  natureza?: string[];
  prazo?: string;
  responsavel?: string;
  search?: string;
  sort_by?: ActivitySortField | "";
  sort_dir?: ActivitySortDirection;
}

export default function AtividadesPage() {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const rawSearchParamsKey = searchParams.toString();
  const [pendingNav, setPendingNav] = useState<{
    from: string;
    qs: string;
  } | null>(null);
  const searchParamsKey =
    pendingNav && pendingNav.from === rawSearchParamsKey
      ? pendingNav.qs
      : rawSearchParamsKey;

  // Fonte única de verdade via URL (compartilhável e reativa a cliques vindos da Visão geral)
  const parsedUrlFilters = useMemo(() => {
    const params = new URLSearchParams(searchParamsKey);
    const parsedStart = parseLegacyPeriodParam(
      params.get("mes_inicial"),
      params.get("ano_inicial")
    );
    const parsedEnd = parseLegacyPeriodParam(
      params.get("mes_final"),
      params.get("ano_final")
    );
    return {
      mrae: params.get("mrae") || "todos",
      instrumentos: normalizeMultiParam(params.getAll("instrumento")),
      anoInicial: parsedStart.ano,
      mesInicial: parsedStart.mes,
      anoFinal: parsedEnd.ano,
      mesFinal: parsedEnd.mes,
      executores: normalizeMultiParam([
        ...params.getAll("executor"),
        ...params.getAll("coordenadoria"),
      ]),
      project: params.get("project") || "todos",
      statuses: normalizeMultiParam(params.getAll("status"), true),
      naturezas: normalizeMultiParam(params.getAll("natureza")),
      prazo: params.get("prazo") || "todos",
      responsavel: params.get("responsavel") || "",
      activityId: params.get("activity_id") || "",
      search: params.get("search") || params.get("activity_search") || "",
      sortBy: parseSortFieldParam(params.get("sort_by")),
      sortDir: parseSortDirParam(params.get("sort_dir")),
    };
  }, [searchParamsKey]);

  const selectedMrae = parsedUrlFilters.mrae;
  const selectedInstrumentos = parsedUrlFilters.instrumentos;
  const urlAnoInicial = parsedUrlFilters.anoInicial;
  const selectedMesInicial = parsedUrlFilters.mesInicial;
  const urlAnoFinal = parsedUrlFilters.anoFinal;
  const selectedMesFinal = parsedUrlFilters.mesFinal;
  const selectedExecutores = parsedUrlFilters.executores;
  const selectedProject = parsedUrlFilters.project;
  const selectedStatuses = parsedUrlFilters.statuses;
  const selectedNaturezas = parsedUrlFilters.naturezas;
  const selectedPrazo = parsedUrlFilters.prazo;
  const selectedResponsavel = parsedUrlFilters.responsavel;
  const activityIdParam = parsedUrlFilters.activityId;
  const urlSearch = parsedUrlFilters.search;
  const selectedSortBy = parsedUrlFilters.sortBy;
  const selectedSortDir = parsedUrlFilters.sortDir;

  const [searchDraft, setSearchDraft] = useState<string | null>(null);
  const searchInput = searchDraft ?? urlSearch;
  const [debouncedSearch, setDebouncedSearch] = useState(urlSearch);
  const [anoInicialDraft, setAnoInicialDraft] = useState<string | null>(null);
  const [mesInicialDraft, setMesInicialDraft] = useState<string | null>(null);
  const [anoFinalDraft, setAnoFinalDraft] = useState<string | null>(null);
  const [mesFinalDraft, setMesFinalDraft] = useState<string | null>(null);
  const anoInicialInput = anoInicialDraft ?? urlAnoInicial;
  const mesInicialInput = mesInicialDraft ?? selectedMesInicial;
  const anoFinalInput = anoFinalDraft ?? urlAnoFinal;
  const mesFinalInput = mesFinalDraft ?? selectedMesFinal;
  const periodInverted = isPeriodRangeInverted(
    anoInicialInput,
    mesInicialInput,
    anoFinalInput,
    mesFinalInput
  );
  const [page, setPage] = useState(1);
  const [total, setTotal] = useState(0);
  const [atividades, setAtividades] = useState<Atividade[]>([]);
  const [kpis, setKpis] = useState<ActivityKpis>(EMPTY_KPIS);
  const [projetos, setProjetos] = useState<string[]>([]);
  const [mraes, setMraes] = useState<string[]>([]);
  const [instrumentos, setInstrumentos] = useState<string[]>([]);
  const [executores, setExecutores] = useState<string[]>([]);
  const [statuses, setStatuses] = useState<string[]>([]);
  const [naturezas, setNaturezas] = useState<string[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [exporting, setExporting] = useState(false);
  const [exportError, setExportError] = useState<string | null>(null);
  const [reloadNonce, setReloadNonce] = useState(0);
  const latestRequestId = useRef(0);

  const limit = 15;

  // Debounce de 300ms apenas para o input textual
  useEffect(() => {
    const handler = setTimeout(() => {
      setDebouncedSearch((prev) => {
        if (prev !== searchInput) {
          setPage(1);
        }
        return searchInput;
      });
    }, 300);
    return () => clearTimeout(handler);
  }, [searchInput]);

  const updateUrlFilters = useCallback(
    (overrides: UrlFilterOverrides) => {
      const next = new URLSearchParams();
      const mergedMrae = overrides.mrae ?? selectedMrae;
      const mergedInstrumentos = normalizeMultiParam(
        overrides.instrumento ?? selectedInstrumentos
      );
      const mergedAnoInicial = overrides.ano_inicial ?? urlAnoInicial;
      const mergedMesInicial = overrides.mes_inicial ?? selectedMesInicial;
      const mergedAnoFinal = overrides.ano_final ?? urlAnoFinal;
      const mergedMesFinal = overrides.mes_final ?? selectedMesFinal;
      const mergedExecutores = normalizeMultiParam(
        overrides.executor ?? selectedExecutores
      );
      const mergedProject = overrides.project ?? selectedProject;
      const mergedStatuses = normalizeMultiParam(
        overrides.status ?? selectedStatuses,
        true
      );
      const mergedNaturezas = normalizeMultiParam(
        overrides.natureza ?? selectedNaturezas
      );
      const mergedPrazo = overrides.prazo ?? selectedPrazo;
      const mergedResponsavel = overrides.responsavel ?? selectedResponsavel;
      const mergedSearch = overrides.search ?? searchInput;
      const mergedSortBy = overrides.sort_by ?? selectedSortBy;
      const mergedSortDir = overrides.sort_dir ?? selectedSortDir;

      if (mergedMrae && mergedMrae !== "todos") next.set("mrae", mergedMrae);
      for (const inst of mergedInstrumentos) {
        next.append("instrumento", inst);
      }
      if (mergedAnoInicial && isValidFilterYear(mergedAnoInicial)) {
        next.set("ano_inicial", mergedAnoInicial);
        if (mergedMesInicial) next.set("mes_inicial", mergedMesInicial);
      }
      if (mergedAnoFinal && isValidFilterYear(mergedAnoFinal)) {
        next.set("ano_final", mergedAnoFinal);
        if (mergedMesFinal) next.set("mes_final", mergedMesFinal);
      }
      for (const exec of mergedExecutores) {
        next.append("executor", exec);
      }
      if (mergedProject && mergedProject !== "todos") {
        next.set("project", mergedProject);
      }
      for (const st of mergedStatuses) {
        next.append("status", st);
      }
      for (const nat of mergedNaturezas) {
        next.append("natureza", nat);
      }
      if (mergedPrazo && mergedPrazo !== "todos") next.set("prazo", mergedPrazo);
      if (mergedResponsavel) next.set("responsavel", mergedResponsavel);
      if (mergedSearch.trim()) next.set("search", mergedSearch.trim());
      if (mergedSortBy) {
        next.set("sort_by", mergedSortBy);
        next.set("sort_dir", mergedSortDir);
      }

      setPage(1);
      const qs = next.toString();
      setPendingNav({ from: rawSearchParamsKey, qs });
      router.replace(qs ? `${pathname}?${qs}` : pathname, { scroll: false });
    },
    [
      pathname,
      rawSearchParamsKey,
      router,
      selectedMrae,
      selectedInstrumentos,
      urlAnoInicial,
      selectedMesInicial,
      urlAnoFinal,
      selectedMesFinal,
      selectedExecutores,
      selectedProject,
      selectedStatuses,
      selectedNaturezas,
      selectedPrazo,
      selectedResponsavel,
      searchInput,
      selectedSortBy,
      selectedSortDir,
    ]
  );

  useEffect(() => {
    if (periodInverted) {
      latestRequestId.current += 1;
      return;
    }

    const requestId = latestRequestId.current + 1;
    latestRequestId.current = requestId;

    const queryPromise = (async () => {
      setLoading(true);
      setError(null);
      const data = await fetchPaginatedAtividades({
        page,
        limit,
        activityId: activityIdParam,
        search: activityIdParam ? "" : debouncedSearch,
        mrae: selectedMrae,
        instrumento: selectedInstrumentos,
        ano_inicial: urlAnoInicial,
        mes_inicial: urlAnoInicial ? selectedMesInicial : "",
        ano_final: urlAnoFinal,
        mes_final: urlAnoFinal ? selectedMesFinal : "",
        executor: selectedExecutores,
        project: selectedProject,
        status: selectedStatuses,
        natureza: selectedNaturezas,
        prazo: selectedPrazo,
        responsavel: selectedResponsavel,
        sort_by: selectedSortBy,
        sort_dir: selectedSortBy ? selectedSortDir : "",
      });

      if (activityIdParam && data.total === 0 && urlSearch) {
        return fetchPaginatedAtividades({
          page: 1,
          limit,
          search: urlSearch,
          responsavel: selectedResponsavel,
        });
      }
      return data;
    })();

    queryPromise
      .then((data) => {
        if (requestId !== latestRequestId.current) return;
        setAtividades(data.activities);
        setTotal(data.total);
        setKpis(data.kpis);
        setProjetos(data.projetos);
        setMraes(data.mraes);
        setInstrumentos(data.instrumentos);
        setExecutores(data.executores);
        setStatuses(data.statuses);
        setNaturezas(data.naturezas);
      })
      .catch((err) => {
        if (requestId !== latestRequestId.current) return;
        const msg =
          err instanceof Error ? err.message : "Erro ao carregar atividades";
        setError(msg);
        setAtividades([]);
      })
      .finally(() => {
        if (requestId !== latestRequestId.current) return;
        setLoading(false);
      });
  }, [
    page,
    debouncedSearch,
    selectedMrae,
    selectedInstrumentos,
    urlAnoInicial,
    selectedMesInicial,
    urlAnoFinal,
    selectedMesFinal,
    periodInverted,
    selectedExecutores,
    selectedProject,
    selectedStatuses,
    selectedNaturezas,
    selectedPrazo,
    selectedResponsavel,
    selectedSortBy,
    selectedSortDir,
    activityIdParam,
    urlSearch,
    reloadNonce,
  ]);

  const handleAnoInicialChange = useCallback(
    (rawVal: string) => {
      const cleaned = rawVal.replace(/[^\d]/g, "").slice(0, 4);
      const preservedMonth = cleaned ? (mesInicialDraft ?? selectedMesInicial) : "";

      if (isValidFilterYear(cleaned)) {
        setAnoInicialDraft(null);
        setMesInicialDraft(null);
        updateUrlFilters({
          ano_inicial: cleaned,
          mes_inicial: preservedMonth,
        });
      } else {
        setAnoInicialDraft(cleaned || null);
        setMesInicialDraft(cleaned ? preservedMonth : null);
        if (urlAnoInicial || selectedMesInicial) {
          updateUrlFilters({ ano_inicial: "", mes_inicial: "" });
        }
      }
    },
    [mesInicialDraft, selectedMesInicial, updateUrlFilters, urlAnoInicial]
  );

  const handleClearAnoInicial = useCallback(() => {
    setAnoInicialDraft(null);
    setMesInicialDraft(null);
    updateUrlFilters({ ano_inicial: "", mes_inicial: "" });
  }, [updateUrlFilters]);

  const handleMesInicialChange = useCallback(
    (val: string) => {
      setMesInicialDraft(null);
      updateUrlFilters({ mes_inicial: val });
    },
    [updateUrlFilters]
  );

  const handleAnoFinalChange = useCallback(
    (rawVal: string) => {
      const cleaned = rawVal.replace(/[^\d]/g, "").slice(0, 4);
      const preservedMonth = cleaned ? (mesFinalDraft ?? selectedMesFinal) : "";

      if (isValidFilterYear(cleaned)) {
        setAnoFinalDraft(null);
        setMesFinalDraft(null);
        updateUrlFilters({
          ano_final: cleaned,
          mes_final: preservedMonth,
        });
      } else {
        setAnoFinalDraft(cleaned || null);
        setMesFinalDraft(cleaned ? preservedMonth : null);
        if (urlAnoFinal || selectedMesFinal) {
          updateUrlFilters({ ano_final: "", mes_final: "" });
        }
      }
    },
    [mesFinalDraft, selectedMesFinal, updateUrlFilters, urlAnoFinal]
  );

  const handleClearAnoFinal = useCallback(() => {
    setAnoFinalDraft(null);
    setMesFinalDraft(null);
    updateUrlFilters({ ano_final: "", mes_final: "" });
  }, [updateUrlFilters]);

  const handleMesFinalChange = useCallback(
    (val: string) => {
      setMesFinalDraft(null);
      updateUrlFilters({ mes_final: val });
    },
    [updateUrlFilters]
  );

  const handleProjectChange = useCallback(
    (nextProject: string) => {
      // Ao alternar de aba (Concessão <-> Água), limpa Instrumento para evitar conflito de contrato entre abas
      const shouldResetInstrumento =
        selectedInstrumentos.length > 0 &&
        nextProject.toLowerCase() !== selectedProject.toLowerCase();
      updateUrlFilters({
        project: nextProject,
        ...(shouldResetInstrumento ? { instrumento: [] } : {}),
      });
    },
    [selectedInstrumentos.length, selectedProject, updateUrlFilters]
  );

  const handleToggleStatus = useCallback(
    (statusKey: string) => {
      const lower = statusKey.toLowerCase();
      const exists = selectedStatuses.some((s) => s.toLowerCase() === lower);
      const nextStatuses = exists
        ? selectedStatuses.filter((s) => s.toLowerCase() !== lower)
        : [...selectedStatuses, statusKey];
      updateUrlFilters({ status: nextStatuses });
    },
    [selectedStatuses, updateUrlFilters]
  );

  const handleClearPeriod = useCallback(() => {
    setAnoInicialDraft(null);
    setMesInicialDraft(null);
    setAnoFinalDraft(null);
    setMesFinalDraft(null);
    updateUrlFilters({
      ano_inicial: "",
      mes_inicial: "",
      ano_final: "",
      mes_final: "",
    });
  }, [updateUrlFilters]);

  const resetFilters = useCallback(() => {
    setSearchDraft(null);
    setDebouncedSearch("");
    setAnoInicialDraft(null);
    setMesInicialDraft(null);
    setAnoFinalDraft(null);
    setMesFinalDraft(null);
    setPendingNav({ from: rawSearchParamsKey, qs: "" });
    setPage(1);
    router.replace(pathname, { scroll: false });
  }, [pathname, rawSearchParamsKey, router]);

  const handleSearchChange = useCallback(
    (val: string) => {
      setPage(1);
      if (!val) {
        setSearchDraft(null);
        setDebouncedSearch("");
        if (urlSearch) {
          updateUrlFilters({ search: "" });
        }
        return;
      }
      setSearchDraft(val);
    },
    [updateUrlFilters, urlSearch]
  );

  const activeChips = useMemo<ActiveFilterChipItem[]>(() => {
    const chips: ActiveFilterChipItem[] = [];
    if (selectedProject !== "todos") {
      chips.push({
        key: "project",
        label: `Aba/Projeto: ${selectedProject}`,
        onRemove: () => handleProjectChange("todos"),
      });
    }
    if (selectedMrae !== "todos") {
      chips.push({
        key: "mrae",
        label: `MRAE: ${selectedMrae}`,
        onRemove: () => updateUrlFilters({ mrae: "todos" }),
      });
    }
    for (const inst of selectedInstrumentos) {
      chips.push({
        key: `instrumento:${inst}`,
        label: `Instrumento: ${inst}`,
        onRemove: () =>
          updateUrlFilters({
            instrumento: selectedInstrumentos.filter(
              (item) => item.toLowerCase() !== inst.toLowerCase()
            ),
          }),
      });
    }
    if (urlAnoInicial) {
      chips.push({
        key: "periodo_inicial",
        label: formatPeriodChipLabel("Início", urlAnoInicial, selectedMesInicial),
        onRemove: handleClearAnoInicial,
      });
    }
    if (urlAnoFinal) {
      chips.push({
        key: "periodo_final",
        label: formatPeriodChipLabel("Fim", urlAnoFinal, selectedMesFinal),
        onRemove: handleClearAnoFinal,
      });
    }
    for (const exec of selectedExecutores) {
      chips.push({
        key: `executor:${exec}`,
        label: `Executor: ${exec}`,
        onRemove: () =>
          updateUrlFilters({
            executor: selectedExecutores.filter(
              (item) => item.toLowerCase() !== exec.toLowerCase()
            ),
          }),
      });
    }
    for (const st of selectedStatuses) {
      chips.push({
        key: `status:${st}`,
        label: `Status: ${STATUS_LABELS[st] ?? st}`,
        onRemove: () =>
          updateUrlFilters({
            status: selectedStatuses.filter(
              (item) => item.toLowerCase() !== st.toLowerCase()
            ),
          }),
      });
    }
    for (const nat of selectedNaturezas) {
      chips.push({
        key: `natureza:${nat}`,
        label: `Natureza: ${nat}`,
        onRemove: () =>
          updateUrlFilters({
            natureza: selectedNaturezas.filter(
              (item) => item.toLowerCase() !== nat.toLowerCase()
            ),
          }),
      });
    }
    if (selectedPrazo !== "todos") {
      chips.push({
        key: "prazo",
        label: `Prazo: próximos ${selectedPrazo} dias`,
        onRemove: () => updateUrlFilters({ prazo: "todos" }),
      });
    }
    if (selectedResponsavel) {
      chips.push({
        key: "responsavel",
        label: `Área: ${selectedResponsavel}`,
        onRemove: () => updateUrlFilters({ responsavel: "" }),
      });
    }
    if (searchInput.trim()) {
      chips.push({
        key: "search",
        label: `Busca: "${searchInput.trim()}"`,
        onRemove: () => {
          setSearchDraft(null);
          setDebouncedSearch("");
          updateUrlFilters({ search: "" });
        },
      });
    }
    return chips;
  }, [
    selectedProject,
    selectedMrae,
    selectedInstrumentos,
    urlAnoInicial,
    selectedMesInicial,
    urlAnoFinal,
    selectedMesFinal,
    selectedExecutores,
    selectedStatuses,
    selectedNaturezas,
    selectedPrazo,
    selectedResponsavel,
    searchInput,
    handleProjectChange,
    handleClearAnoInicial,
    handleClearAnoFinal,
    updateUrlFilters,
  ]);

  const hasActiveFilters =
    activeChips.length > 0 ||
    Boolean(activityIdParam) ||
    Boolean(anoInicialInput) ||
    Boolean(mesInicialInput) ||
    Boolean(anoFinalInput) ||
    Boolean(mesFinalInput);

  const effectiveLoading = periodInverted ? false : loading;
  const effectiveError = periodInverted ? null : error;
  const effectiveAtividades = periodInverted ? [] : atividades;
  const effectiveTotal = periodInverted ? 0 : total;
  const effectiveKpis = periodInverted ? EMPTY_KPIS : kpis;

  const handleExportExcel = useCallback(async () => {
    if (exporting || periodInverted) return;
    setExporting(true);
    setExportError(null);
    try {
      await exportFilteredAtividadesExcel({
        activityId: activityIdParam,
        search: activityIdParam ? "" : searchInput.trim(),
        mrae: selectedMrae,
        instrumento: selectedInstrumentos,
        ano_inicial: urlAnoInicial,
        mes_inicial: urlAnoInicial ? selectedMesInicial : "",
        ano_final: urlAnoFinal,
        mes_final: urlAnoFinal ? selectedMesFinal : "",
        executor: selectedExecutores,
        project: selectedProject,
        status: selectedStatuses,
        natureza: selectedNaturezas,
        prazo: selectedPrazo,
        responsavel: selectedResponsavel,
        sort_by: selectedSortBy,
        sort_dir: selectedSortBy ? selectedSortDir : "",
      });
    } catch (err) {
      const msg =
        err instanceof Error
          ? err.message
          : "Não foi possível gerar o arquivo Excel.";
      setExportError(msg);
    } finally {
      setExporting(false);
    }
  }, [
    activityIdParam,
    exporting,
    periodInverted,
    searchInput,
    selectedExecutores,
    selectedInstrumentos,
    selectedMesFinal,
    selectedMesInicial,
    selectedMrae,
    selectedPrazo,
    selectedProject,
    selectedResponsavel,
    selectedSortBy,
    selectedSortDir,
    selectedStatuses,
    selectedNaturezas,
    urlAnoFinal,
    urlAnoInicial,
  ]);

  const availableProjects = useMemo(() => {
    const base =
      projetos.length > 0
        ? projetos
        : ["Concessão", "Água", "Extra - contratuais"];
    const orderRank = (name: string) => {
      const norm = name
        .normalize("NFD")
        .replace(/[\u0300-\u036f]/g, "")
        .trim()
        .toLowerCase();
      if (norm === "concessao") return 0;
      if (norm === "agua") return 1;
      if (norm.includes("extra")) return 2;
      return 3;
    };
    return [...base].sort((a, b) => {
      const diff = orderRank(a) - orderRank(b);
      if (diff !== 0) return diff;
      return a.localeCompare(b, "pt-BR");
    });
  }, [projetos]);

  return (
    <div className="flex flex-col lg:flex-row gap-5 items-start">
      {/* Barra Lateral de Filtros */}
      <ActivityFiltersSidebar
        filters={{
          search: searchInput,
          mrae: selectedMrae,
          instrumento: selectedInstrumentos,
          anoInicial: anoInicialInput,
          mesInicial: mesInicialInput,
          anoFinal: anoFinalInput,
          mesFinal: mesFinalInput,
          executor: selectedExecutores,
          status: selectedStatuses,
          natureza: selectedNaturezas,
          prazo: selectedPrazo,
          project: selectedProject,
          responsavel: selectedResponsavel,
        }}
        projetos={availableProjects}
        mraes={mraes}
        instrumentos={instrumentos}
        executores={executores}
        statuses={statuses}
        naturezas={naturezas}
        hasActiveFilters={hasActiveFilters}
        periodInvertedError={periodInverted}
        onSearchChange={handleSearchChange}
        onProjectChange={handleProjectChange}
        onMraeChange={(val) => updateUrlFilters({ mrae: val })}
        onInstrumentoChange={(val) => updateUrlFilters({ instrumento: val })}
        onAnoInicialChange={handleAnoInicialChange}
        onClearAnoInicial={handleClearAnoInicial}
        onMesInicialChange={handleMesInicialChange}
        onAnoFinalChange={handleAnoFinalChange}
        onClearAnoFinal={handleClearAnoFinal}
        onMesFinalChange={handleMesFinalChange}
        onClearPeriod={handleClearPeriod}
        onExecutorChange={(val) => updateUrlFilters({ executor: val })}
        onStatusChange={(val) => updateUrlFilters({ status: val })}
        onNaturezaChange={(val) => updateUrlFilters({ natureza: val })}
        onClearAll={resetFilters}
      />

      {/* Área Principal: Seletor de Tabela (Concessão / Água) + Exportação + Faixa Compacta de 5 KPIs + Chips + Tabela */}
      <div className="flex-1 min-w-0 w-full flex flex-col gap-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div
            role="tablist"
            aria-label="Selecionar tabela da planilha"
            className="inline-flex flex-wrap items-center gap-1.5 rounded-xl border border-line/40 bg-panel p-1"
          >
            <button
              type="button"
              role="tab"
              aria-selected={selectedProject === "todos"}
              onClick={() => handleProjectChange("todos")}
              className={`font-sans text-[12.5px] font-semibold px-3.5 py-1.5 rounded-lg transition-all cursor-pointer ${
                selectedProject === "todos"
                  ? "bg-teal text-white shadow-sm"
                  : "text-ink-soft hover:text-ink hover:bg-line/15"
              }`}
            >
              Todas as tabelas
            </button>
            {availableProjects.map((proj) => {
              const isSelected =
                selectedProject.toLowerCase() === proj.toLowerCase();
              return (
                <button
                  key={proj}
                  type="button"
                  role="tab"
                  aria-selected={isSelected}
                  onClick={() => handleProjectChange(proj)}
                  className={`font-sans text-[12.5px] font-semibold px-3.5 py-1.5 rounded-lg transition-all cursor-pointer ${
                    isSelected
                      ? "bg-teal text-white shadow-sm"
                      : "text-ink-soft hover:text-ink hover:bg-line/15"
                  }`}
                >
                  {proj}
                </button>
              );
            })}
          </div>

          <button
            type="button"
            onClick={handleExportExcel}
            disabled={
              exporting ||
              effectiveLoading ||
              periodInverted ||
              effectiveTotal === 0
            }
            title={
              effectiveTotal === 0
                ? "Nenhuma atividade encontrada para exportar"
                : `Baixar planilha Excel (.xlsx) com todas as ${effectiveTotal} atividades filtradas`
            }
            className="inline-flex items-center gap-2 font-sans text-[12.5px] font-semibold rounded-lg py-2 px-3.5 border border-teal/35 bg-teal text-white hover:bg-teal/90 active:scale-[0.98] transition-all shadow-sm cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed"
          >
            {exporting ? (
              <Loader2 className="w-4 h-4 animate-spin" />
            ) : (
              <Download className="w-4 h-4" />
            )}
            <span>
              {exporting
                ? "Gerando Excel..."
                : `Exportar Excel${!effectiveLoading ? ` (${effectiveTotal})` : ""}`}
            </span>
          </button>
        </div>

        {exportError && (
          <div className="flex items-center justify-between gap-3 rounded-lg border border-rose-500/30 bg-rose-500/10 px-3.5 py-2.5 text-[12.5px] font-medium text-rose-600 dark:text-rose-400">
            <span className="flex items-center gap-2">
              <AlertTriangle className="w-4 h-4 shrink-0" />
              {exportError}
            </span>
            <button
              type="button"
              onClick={() => setExportError(null)}
              aria-label="Fechar erro de exportação"
              className="px-1.5 py-0.5 rounded hover:bg-rose-500/15 cursor-pointer"
            >
              ×
            </button>
          </div>
        )}

        <ActivitySummaryStrip
          kpis={effectiveKpis}
          loading={effectiveLoading}
          activeStatuses={selectedStatuses}
          onToggleStatus={handleToggleStatus}
          onClearStatuses={() => updateUrlFilters({ status: [] })}
        />

        <ActiveFilterChips chips={activeChips} onClearAll={resetFilters} />

        {effectiveError && !effectiveLoading ? (
          <div className="bg-panel border border-line/35 rounded-custom flex flex-col items-center justify-center gap-4 py-16 px-6">
            <AlertTriangle className="w-10 h-10 text-rose-500" />
            <p className="text-[14px] text-ink-soft text-center max-w-md">
              Não foi possível carregar as atividades.
              <br />
              <span className="text-[12px] text-ink-soft/70">{effectiveError}</span>
            </p>
            <div className="flex items-center gap-2">
              <button
                onClick={() => setReloadNonce((n) => n + 1)}
                className="flex items-center gap-2 font-sans text-[13px] font-semibold text-white bg-teal rounded-lg py-2 px-4 cursor-pointer hover:bg-teal/90 active:scale-[0.98] transition-all duration-150 shadow-sm"
              >
                <RefreshCw className="w-4 h-4" /> Tentar novamente
              </button>
              {hasActiveFilters && (
                <button
                  onClick={resetFilters}
                  className="font-sans text-[13px] font-semibold text-teal border border-teal/30 rounded-lg py-2 px-4 cursor-pointer hover:bg-teal/5 transition-colors"
                >
                  Limpar filtros
                </button>
              )}
            </div>
          </div>
        ) : (
          <>
            <div className="flex items-center justify-between px-1">
              <h2 className="font-display font-semibold text-[13.5px] text-ink select-none">
                {activityIdParam
                  ? "Atividade referenciada"
                  : "Ações de Monitoramento"}
              </h2>
              {effectiveLoading && (
                <span className="text-[12px] text-ink-soft" id="loadingNote">
                  Atualizando recorte...
                </span>
              )}
            </div>

            {effectiveLoading ? (
              <div className="bg-panel border border-line/35 rounded-custom p-6 h-[320px] animate-pulse flex items-center justify-center text-[12px] text-ink-soft">
                Carregando atividades...
              </div>
            ) : (
              <ActivityTable
                activities={effectiveAtividades}
                sortField={selectedSortBy || null}
                sortDirection={selectedSortDir}
                onSortChange={(field, direction) =>
                  updateUrlFilters({ sort_by: field, sort_dir: direction })
                }
              />
            )}
          </>
        )}

        {/* Paginação */}
        {effectiveTotal > limit && (
          <div className="flex items-center justify-between border-t border-line/30 pt-4 px-1 select-none flex-wrap gap-3">
            <span className="text-[12px] text-ink-soft">
              Mostrando{" "}
              <span className="font-semibold text-ink">
                {(page - 1) * limit + 1}
              </span>{" "}
              a{" "}
              <span className="font-semibold text-ink">
                {Math.min(page * limit, effectiveTotal)}
              </span>{" "}
              de <span className="font-semibold text-ink">{effectiveTotal}</span> ações
            </span>
            <div className="flex gap-2">
              <button
                disabled={page === 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                className={`font-sans text-[12.5px] font-semibold py-1.5 px-3 rounded-lg border border-line bg-panel text-ink transition-all ${
                  page === 1
                    ? "opacity-50 cursor-not-allowed"
                    : "hover:bg-line/10 hover:text-teal active:scale-[0.98] cursor-pointer"
                }`}
              >
                Anterior
              </button>
              <button
                disabled={page * limit >= effectiveTotal}
                onClick={() => setPage((p) => p + 1)}
                className={`font-sans text-[12.5px] font-semibold py-1.5 px-3 rounded-lg border border-line bg-panel text-ink transition-all ${
                  page * limit >= effectiveTotal
                    ? "opacity-50 cursor-not-allowed"
                    : "hover:bg-line/10 hover:text-teal active:scale-[0.98] cursor-pointer"
                }`}
              >
                Próximo
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
