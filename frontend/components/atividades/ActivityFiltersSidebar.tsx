"use client";

import React, { useMemo } from "react";
import { Filter, RotateCcw, Search, X } from "lucide-react";
import { MultiSelectFilter, MultiSelectOption } from "./MultiSelectFilter";

export const MIN_FILTER_YEAR = 2024;
export const MAX_FILTER_YEAR = 2100;

export const MONTH_OPTIONS = [
  { value: "1", label: "Janeiro" },
  { value: "2", label: "Fevereiro" },
  { value: "3", label: "Março" },
  { value: "4", label: "Abril" },
  { value: "5", label: "Maio" },
  { value: "6", label: "Junho" },
  { value: "7", label: "Julho" },
  { value: "8", label: "Agosto" },
  { value: "9", label: "Setembro" },
  { value: "10", label: "Outubro" },
  { value: "11", label: "Novembro" },
  { value: "12", label: "Dezembro" },
] as const;

const YEAR_SUGGESTIONS = Array.from(
  { length: MAX_FILTER_YEAR - MIN_FILTER_YEAR + 1 },
  (_, idx) => MIN_FILTER_YEAR + idx
);

export function isValidFilterYear(value: string): boolean {
  if (!/^\d{4}$/.test(value.trim())) return false;
  const parsed = Number.parseInt(value.trim(), 10);
  return parsed >= MIN_FILTER_YEAR && parsed <= MAX_FILTER_YEAR;
}

export function isPeriodRangeInverted(
  anoInicial: string,
  mesInicial: string,
  anoFinal: string,
  mesFinal: string
): boolean {
  if (!isValidFilterYear(anoInicial) || !isValidFilterYear(anoFinal)) {
    return false;
  }
  const startYear = Number.parseInt(anoInicial.trim(), 10);
  const endYear = Number.parseInt(anoFinal.trim(), 10);
  const startMonth = mesInicial ? Number.parseInt(mesInicial, 10) || 1 : 1;
  const endMonth = mesFinal ? Number.parseInt(mesFinal, 10) || 12 : 12;
  return startYear * 12 + startMonth > endYear * 12 + endMonth;
}

const CANONICAL_STATUS_VALUE_BY_LABEL: Record<string, string> = {
  "a iniciar": "pending",
  "em andamento": "warn",
  concluido: "ok",
  atrasado: "late",
};

const DEFAULT_STATUS_OPTIONS: MultiSelectOption[] = [
  { value: "pending", label: "A Iniciar" },
  { value: "warn", label: "Em andamento" },
  { value: "ok", label: "Concluído" },
  { value: "late", label: "Atrasado" },
];

function foldStatusLabel(text: string): string {
  return text
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .trim()
    .toLowerCase();
}

export interface ActivitySidebarFiltersState {
  search: string;
  mrae: string;
  instrumento: string[];
  anoInicial: string;
  mesInicial: string;
  anoFinal: string;
  mesFinal: string;
  executor: string[];
  status: string[];
  natureza: string[];
  prazo: string;
  project: string;
  responsavel: string;
}

interface ActivityFiltersSidebarProps {
  filters: ActivitySidebarFiltersState;
  projetos: string[];
  mraes: string[];
  instrumentos: string[];
  executores: string[];
  statuses?: string[];
  naturezas?: string[];
  hasActiveFilters: boolean;
  periodInvertedError?: boolean;
  onSearchChange: (val: string) => void;
  onProjectChange: (val: string) => void;
  onMraeChange: (val: string) => void;
  onInstrumentoChange: (val: string[]) => void;
  onAnoInicialChange: (val: string) => void;
  onClearAnoInicial?: () => void;
  onMesInicialChange: (val: string) => void;
  onAnoFinalChange: (val: string) => void;
  onClearAnoFinal?: () => void;
  onMesFinalChange: (val: string) => void;
  onClearPeriod: () => void;
  onExecutorChange: (val: string[]) => void;
  onStatusChange: (val: string[]) => void;
  onNaturezaChange: (val: string[]) => void;
  onClearAll: () => void;
}

function ClearFieldButton({
  label,
  onClick,
}: {
  label: string;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-label={`Remover filtro ${label}`}
      title={`Limpar ${label}`}
      className="inline-flex items-center justify-center w-5 h-5 rounded text-ink-soft hover:text-ink hover:bg-line/20 transition-colors cursor-pointer"
    >
      <X className="w-3.5 h-3.5" />
    </button>
  );
}

const selectClassName =
  "w-full font-sans text-[13px] font-medium py-2 px-3 rounded-lg border border-line bg-bg/35 text-ink outline-none cursor-pointer focus:border-teal transition-colors disabled:opacity-50 disabled:cursor-not-allowed";

