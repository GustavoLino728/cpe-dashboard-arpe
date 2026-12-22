import { useState, useEffect, useMemo, useCallback } from "react";
import { useDashboard } from "@/components/DashboardProvider";
import {
  fetchAtividades,
  fetchProjectsSimple,
  extractCoordenadorias,
  buildCoordColors,
  parseLocalIsoDate,
  statusMap,
  getStatusVisual,
  Atividade,
} from "@/lib/api";

function countUpcomingDeadlines(
  items: Atividade[],
  today: Date,
  maxDays: number
): number {
  return items.filter((item) => {
    if (item.status === "ok" || !item.data_fim) return false;
    const dl = parseLocalIsoDate(item.data_fim);
    if (!dl) return false;
    const diff = Math.ceil((dl.getTime() - today.getTime()) / 86400000);
    return diff >= 0 && diff <= maxDays;
  }).length;
}

export function useDashboardData() {
  const { scope, selectedCoord, setSelectedCoord } = useDashboard();
  const [mounted, setMounted] = useState(false);
  const [atividades, setAtividades] = useState<Atividade[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [selectedProject, setSelectedProject] = useState<string>("todos");

  const [allProjects, setAllProjects] = useState<{ id: string; name: string }[]>([]);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [activitiesData, projectsData] = await Promise.all([
        fetchAtividades(),
        fetchProjectsSimple(),
      ]);
      setAtividades(activitiesData);
      setAllProjects(projectsData);
    } catch (err) {
      const msg =
        err instanceof Error ? err.message : "Erro ao carregar dados";
      setError(msg);
      setAtividades([]);
      setAllProjects([]);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    setMounted(true);
    loadData();
  }, [loadData]);

  const coordenadorias = useMemo(
    () => extractCoordenadorias(atividades),
    [atividades]
  );
  const coordColors = useMemo(
    () => buildCoordColors(coordenadorias),
    [coordenadorias]
  );

  const projetos = useMemo(() => {
    return allProjects.map((p) => p.name).sort();
  }, [allProjects]);

  const filteredData = useMemo(() => {
    let data = atividades;

    if (scope !== "pessoal" && selectedCoord !== "todas") {
      data = data.filter(
        (d) => d.executors.includes(selectedCoord) || d.coordenadoria === selectedCoord
      );
    }

    if (selectedProject !== "todos") {
      data = data.filter((d) => d.projeto === selectedProject);
    }

    return data;
  }, [scope, selectedCoord, selectedProject, atividades]);

  const resetFilters = useCallback(() => {
    setSelectedCoord("todas");
    setSelectedProject("todos");
  }, [setSelectedCoord]);

  const total = filteredData.length;
  const done = filteredData.filter((d) => d.status === "ok").length;
  const progress = filteredData.filter((d) => d.status === "warn").length;
  const late = filteredData.filter((d) => d.status === "late").length;
  const notStarted = filteredData.filter((d) => d.status === "pending").length;
  const donePercent = total > 0 ? Math.round((done / total) * 100) : 0;

  // Janelas críticas de 30, 60 e 90 dias alinhadas à base de Concessão
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  const deadlines30 = countUpcomingDeadlines(filteredData, today, 30);
  const deadlines60 = countUpcomingDeadlines(filteredData, today, 60);
  const deadlines90 = countUpcomingDeadlines(filteredData, today, 90);

  const activeCoordinations = useMemo(() => {
    return new Set(filteredData.map((d) => d.coordenadoria)).size;
  }, [filteredData]);

  const activeResponsibles = useMemo(() => {
    return new Set(filteredData.map((d) => d.responsavel || "Sem executor")).size;
  }, [filteredData]);

  const viewNote = useMemo(() => {
    let nota = "";
    if (scope === "pessoal") {
      nota = "visão pessoal · ";
    } else {
      nota =
        (selectedCoord === "todas" ? "todos os responsáveis" : selectedCoord) +
        " · ";
    }
    return nota + "dados carregados da API";
  }, [scope, selectedCoord]);

  const donutCoordData = useMemo(() => {
    return coordenadorias.map((c) => {
      const value = atividades.filter(
        (d) => d.executors.includes(c) || d.coordenadoria === c
      ).length;
      return { name: c, value, color: coordColors[c] };
    });
  }, [coordenadorias, coordColors, atividades]);

  const donutStatusData = useMemo(() => {
    const standardOrder = ["Concluído", "Em andamento", "A Iniciar", "Atrasado"];
    const counts = new Map<string, { value: number; color: string }>();

    filteredData.forEach((d) => {
      const label = d.status_label || statusMap[d.status]?.label || "A Iniciar";
      const color = getStatusVisual(d.status, label).corHex;
      const existing = counts.get(label);
      if (existing) {
        existing.value += 1;
      } else {
        counts.set(label, { value: 1, color });
      }
    });

    const orderedLabels = [
      ...standardOrder.filter((label) => counts.has(label)),
      ...Array.from(counts.keys())
        .filter((label) => !standardOrder.includes(label))
        .sort((a, b) => a.localeCompare(b, "pt-BR")),
    ];

    return orderedLabels.map((name) => ({
      name,
      value: counts.get(name)!.value,
      color: counts.get(name)!.color,
    }));
  }, [filteredData]);

  const donutRespData = useMemo(() => {
    const counts: Record<string, number> = {};
    filteredData.forEach((d) => {
      const label = d.responsavel || "Sem executor";
      counts[label] = (counts[label] || 0) + 1;
    });

    const topColors = ["#3B82F6", "#8B5CF6", "#EC4899", "#06B6D4", "#F97316"];
    return Object.entries(counts)
      .sort((a, b) => b[1] - a[1])
      .slice(0, 5)
      .map(([name, value], idx) => ({
        name,
        value,
        color: topColors[idx % topColors.length],
      }));
  }, [filteredData]);

  const { barChartData, barStatusSeries } = useMemo(() => {
    const MONTHS_PT: Record<number, string> = {
      1: "Jan", 2: "Fev", 3: "Mar", 4: "Abr", 5: "Mai", 6: "Jun",
      7: "Jul", 8: "Ago", 9: "Set", 10: "Out", 11: "Nov", 12: "Dez",
    };

    const standardSeries: Array<{ label: string; color: string }> = [
      { label: "Concluído", color: statusMap.ok.corHex },
      { label: "Em andamento", color: statusMap.warn.corHex },
      { label: "A Iniciar", color: statusMap.pending.corHex },
      { label: "Atrasado", color: statusMap.late.corHex },
    ];
    const standardLabels = new Set(standardSeries.map((s) => s.label));
    const customSeriesMap = new Map<string, string>();

    const buckets: Record<
      string,
      { sortKey: string; counts: Record<string, number> }
    > = {};

    filteredData.forEach((d) => {
      if (!d.data_fim) return;
      const dt = parseLocalIsoDate(d.data_fim);
      if (!dt) return;
      const m = dt.getMonth() + 1;
      const y = dt.getFullYear();
      const monthLabel = `${MONTHS_PT[m]}/${String(y).slice(-2)}`;
      const sortKey = `${y}-${String(m).padStart(2, "0")}`;
      if (!buckets[monthLabel]) {
        buckets[monthLabel] = { sortKey, counts: {} };
      }
      const statusLabel =
        d.status_label || statusMap[d.status]?.label || "A Iniciar";
      if (!standardLabels.has(statusLabel) && !customSeriesMap.has(statusLabel)) {
        customSeriesMap.set(
          statusLabel,
          getStatusVisual(d.status, statusLabel).corHex
        );
      }
      buckets[monthLabel].counts[statusLabel] =
        (buckets[monthLabel].counts[statusLabel] ?? 0) + 1;
    });

    const series = [
      ...standardSeries,
      ...Array.from(customSeriesMap.entries())
        .sort(([a], [b]) => a.localeCompare(b, "pt-BR"))
        .map(([label, color]) => ({ label, color })),
    ];

    const data = Object.entries(buckets)
      .sort(([, a], [, b]) => a.sortKey.localeCompare(b.sortKey))
      .map(([name, bucket]) => {
        const row: Record<string, string | number> = { name };
        for (const s of series) {
          row[s.label] = bucket.counts[s.label] ?? 0;
        }
        return row;
      });

    return { barChartData: data, barStatusSeries: series };
  }, [filteredData]);

  return {
    scope,
    selectedCoord,
    setSelectedCoord,
    selectedProject,
    setSelectedProject,
    projetos,
    resetFilters,
    mounted,
    loading,
    error,
    atividades,
    coordenadorias,
    filteredData,
    loadData,
    metrics: {
      total,
      done,
      progress,
      late,
      notStarted,
      donePercent,
      activeCoordinations,
      activeResponsibles,
      deadlines30,
      deadlines60,
      deadlines90,
      viewNote,
    },
    charts: {
      donutCoordData,
      donutStatusData,
      donutRespData,
      barChartData,
      barStatusSeries,
    },
  };
}
