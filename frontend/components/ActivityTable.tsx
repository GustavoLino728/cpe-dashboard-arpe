import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  ActivitySortDirection,
  ActivitySortField,
  ArpeCycle,
  Atividade,
  formatDateShort,
} from "@/lib/api";
import { StatusBadge } from "./StatusBadge";
import { EmptyCell, EmptyFieldToast } from "./atividades/EmptyValueNotice";
import { ArrowDown, ArrowUp, ArrowUpDown, X } from "lucide-react";

export type SortField = ActivitySortField;
export type SortDirection = ActivitySortDirection;

const DEFAULT_DESC_FIELDS = new Set<SortField>([
  "data_inicio",
  "data_fim",
  "arpe_entry_date",
  "arpe_final_date",
  "status",
]);

interface ActivityTableProps {
  activities: Atividade[];
  sortField?: SortField | null;
  sortDirection?: SortDirection;
  onSortChange?: (field: SortField, direction: SortDirection) => void;
}

export function ActivityTable({
  activities,
  sortField: controlledSortField,
  sortDirection: controlledSortDirection,
  onSortChange,
}: ActivityTableProps) {
  const [internalSortField, setInternalSortField] = useState<SortField | null>(null);
  const [internalSortDirection, setInternalSortDirection] = useState<SortDirection>("desc");
  const [selectedActivity, setSelectedActivity] = useState<Atividade | null>(null);
  const [emptyToastMessage, setEmptyToastMessage] = useState<string | null>(null);

  const isServerSorted = typeof onSortChange === "function";
  const sortField = isServerSorted ? (controlledSortField ?? null) : internalSortField;
  const sortDirection = isServerSorted
    ? (controlledSortDirection ?? "desc")
    : internalSortDirection;

  const notifyEmptyField = useCallback((fieldLabel?: string) => {
    const prefix = fieldLabel ? `${fieldLabel}: ` : "";
    setEmptyToastMessage(
      `${prefix}campo sem preenchimento na planilha de origem (Google Sheets).`
    );
  }, []);

  useEffect(() => {
    if (!emptyToastMessage) return;
    const timer = setTimeout(() => {
      setEmptyToastMessage(null);
    }, 4000);
    return () => clearTimeout(timer);
  }, [emptyToastMessage]);

  const handleSort = (field: SortField) => {
    const nextDirection: SortDirection =
      sortField === field
        ? sortDirection === "desc"
          ? "asc"
          : "desc"
        : DEFAULT_DESC_FIELDS.has(field)
          ? "desc"
          : "asc";

    if (onSortChange) {
      onSortChange(field, nextDirection);
    } else {
      setInternalSortField(field);
      setInternalSortDirection(nextDirection);
    }
  };

  const sortedActivities = useMemo(() => {
    // Quando conectado à API (onSortChange), o backend já ordena sobre toda a base filtrada
    if (isServerSorted || !sortField) return activities;

    const sorted = [...activities];
    sorted.sort((a, b) => {
      const rawA = resolveActivitySortValue(a, sortField);
      const rawB = resolveActivitySortValue(b, sortField);
      const emptyA = rawA === null || rawA === undefined || rawA === "" || rawA === "—";
      const emptyB = rawB === null || rawB === undefined || rawB === "" || rawB === "—";

      if (emptyA && emptyB) return 0;
      if (emptyA) return 1;
      if (emptyB) return -1;

      const valA = rawA;
      const valB = rawB;

      if (typeof valA === "string" && typeof valB === "string") {
        return sortDirection === "asc"
          ? valA.localeCompare(valB, "pt-BR", { sensitivity: "base" })
          : valB.localeCompare(valA, "pt-BR", { sensitivity: "base" });
      }

      if (valA < valB) return sortDirection === "asc" ? -1 : 1;
      if (valA > valB) return sortDirection === "asc" ? 1 : -1;
      return 0;
    });

    return sorted;
  }, [activities, isServerSorted, sortField, sortDirection]);

  const renderSortIcon = (field: SortField) => {
    if (sortField !== field) {
      return <ArrowUpDown className="w-3.5 h-3.5 text-ink-soft/40 ml-1 inline-block" />;
    }

    return sortDirection === "asc" ? (
      <ArrowUp className="w-3.5 h-3.5 text-teal ml-1 inline-block" />
    ) : (
      <ArrowDown className="w-3.5 h-3.5 text-teal ml-1 inline-block" />
    );
  };

  return (
    <>
      <div className="bg-panel border border-line/35 rounded-custom p-5 transition-all duration-200 overflow-x-auto w-full">
        <table className="w-full border-collapse text-[12.5px] text-left text-ink min-w-[1620px]">
          <thead>
            <tr className="border-b border-line select-none">
              <th onClick={() => handleSort("projeto")} className={headerClass}>
                Tabela {renderSortIcon("projeto")}
              </th>
              <th onClick={() => handleSort("mrae")} className={headerClass}>
                MRAE {renderSortIcon("mrae")}
              </th>
              <th onClick={() => handleSort("instrument")} className={headerClass}>
                Instrumento {renderSortIcon("instrument")}
              </th>
              <th onClick={() => handleSort("atividade")} className={headerClass}>
                Ação {renderSortIcon("atividade")}
              </th>
              <th onClick={() => handleSort("responsavel")} className={headerClass}>
                Executor ARPE {renderSortIcon("responsavel")}
              </th>
              <th onClick={() => handleSort("data_inicio")} className={headerClass}>
                Prazo Inicial Contratual {renderSortIcon("data_inicio")}
              </th>
              <th onClick={() => handleSort("data_fim")} className={headerClass}>
                Prazo Final Contratual {renderSortIcon("data_fim")}
              </th>
              <th onClick={() => handleSort("status")} className={headerClass}>
                Status {renderSortIcon("status")}
              </th>
              <th onClick={() => handleSort("nature")} className={headerClass}>
                Natureza {renderSortIcon("nature")}
              </th>
              <th onClick={() => handleSort("sei_number")} className={headerClass}>
                SEI {renderSortIcon("sei_number")}
              </th>
              <th
                onClick={() => handleSort("object_summary")}
                className={`${arpeHeaderClass} border-l border-sky-200/80 dark:border-sky-800/40 rounded-tl-md`}
              >
                Resumo do Objeto {renderSortIcon("object_summary")}
              </th>
              <th
                onClick={() => handleSort("arpe_entry_date")}
                className={arpeHeaderClass}
              >
                Data Entrada ARPE (1–5) {renderSortIcon("arpe_entry_date")}
              </th>
              <th
                onClick={() => handleSort("arpe_final_date")}
                className={arpeHeaderClass}
              >
                Data Final ARPE (1–5) {renderSortIcon("arpe_final_date")}
              </th>
              <th
                onClick={() => handleSort("sei_2")}
                className={`${arpeHeaderClass} rounded-tr-md`}
              >
                SEI ARPE (1–5) {renderSortIcon("sei_2")}
              </th>
            </tr>
          </thead>
          <tbody>
            {sortedActivities.map((activity) => (
              <tr
                key={activity.id}
                onClick={() => setSelectedActivity(activity)}
                className="group/row border-b border-line/60 last:border-0 hover:bg-bg/45 transition-colors cursor-pointer"
              >
                <td className="py-3 pr-3 whitespace-nowrap">
                  {renderProjectBadge(activity.projeto, notifyEmptyField)}
                </td>
                <td className="py-3 pr-3 font-mono-kpi text-[12px] text-ink-soft whitespace-nowrap">
                  {activity.mrae ? (
                    activity.mrae
                  ) : (
                    <EmptyCell fieldLabel="MRAE" onNotifyEmpty={notifyEmptyField} />
                  )}
                </td>
                <td className="py-3 pr-3 max-w-[180px]">
                  {renderInstrumentOrContract(activity, notifyEmptyField)}
                </td>
                <td className="py-3 pr-3 font-medium leading-snug max-w-[300px]">
                  {activity.atividade}
                </td>
                <td className="py-3 pr-3">
                  {activity.responsavel ? (
                    activity.responsavel
                  ) : (
                    <EmptyCell
                      fieldLabel="Executor ARPE"
                      onNotifyEmpty={notifyEmptyField}
                    />
                  )}
                </td>
                <td className="py-3 pr-3 font-mono-kpi whitespace-nowrap">
                  {renderHybridDateValue(
                    activity.data_inicio,
                    activity.initial_deadline_text,
                    "Prazo Inicial Contratual",
                    notifyEmptyField
                  )}
                </td>
                <td className="py-3 pr-3 font-mono-kpi whitespace-nowrap">
                  {renderHybridDateValue(
                    activity.data_fim,
                    activity.final_deadline_text,
                    "Prazo Final Contratual",
                    notifyEmptyField
                  )}
                </td>
                <td className="py-3 pr-3">
                  <StatusBadge
                    status={activity.status}
                    label={activity.status_label}
                  />
                </td>
                <td className="py-3 pr-3 max-w-[180px] text-[12px] text-ink-soft leading-snug">
                  {activity.nature ? (
                    <span title={activity.nature} className="line-clamp-2">
                      {activity.nature}
                    </span>
                  ) : (
                    <EmptyCell
                      fieldLabel="Natureza"
                      onNotifyEmpty={notifyEmptyField}
                    />
                  )}
                </td>
                <td className="py-3 pr-3 font-mono-kpi text-[11.5px] max-w-[170px] break-words">
                  {activity.sei_number ? (
                    <span>{activity.sei_number}</span>
                  ) : (
                    <EmptyCell fieldLabel="SEI" onNotifyEmpty={notifyEmptyField} />
                  )}
                </td>
                <td
                  className={`${arpeCellClass} border-l border-sky-200/60 dark:border-sky-800/30 max-w-[230px]`}
                >
                  {renderArpeObjectSummaryCell(activity, notifyEmptyField)}
                </td>
                <td className={`${arpeCellClass} font-mono-kpi whitespace-nowrap`}>
                  {renderArpeCycleDateCell(activity, "entry", notifyEmptyField)}
                </td>
                <td className={`${arpeCellClass} font-mono-kpi whitespace-nowrap`}>
                  {renderArpeCycleDateCell(activity, "final", notifyEmptyField)}
                </td>
                <td className={`${arpeCellClass} font-mono-kpi text-[11.5px] max-w-[190px] break-words`}>
                  {renderArpeCycleSeiCell(activity, notifyEmptyField)}
                </td>
              </tr>
            ))}
            {sortedActivities.length === 0 && (
              <tr>
                <td colSpan={14} className="text-center text-ink-soft py-10 font-medium">
                  Nenhuma atividade encontrada para os filtros aplicados.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      {selectedActivity && (
        <ActivityDetailsModal
          activity={selectedActivity}
          onClose={() => setSelectedActivity(null)}
          onNotifyEmpty={notifyEmptyField}
        />
      )}

      <EmptyFieldToast
        message={emptyToastMessage}
        onClose={() => setEmptyToastMessage(null)}
      />
    </>
  );
}

const headerClass =
  "text-[10.5px] uppercase tracking-wider text-ink-soft pb-[10px] pr-3 font-semibold cursor-pointer hover:text-ink transition-colors whitespace-nowrap";

const arpeHeaderClass =
  "text-[10.5px] uppercase tracking-wider text-sky-900 dark:text-sky-200 bg-sky-50/90 dark:bg-sky-950/40 pt-2 pb-[10px] px-3 font-semibold cursor-pointer hover:text-sky-700 dark:hover:text-sky-100 transition-colors whitespace-nowrap";

const arpeCellClass =
  "py-3 px-3 bg-sky-50/45 dark:bg-sky-950/20 group-hover/row:bg-sky-100/50 dark:group-hover/row:bg-sky-950/35 transition-colors";

function renderHybridDateValue(
  isoDate?: string | null,
  fallbackText?: string | null,
  label?: string,
  onNotifyEmpty?: (fieldLabel?: string) => void
) {
  if (isoDate) {
    return formatDateShort(isoDate);
  }
  if (fallbackText) {
    return (
      <span className="font-sans text-[12px] text-ink-soft">{fallbackText}</span>
    );
  }
  return <EmptyCell fieldLabel={label} onNotifyEmpty={onNotifyEmpty} />;
}

function renderProjectBadge(
  projeto?: string | null,
  onNotifyEmpty?: (fieldLabel?: string) => void
) {
  if (!projeto || projeto === "—") {
    return <EmptyCell fieldLabel="Tabela" onNotifyEmpty={onNotifyEmpty} />;
  }
  const normalized = projeto
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .trim()
    .toLowerCase();
  const isWater = normalized === "agua";
  const isExtra = normalized.includes("extra");
  const badgeStyle = isWater
    ? "border-sky-300/70 bg-sky-50 text-sky-800 dark:border-sky-800/60 dark:bg-sky-950/40 dark:text-sky-300"
    : isExtra
      ? "border-violet-300/70 bg-violet-50 text-violet-800 dark:border-violet-800/60 dark:bg-violet-950/40 dark:text-violet-300"
      : "border-teal/30 bg-teal/10 text-teal";
  return (
    <span
      className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${badgeStyle}`}
    >
      {projeto}
    </span>
  );
}

function renderInstrumentOrContract(
  activity: Atividade,
  onNotifyEmpty?: (fieldLabel?: string) => void
) {
  const label = activity.instrument || activity.contrato;
  if (!label || label === "—") {
    return <EmptyCell fieldLabel="Instrumento" onNotifyEmpty={onNotifyEmpty} />;
  }
  return <span>{label}</span>;
}

const ARPE_CYCLE_SLOTS = [1, 2, 3, 4, 5] as const;

function resolveActivitySortValue(
  activity: Atividade,
  field: SortField
): string | number | null | undefined {
  if (field === "data_inicio") {
    return activity.data_inicio ?? null;
  }
  if (field === "data_fim") {
    return activity.data_fim ?? null;
  }
  if (field === "arpe_entry_date") {
    const cycles = activity.arpe_ciclos ?? [];
    for (let idx = cycles.length - 1; idx >= 0; idx -= 1) {
      if (cycles[idx].data_entrada) return cycles[idx].data_entrada;
    }
    return activity.arpe_entry_date ?? null;
  }
  if (field === "arpe_final_date") {
    const cycles = activity.arpe_ciclos ?? [];
    for (let idx = cycles.length - 1; idx >= 0; idx -= 1) {
      if (cycles[idx].data_final) return cycles[idx].data_final;
    }
    return activity.arpe_final_date ?? null;
  }
  if (field === "sei_2") {
    const cycles = activity.arpe_ciclos ?? [];
    for (let idx = cycles.length - 1; idx >= 0; idx -= 1) {
      const candidate = cycles[idx].sei?.trim();
      if (candidate) return candidate;
    }
    return activity.sei_2 ?? null;
  }

  if (field === "status") {
    const rankByStatus: Record<Atividade["status"], number> = {
      ok: 4,
      warn: 3,
      custom: 2,
      late: 1,
      pending: 0,
    };
    return rankByStatus[activity.status] ?? 2;
  }

  const direct = activity[field as keyof Atividade];
  if (typeof direct === "string" || typeof direct === "number") {
    return direct;
  }
  return null;
}

function formatCycleHybridDate(
  isoDate?: string | null,
  rawText?: string | null
): string | null {
  if (isoDate) return formatDateShort(isoDate);
  if (rawText && rawText.trim()) return rawText.trim();
  return null;
}

function renderArpeObjectSummaryCell(
  activity: Atividade,
  onNotifyEmpty?: (fieldLabel?: string) => void
) {
  const cyclesCount = (activity.arpe_ciclos ?? []).length;
  if (!activity.object_summary && cyclesCount === 0) {
    return (
      <EmptyCell fieldLabel="Resumo do Objeto" onNotifyEmpty={onNotifyEmpty} />
    );
  }

  return (
    <div className="flex flex-col gap-1 items-start">
      {activity.object_summary ? (
        <span
          title={activity.object_summary}
          className="line-clamp-2 text-[12px] text-ink-soft leading-snug"
        >
          {activity.object_summary}
        </span>
      ) : (
        <EmptyCell fieldLabel="Resumo do Objeto" onNotifyEmpty={onNotifyEmpty} />
      )}
      {cyclesCount > 1 && (
        <span
          title="Clique na atividade para ver todos os ciclos de acompanhamento ARPE (1 a 5)"
          className="inline-flex items-center rounded-full border border-sky-300/70 bg-sky-100/80 dark:border-sky-700/60 dark:bg-sky-900/40 px-2 py-0.5 font-sans text-[10.5px] font-semibold text-sky-900 dark:text-sky-200"
        >
          {cyclesCount} acompanhamentos (1–5)
        </span>
      )}
    </div>
  );
}

function renderArpeCycleDateCell(
  activity: Atividade,
  kind: "entry" | "final",
  onNotifyEmpty?: (fieldLabel?: string) => void
) {
  const cycles = activity.arpe_ciclos ?? [];
  const withDates = cycles
    .map((cycle) => ({
      ciclo: cycle.ciclo,
      display:
        kind === "entry"
          ? formatCycleHybridDate(cycle.data_entrada, cycle.data_entrada_texto)
          : formatCycleHybridDate(cycle.data_final, cycle.data_final_texto),
    }))
    .filter((item): item is { ciclo: number; display: string } => Boolean(item.display));

  if (withDates.length === 0) {
    const fallback =
      kind === "entry"
        ? formatCycleHybridDate(activity.arpe_entry_date, activity.arpe_entry_date_text)
        : formatCycleHybridDate(activity.arpe_final_date, activity.arpe_final_date_text);
    if (fallback) {
      return <span>{fallback}</span>;
    }
    return (
      <EmptyCell
        fieldLabel={kind === "entry" ? "Data Entrada ARPE" : "Data Final ARPE"}
        onNotifyEmpty={onNotifyEmpty}
      />
    );
  }

  const latest = withDates[withDates.length - 1];
  const extraCount = withDates.length - 1;

  return (
    <div className="inline-flex flex-col gap-0.5">
      <span>{latest.display}</span>
      {(withDates.length > 1 || latest.ciclo > 1) && (
        <span
          title="Clique na linha para visualizar todas as datas ARPE (1 a 5)"
          className="inline-flex items-center gap-1 self-start rounded border border-sky-300/70 bg-sky-100/75 dark:border-sky-700/60 dark:bg-sky-900/40 px-1.5 py-0 text-[10px] font-sans font-semibold text-sky-900 dark:text-sky-200"
        >
          ARPE {latest.ciclo}
          {extraCount > 0 ? ` · +${extraCount}` : ""}
        </span>
      )}
    </div>
  );
}

function renderArpeCycleSeiCell(
  activity: Atividade,
  onNotifyEmpty?: (fieldLabel?: string) => void
) {
  const cycles = activity.arpe_ciclos ?? [];
  const withSei = cycles
    .filter((cycle): cycle is ArpeCycle & { sei: string } =>
      Boolean(cycle.sei && cycle.sei.trim())
    );

  if (withSei.length === 0) {
    if (activity.sei_2) {
      return <span>{activity.sei_2}</span>;
    }
    return <EmptyCell fieldLabel="SEI ARPE" onNotifyEmpty={onNotifyEmpty} />;
  }

  const latest = withSei[withSei.length - 1];
  const extraCount = withSei.length - 1;

  return (
    <div className="flex flex-col gap-1 items-start">
      <span>{latest.sei}</span>
      {(withSei.length > 1 || latest.ciclo > 1) && (
        <span
          title="Clique na linha para visualizar todos os processos SEI (1 a 5)"
          className="inline-flex items-center gap-1 rounded border border-sky-300/70 bg-sky-100/75 dark:border-sky-700/60 dark:bg-sky-900/40 px-1.5 py-0 text-[10px] font-sans font-semibold text-sky-900 dark:text-sky-200"
        >
          SEI {latest.ciclo}
          {extraCount > 0 ? ` · +${extraCount} SEI` : ""}
        </span>
      )}
    </div>
  );
}

function ActivityDetailsModal({
  activity,
  onClose,
  onNotifyEmpty,
}: {
  activity: Atividade;
  onClose: () => void;
  onNotifyEmpty: (fieldLabel?: string) => void;
}) {
  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 px-4 py-6"
      role="dialog"
      aria-modal="true"
      aria-labelledby="activity-details-title"
      onClick={onClose}
    >
      <div
        className="w-full max-w-4xl max-h-[88vh] overflow-y-auto rounded-lg border border-line bg-panel shadow-xl"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="sticky top-0 z-10 flex items-start justify-between gap-4 border-b border-line bg-panel px-5 py-4">
          <div className="min-w-0">
            <p className="text-[11px] font-semibold uppercase tracking-wider text-ink-soft">
              Detalhes da atividade {activity.mrae ? `· ${activity.mrae}` : ""}
            </p>
            <h3
              id="activity-details-title"
              className="mt-1 font-display text-[18px] font-bold leading-snug text-ink"
            >
              {activity.atividade}
            </h3>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Fechar detalhes da atividade"
            className="flex h-8 w-8 flex-shrink-0 items-center justify-center rounded-lg border border-line bg-transparent text-ink-soft transition-colors hover:bg-line/10 hover:text-ink cursor-pointer"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <dl className="grid gap-4 px-5 py-5 sm:grid-cols-2 lg:grid-cols-3">
          <DetailItem label="Projeto / Aba" value={activity.projeto} onNotifyEmpty={onNotifyEmpty} />
          <DetailItem label="MRAE" value={activity.mrae} onNotifyEmpty={onNotifyEmpty} />
          <DetailItem
            label="Instrumento"
            value={renderInstrumentOrContract(activity, onNotifyEmpty)}
            onNotifyEmpty={onNotifyEmpty}
          />
          <DetailItem label="Cláusula" value={activity.clause} onNotifyEmpty={onNotifyEmpty} />
          <DetailItem label="Fase" value={activity.phase} onNotifyEmpty={onNotifyEmpty} />
          <DetailItem label="Grupos temáticos" value={activity.thematic_group} onNotifyEmpty={onNotifyEmpty} />
          <DetailItem label="Natureza" value={activity.nature} onNotifyEmpty={onNotifyEmpty} />
          <DetailItem label="Responsável principal" value={activity.primary_responsible} onNotifyEmpty={onNotifyEmpty} />
          <DetailItem label="Executor (Áreas ARPE)" value={activity.responsavel} onNotifyEmpty={onNotifyEmpty} />
          <DetailItem
            label="Status"
            value={
              <StatusBadge
                status={activity.status}
                label={activity.status_label}
              />
            }
            onNotifyEmpty={onNotifyEmpty}
          />
          <DetailItem label="Periodicidade" value={activity.periodicity} onNotifyEmpty={onNotifyEmpty} />
          <DetailItem label="Prazo contratual ARPE" value={activity.contractual_deadline_text} onNotifyEmpty={onNotifyEmpty} />
          <DetailItem label="Etapa prévia" value={activity.prior_step} onNotifyEmpty={onNotifyEmpty} />
          <DetailItem
            label="Prazo etapa prévia"
            value={
              activity.prior_step_deadline
                ? formatDateFull(activity.prior_step_deadline)
                : activity.prior_step_deadline_text
            }
            onNotifyEmpty={onNotifyEmpty}
          />
          <DetailItem
            label="Prazo inicial contratual"
            value={
              activity.data_inicio
                ? formatDateFull(activity.data_inicio)
                : activity.initial_deadline_text
            }
            onNotifyEmpty={onNotifyEmpty}
          />
          <DetailItem
            label="Prazo final contratual"
            value={
              activity.deadline
                ? formatDateFull(activity.deadline)
                : activity.final_deadline_text
            }
            onNotifyEmpty={onNotifyEmpty}
          />
          <DetailItem label="Prazo inicial realizado" value={formatDateFull(activity.actual_start_date)} onNotifyEmpty={onNotifyEmpty} />
          <DetailItem label="Prazo final realizado" value={formatDateFull(activity.actual_end_date)} onNotifyEmpty={onNotifyEmpty} />
          <DetailItem label="SEI Geral" value={activity.sei_number} onNotifyEmpty={onNotifyEmpty} />
          <DetailItem label="Atualizada em" value={formatDateTime(activity.updated_at)} onNotifyEmpty={onNotifyEmpty} />
          <DetailItem wide label="Resumo do objeto" value={activity.object_summary} onNotifyEmpty={onNotifyEmpty} />
          <DetailItem wide label="Observações" value={activity.observations} onNotifyEmpty={onNotifyEmpty} />
        </dl>

        <ArpeCyclesModalSection
          activity={activity}
          onNotifyEmpty={onNotifyEmpty}
        />
      </div>
    </div>
  );
}

function ArpeCyclesModalSection({
  activity,
  onNotifyEmpty,
}: {
  activity: Atividade;
  onNotifyEmpty: (fieldLabel?: string) => void;
}) {
  const cycleByNumber = new Map<number, ArpeCycle>(
    (activity.arpe_ciclos ?? []).map((cycle) => [cycle.ciclo, cycle])
  );
  if (
    !cycleByNumber.has(1) &&
    (activity.arpe_entry_date ||
      activity.arpe_entry_date_text ||
      activity.arpe_final_date ||
      activity.arpe_final_date_text ||
      activity.arpe_status ||
      activity.sei_2 ||
      activity.summary)
  ) {
    cycleByNumber.set(1, {
      ciclo: 1,
      data_entrada: activity.arpe_entry_date ?? null,
      data_entrada_texto: activity.arpe_entry_date_text ?? null,
      data_final: activity.arpe_final_date ?? null,
      data_final_texto: activity.arpe_final_date_text ?? null,
      status: activity.arpe_status ?? null,
      sei: activity.sei_2 ?? null,
      resumo: activity.summary ?? null,
    });
  }
  const filledCount = cycleByNumber.size;

  return (
    <section
      aria-label="Acompanhamentos ARPE de 1 a 5"
      className="border-t border-sky-200/70 dark:border-sky-800/40 bg-sky-50/35 dark:bg-sky-950/20 px-5 py-5"
    >
      <div className="flex items-center justify-between gap-3 flex-wrap mb-3.5">
        <div>
          <h4 className="font-display text-[13.5px] font-bold text-sky-950 dark:text-sky-100">
            Acompanhamentos ARPE (1 a 5)
          </h4>
          <p className="text-[11.5px] text-ink-soft">
            Histórico de Data de Entrada ARPE, Data Final ARPE (1 a 5), Status, SEI (1 a 5) e Resumos de relatórios.
          </p>
        </div>
        <span className="inline-flex items-center rounded-full border border-sky-300/70 bg-sky-100/80 dark:border-sky-700/60 dark:bg-sky-900/40 px-2.5 py-0.5 text-[11px] font-semibold text-sky-900 dark:text-sky-200">
          {filledCount} de 5 ciclos preenchidos
        </span>
      </div>

      <div className="flex flex-col gap-3">
        {ARPE_CYCLE_SLOTS.map((slot) => {
          const cycle = cycleByNumber.get(slot);
          const entryDisplay = cycle
            ? cycle.data_entrada
              ? formatDateFull(cycle.data_entrada)
              : cycle.data_entrada_texto ?? null
            : null;
          const finalDisplay = cycle
            ? cycle.data_final
              ? formatDateFull(cycle.data_final)
              : cycle.data_final_texto ?? null
            : null;
          const hasAnyData = Boolean(
            cycle &&
              (entryDisplay ||
                finalDisplay ||
                cycle.status ||
                cycle.sei ||
                cycle.resumo)
          );

          if (!hasAnyData) {
            return (
              <div
                key={slot}
                className="flex items-center justify-between gap-3 flex-wrap rounded-lg border border-line/50 bg-panel/75 px-3.5 py-2 text-[12px]"
              >
                <span className="font-semibold text-ink-soft">
                  Ciclo {slot} · Data Final ARPE {slot} / SEI {slot}
                </span>
                <span className="text-[11.5px] text-ink-soft/75">
                  Sem preenchimento na planilha
                </span>
              </div>
            );
          }

          return (
            <div
              key={slot}
              className="rounded-lg border border-sky-200/80 dark:border-sky-800/50 bg-panel p-4 shadow-xs"
            >
              <div className="flex items-center justify-between gap-2 flex-wrap pb-2.5 mb-3 border-b border-line/40">
                <span className="font-display text-[12.5px] font-bold text-sky-900 dark:text-sky-200">
                  Acompanhamento ARPE {slot}
                </span>
                {cycle?.status && (
                  <span className="inline-flex items-center rounded-full border border-sky-300/60 bg-sky-50 dark:border-sky-700/50 dark:bg-sky-950/50 px-2.5 py-0.5 text-[11px] font-semibold text-sky-900 dark:text-sky-200">
                    Status ARPE {slot}: {cycle.status}
                  </span>
                )}
              </div>

              <dl className="grid gap-3.5 sm:grid-cols-2 lg:grid-cols-4">
                <DetailItem
                  label={`Data de Entrada ARPE ${slot}`}
                  value={entryDisplay}
                  onNotifyEmpty={onNotifyEmpty}
                />
                <DetailItem
                  label={`Data Final ARPE ${slot}`}
                  value={finalDisplay}
                  onNotifyEmpty={onNotifyEmpty}
                />
                <DetailItem
                  label={`Status ARPE ${slot}`}
                  value={cycle?.status}
                  onNotifyEmpty={onNotifyEmpty}
                />
                <DetailItem
                  label={`SEI ${slot}`}
                  value={
                    cycle?.sei ? (
                      <span className="font-mono-kpi text-[12px]">{cycle.sei}</span>
                    ) : null
                  }
                  onNotifyEmpty={onNotifyEmpty}
                />
                <div className="sm:col-span-2 lg:col-span-4">
                  <dt className="text-[11px] font-semibold uppercase tracking-wider text-ink-soft">
                    Resumo {slot}
                  </dt>
                  <dd className="mt-1 text-[13px] leading-relaxed text-ink whitespace-pre-line break-words">
                    {cycle?.resumo ? (
                      cycle.resumo
                    ) : (
                      <EmptyCell
                        fieldLabel={`Resumo ${slot}`}
                        onNotifyEmpty={onNotifyEmpty}
                      />
                    )}
                  </dd>
                </div>
              </dl>
            </div>
          );
        })}
      </div>
    </section>
  );
}

function DetailItem({
  label,
  value,
  wide = false,
  onNotifyEmpty,
}: {
  label: string;
  value?: React.ReactNode;
  wide?: boolean;
  onNotifyEmpty?: (fieldLabel?: string) => void;
}) {
  const isEmpty = value === null || value === undefined || value === "";

  return (
    <div className={wide ? "sm:col-span-2 lg:col-span-3" : ""}>
      <dt className="text-[11px] font-semibold uppercase tracking-wider text-ink-soft">
        {label}
      </dt>
      <dd className="mt-1 text-[13px] leading-relaxed text-ink break-words">
        {isEmpty ? (
          <EmptyCell fieldLabel={label} onNotifyEmpty={onNotifyEmpty} />
        ) : (
          value
        )}
      </dd>
    </div>
  );
}

function formatDateFull(iso?: string | null): string | null {
  if (!iso) return null;
  const parts = iso.split("T")[0].split("-");
  if (parts.length < 3) return iso;
  return `${parts[2]}/${parts[1]}/${parts[0]}`;
}

function formatDateTime(iso?: string | null): string | null {
  if (!iso) return null;
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) return iso;
  return parsed.toLocaleString("pt-BR", {
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}