const yearInputClassName =
  "w-full font-sans text-[13px] py-2 px-2.5 rounded-lg border border-line bg-bg/35 text-ink outline-none focus:border-teal transition-colors";

export function ActivityFiltersSidebar({
  filters,
  projetos,
  mraes,
  instrumentos,
  executores,
  statuses = [],
  naturezas = [],
  hasActiveFilters,
  periodInvertedError = false,
  onSearchChange,
  onProjectChange,
  onMraeChange,
  onInstrumentoChange,
  onAnoInicialChange,
  onClearAnoInicial,
  onMesInicialChange,
  onAnoFinalChange,
  onClearAnoFinal,
  onMesFinalChange,
  onClearPeriod,
  onExecutorChange,
  onStatusChange,
  onNaturezaChange,
  onClearAll,
}: ActivityFiltersSidebarProps) {
  const trimmedStartYear = filters.anoInicial.trim();
  const trimmedEndYear = filters.anoFinal.trim();
  const startYearValid = isValidFilterYear(trimmedStartYear);
  const endYearValid = isValidFilterYear(trimmedEndYear);
  const startYearIncomplete =
    trimmedStartYear.length > 0 && trimmedStartYear.length < 4;
  const endYearIncomplete =
    trimmedEndYear.length > 0 && trimmedEndYear.length < 4;
  const startYearInvalidFeedback =
    trimmedStartYear.length >= 4 && !startYearValid;
  const endYearInvalidFeedback =
    trimmedEndYear.length >= 4 && !endYearValid;
  const hasAnyPeriodValue = Boolean(
    filters.anoInicial ||
      filters.mesInicial ||
      filters.anoFinal ||
      filters.mesFinal
  );

  const instrumentoOptions = useMemo<MultiSelectOption[]>(
    () => instrumentos.map((inst) => ({ value: inst, label: inst })),
    [instrumentos]
  );

  const executorOptions = useMemo<MultiSelectOption[]>(
    () => executores.map((exec) => ({ value: exec, label: exec })),
    [executores]
  );

  const naturezaOptions = useMemo<MultiSelectOption[]>(
    () => naturezas.map((nat) => ({ value: nat, label: nat })),
    [naturezas]
  );

  const statusOptions = useMemo<MultiSelectOption[]>(() => {
    if (statuses.length === 0) return DEFAULT_STATUS_OPTIONS;
    const options: MultiSelectOption[] = [];
    const seenValues = new Set<string>();
    for (const label of statuses) {
      const trimmed = label.trim();
      if (!trimmed) continue;
      const canonicalValue =
        CANONICAL_STATUS_VALUE_BY_LABEL[foldStatusLabel(trimmed)] ?? trimmed;
      const key = canonicalValue.toLowerCase();
      if (seenValues.has(key)) continue;
      seenValues.add(key);
      options.push({ value: canonicalValue, label: trimmed });
    }
    return options.length > 0 ? options : DEFAULT_STATUS_OPTIONS;
  }, [statuses]);

  return (
    <aside
      aria-label="Filtros de atividades"
      className="w-full lg:w-[275px] xl:w-[295px] shrink-0 bg-panel border border-line/35 rounded-custom p-5 flex flex-col gap-4 self-start"
    >
      <datalist id="concessao-years-datalist">
        {YEAR_SUGGESTIONS.map((year) => (
          <option key={year} value={year} />
        ))}
      </datalist>

      <div className="flex items-center justify-between gap-2 pb-2 border-b border-line/40">
        <div className="flex items-center gap-2">
          <Filter className="w-4 h-4 text-teal" />
          <h2 className="font-display font-bold text-[15px] text-ink">Filtros</h2>
        </div>
        {hasActiveFilters && (
          <button
            type="button"
            onClick={onClearAll}
            className="text-[11.5px] font-semibold text-teal hover:text-teal/80 cursor-pointer flex items-center gap-1"
          >
            <RotateCcw className="w-3 h-3" /> Limpar tudo
          </button>
        )}
      </div>

      {/* Pesquisar (Full-Row) */}
      <div className="flex flex-col gap-1.5">
        <div className="flex items-center justify-between">
          <label
            htmlFor="fullRowSearchInput"
            className="font-display font-semibold text-[12px] text-ink-soft"
          >
            Pesquisar
          </label>
          {filters.search && (
            <ClearFieldButton
              label="Pesquisar"
              onClick={() => onSearchChange("")}
            />
          )}
        </div>
        <div className="relative flex items-center">
          <Search className="w-4 h-4 text-ink-soft absolute left-3 pointer-events-none" />
          <input
            id="fullRowSearchInput"
            type="text"
            value={filters.search}
            onChange={(e) => onSearchChange(e.target.value)}
            placeholder="Buscar em toda a linha..."
            className="w-full font-sans text-[13px] py-2 pl-9 pr-8 rounded-lg border border-line bg-bg/35 text-ink outline-none focus:border-teal transition-colors"
          />
          {filters.search && (
            <button
              type="button"
              onClick={() => onSearchChange("")}
              aria-label="Limpar busca textual"
              className="absolute right-2 p-1 rounded text-ink-soft hover:text-ink cursor-pointer"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          )}
        </div>
      </div>

      {/* Tabela / Aba (Concessão, Água...) — seleção única */}
      <div className="flex flex-col gap-1.5">
        <div className="flex items-center justify-between">
          <label
            htmlFor="projectSelectSidebar"
            className="font-display font-semibold text-[12px] text-ink-soft"
          >
            Tabela / Aba
          </label>
          {filters.project !== "todos" && (
            <ClearFieldButton
              label="Tabela / Aba"
              onClick={() => onProjectChange("todos")}
            />
          )}
        </div>
        <select
          id="projectSelectSidebar"
          value={filters.project}
          onChange={(e) => onProjectChange(e.target.value)}
          className={selectClassName}
        >
          <option value="todos">Todas</option>
          {projetos.map((proj) => (
            <option key={proj} value={proj}>
              {proj}
            </option>
          ))}
        </select>
      </div>

      {/* MRAE — seleção única */}
      <div className="flex flex-col gap-1.5">
        <div className="flex items-center justify-between">
          <label
            htmlFor="mraeSelect"
            className="font-display font-semibold text-[12px] text-ink-soft"
          >
            MRAE
          </label>
          {filters.mrae !== "todos" && (
            <ClearFieldButton label="MRAE" onClick={() => onMraeChange("todos")} />
          )}
        </div>
        <select
          id="mraeSelect"
          value={filters.mrae}
          onChange={(e) => onMraeChange(e.target.value)}
          className={selectClassName}
        >
          <option value="todos">Todos</option>
          {mraes.map((m) => (
            <option key={m} value={m}>
              {m}
            </option>
          ))}
        </select>
      </div>

      {/* Instrumento (Dinâmico) — múltipla escolha */}
      <div className="flex flex-col gap-1.5">
        <div className="flex items-center justify-between">
          <label
            htmlFor="instrumentoSelect"
            className="font-display font-semibold text-[12px] text-ink-soft"
          >
            Instrumento
          </label>
          {filters.instrumento.length > 0 && (
            <ClearFieldButton
              label="Instrumento"
              onClick={() => onInstrumentoChange([])}
            />
          )}
        </div>
        <MultiSelectFilter
          id="instrumentoSelect"
          label="Instrumento"
          options={instrumentoOptions}
          selected={filters.instrumento}
          placeholder="Todos"
          onChange={onInstrumentoChange}
        />
      </div>

      {/* Período separado: Ano obrigatório (2024..2100) + Mês opcional */}
      <div className="flex flex-col gap-2.5 pt-1 border-t border-line/30">
        <div className="flex items-center justify-between">
          <span className="font-display font-semibold text-[12px] text-ink-soft">
            Período
          </span>
          {hasAnyPeriodValue && (
            <ClearFieldButton label="Período" onClick={onClearPeriod} />
          )}
        </div>

        {/* Início */}
        <div className="flex flex-col gap-1.5 rounded-lg border border-line/35 bg-bg/20 p-2.5">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-ink-soft">
            Início
          </span>
          <div className="grid grid-cols-2 gap-2">
            <div className="flex flex-col gap-1">
              <div className="flex items-center justify-between">
                <label htmlFor="anoInicialInput" className="text-[11px] text-ink-soft">
                  Ano <span className="text-teal">*</span>
                </label>
                {filters.anoInicial && (
                  <ClearFieldButton
                    label="Ano inicial"
                    onClick={() =>
                      onClearAnoInicial ? onClearAnoInicial() : onAnoInicialChange("")
                    }
                  />
                )}
              </div>
              <input
                id="anoInicialInput"
                type="text"
                inputMode="numeric"
                maxLength={4}
                autoComplete="off"
                list="concessao-years-datalist"
                placeholder="Ex.: 2026"
                value={filters.anoInicial}
                onChange={(e) => onAnoInicialChange(e.target.value)}
                aria-invalid={startYearInvalidFeedback}
                className={yearInputClassName}
              />
            </div>

            <div className="flex flex-col gap-1">
              <div className="flex items-center justify-between">
                <label htmlFor="mesInicialSelect" className="text-[11px] text-ink-soft">
                  Mês (opc.)
                </label>
                {filters.mesInicial && (
                  <ClearFieldButton
                    label="Mês inicial"
                    onClick={() => onMesInicialChange("")}
                  />
                )}
              </div>
              <select
                id="mesInicialSelect"
                value={filters.mesInicial}
                disabled={!startYearValid}
                onChange={(e) => onMesInicialChange(e.target.value)}
                title={
                  startYearValid
                    ? "Mês inicial (opcional)"
                    : `Informe um ano inicial válido (${MIN_FILTER_YEAR} a ${MAX_FILTER_YEAR}) primeiro`
                }
                className={selectClassName}
              >
                <option value="">Todos</option>
                {MONTH_OPTIONS.map((m) => (
                  <option key={m.value} value={m.value}>
                    {m.label}
                  </option>
                ))}
              </select>
            </div>
          </div>
          {startYearIncomplete && (
            <p className="text-[11px] text-ink-soft">
              Digite os 4 dígitos do ano ({MIN_FILTER_YEAR}–{MAX_FILTER_YEAR}).
            </p>
          )}
          {startYearInvalidFeedback && (
            <p className="text-[11px] text-rose-600 dark:text-rose-400">
              Informe um ano entre {MIN_FILTER_YEAR} e {MAX_FILTER_YEAR}.
            </p>
          )}
        </div>

        {/* Fim */}
        <div className="flex flex-col gap-1.5 rounded-lg border border-line/35 bg-bg/20 p-2.5">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-ink-soft">
            Fim
          </span>
          <div className="grid grid-cols-2 gap-2">
            <div className="flex flex-col gap-1">
              <div className="flex items-center justify-between">
                <label htmlFor="anoFinalInput" className="text-[11px] text-ink-soft">
                  Ano <span className="text-teal">*</span>
                </label>
                {filters.anoFinal && (
                  <ClearFieldButton
                    label="Ano final"
                    onClick={() =>
                      onClearAnoFinal ? onClearAnoFinal() : onAnoFinalChange("")
                    }
                  />
                )}
              </div>
              <input
                id="anoFinalInput"
                type="text"
                inputMode="numeric"
                maxLength={4}
                autoComplete="off"
                list="concessao-years-datalist"
                placeholder="Ex.: 2027"
                value={filters.anoFinal}
                onChange={(e) => onAnoFinalChange(e.target.value)}
                aria-invalid={endYearInvalidFeedback}
                className={yearInputClassName}
              />
            </div>

            <div className="flex flex-col gap-1">
              <div className="flex items-center justify-between">
                <label htmlFor="mesFinalSelect" className="text-[11px] text-ink-soft">
                  Mês (opc.)
                </label>
                {filters.mesFinal && (
                  <ClearFieldButton
                    label="Mês final"
                    onClick={() => onMesFinalChange("")}
                  />
                )}
              </div>
              <select
                id="mesFinalSelect"
                value={filters.mesFinal}
                disabled={!endYearValid}
                onChange={(e) => onMesFinalChange(e.target.value)}
                title={
                  endYearValid
                    ? "Mês final (opcional)"
                    : `Informe um ano final válido (${MIN_FILTER_YEAR} a ${MAX_FILTER_YEAR}) primeiro`
                }
                className={selectClassName}
              >
                <option value="">Todos</option>
                {MONTH_OPTIONS.map((m) => (
                  <option key={m.value} value={m.value}>
                    {m.label}
                  </option>
                ))}
              </select>
            </div>
          </div>
          {endYearIncomplete && (
            <p className="text-[11px] text-ink-soft">
              Digite os 4 dígitos do ano ({MIN_FILTER_YEAR}–{MAX_FILTER_YEAR}).
            </p>
          )}
          {endYearInvalidFeedback && (
            <p className="text-[11px] text-rose-600 dark:text-rose-400">
              Informe um ano entre {MIN_FILTER_YEAR} e {MAX_FILTER_YEAR}.
            </p>
          )}
        </div>

        {periodInvertedError && (
          <p
            role="alert"
            className="rounded-md border border-rose-500/30 bg-rose-500/10 px-2.5 py-1.5 text-[11px] font-medium leading-snug text-rose-600 dark:text-rose-400"
          >
            O período inicial não pode ser posterior ao período final. Ajuste o Início ou o Fim.
          </p>
        )}

        <p className="text-[11px] leading-snug text-ink-soft/80">
          Obedece exclusivamente ao Prazo Inicial Contratual e Prazo Final Contratual. Informe o ano ({MIN_FILTER_YEAR}–{MAX_FILTER_YEAR}); o mês é opcional. Com início e fim, ambas as datas preenchidas ficam no intervalo; só início filtra a partir do Prazo Inicial Contratual e só fim até o Prazo Final Contratual.
        </p>
      </div>

      {/* Executor (Áreas da ARPE) — múltipla escolha */}
      <div className="flex flex-col gap-1.5">
        <div className="flex items-center justify-between">
          <label
            htmlFor="executorSelect"
            className="font-display font-semibold text-[12px] text-ink-soft"
          >
            Executor (Áreas da ARPE)
          </label>
          {filters.executor.length > 0 && (
            <ClearFieldButton
              label="Executor"
              onClick={() => onExecutorChange([])}
            />
          )}
        </div>
        <MultiSelectFilter
          id="executorSelect"
          label="Executor (Áreas da ARPE)"
          options={executorOptions}
          selected={filters.executor}
          placeholder="Todos"
          searchable
          onChange={onExecutorChange}
        />
      </div>

      {/* Status da ação — múltipla escolha */}
      <div className="flex flex-col gap-1.5">
        <div className="flex items-center justify-between">
          <label
            htmlFor="statusSelect"
            className="font-display font-semibold text-[12px] text-ink-soft"
          >
            Status da ação
          </label>
          {filters.status.length > 0 && (
            <ClearFieldButton
              label="Status da ação"
              onClick={() => onStatusChange([])}
            />
          )}
        </div>
        <MultiSelectFilter
          id="statusSelect"
          label="Status da ação"
          options={statusOptions}
          selected={filters.status}
          placeholder="Todos"
          searchable={statusOptions.length > 6}
          onChange={onStatusChange}
        />
      </div>

      {/* Natureza — múltipla escolha */}
      <div className="flex flex-col gap-1.5">
        <div className="flex items-center justify-between">
          <label
            htmlFor="naturezaSelect"
            className="font-display font-semibold text-[12px] text-ink-soft"
          >
            Natureza
          </label>
          {filters.natureza.length > 0 && (
            <ClearFieldButton
              label="Natureza"
              onClick={() => onNaturezaChange([])}
            />
          )}
        </div>
        <MultiSelectFilter
          id="naturezaSelect"
          label="Natureza"
          options={naturezaOptions}
          selected={filters.natureza}
          placeholder="Todas"
          searchable={naturezaOptions.length > 6}
          onChange={onNaturezaChange}
        />
      </div>

      {/* Remoção geral */}
      <button
        type="button"
        onClick={onClearAll}
        disabled={!hasActiveFilters}
        className={`mt-1 w-full font-sans text-[13px] font-semibold rounded-lg py-2 px-4 border transition-all duration-150 flex items-center justify-center gap-2 ${
          hasActiveFilters
            ? "text-teal border-teal/30 hover:border-teal/50 hover:bg-teal/5 cursor-pointer"
            : "text-ink-soft/50 border-line/40 cursor-not-allowed"
        }`}
      >
        <RotateCcw className="w-3.5 h-3.5" />
        Limpar filtros
      </button>
    </aside>
  );
}

export interface ActiveFilterChipItem {
  key: string;
  label: string;
  onRemove: () => void;
}

export function ActiveFilterChips({
  chips,
  onClearAll,
}: {
  chips: ActiveFilterChipItem[];
  onClearAll: () => void;
}) {
  if (chips.length === 0) return null;

  return (
    <div className="flex flex-wrap items-center gap-2 bg-panel/70 border border-line/30 rounded-lg px-3.5 py-2.5">
      <span className="text-[11.5px] font-semibold text-ink-soft mr-1">
        Filtros ativos:
      </span>
      {chips.map((chip) => (
        <span
          key={chip.key}
          className="inline-flex items-center gap-1.5 rounded-full border border-teal/30 bg-teal/10 px-2.5 py-0.5 text-[11.5px] font-medium text-ink"
        >
          <span>{chip.label}</span>
          <button
            type="button"
            onClick={chip.onRemove}
            aria-label={`Remover ${chip.label}`}
            className="rounded-full p-0.5 text-ink-soft hover:text-ink hover:bg-teal/15 cursor-pointer"
          >
            <X className="w-3 h-3" />
          </button>
        </span>
      ))}
      <button
        type="button"
        onClick={onClearAll}
        className="ml-auto text-[11.5px] font-semibold text-teal hover:text-teal/80 cursor-pointer"
      >
        Limpar tudo
      </button>
    </div>
  );
}
