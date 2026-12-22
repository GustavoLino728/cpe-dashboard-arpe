from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime
from io import BytesIO
from typing import TYPE_CHECKING, Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from app.domain.notifications.deadline_policy import RECIFE_TZ
from app.domain.projects.activity_filters import (
    classify_effective_status,
    fold_accents,
    normalize_multi_filter_values,
)
from app.domain.projects.concession_parser import ARPE_MAX_CYCLES

if TYPE_CHECKING:
    from app.domain.activities.models import Activity

EXCEL_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

_FORMULA_TRIGGERS = ("=", "+", "-", "@", "\t", "\r")

_MONTH_NAMES_PT: dict[int, str] = {
    1: "Janeiro",
    2: "Fevereiro",
    3: "Março",
    4: "Abril",
    5: "Maio",
    6: "Junho",
    7: "Julho",
    8: "Agosto",
    9: "Setembro",
    10: "Outubro",
    11: "Novembro",
    12: "Dezembro",
}

_BASE_HEADERS: tuple[tuple[str, int, bool], ...] = (
    ("Tabela / Aba", 16, False),
    ("MRAE", 14, False),
    ("Instrumento", 28, False),
    ("Cláusula", 14, False),
    ("Fase", 22, False),
    ("Grupos temáticos", 26, False),
    ("Ação", 54, False),
    ("Natureza", 18, False),
    ("Etapa prévia", 36, False),
    ("Prazo da etapa prévia", 22, False),
    ("Responsável", 24, False),
    ("Executor (áreas da ARPE)", 24, False),
    ("Prazo contratual da ARPE", 22, False),
    ("Periodicidade", 18, False),
    ("Prazo inicial Contratual", 22, False),
    ("Mês inicial", 15, False),
    ("Ano inicial", 13, False),
    ("Prazo final Contratual", 22, False),
    ("Mês final", 15, False),
    ("Ano final", 13, False),
    ("Prazo inicial realizado", 22, False),
    ("Prazo final realizado", 22, False),
    ("Status da ação", 18, False),
    ("Status calculado (Painel)", 22, False),
    ("Observações", 44, False),
    ("SEI", 30, False),
    ("Resumo DO OBJETO", 48, True),
)


def _build_export_columns() -> list[tuple[str, int, bool]]:
    columns = list(_BASE_HEADERS)
    for slot in range(1, ARPE_MAX_CYCLES + 1):
        columns.extend(
            [
                (f"{slot}Data de entrada da ARPE", 23, True),
                (f"{slot}Data de final da ARPE", 23, True),
                (f"{slot}Status", 18, True),
                (f"{slot}SEI", 30, True),
                (f"{slot}Resumo", 48, True),
            ]
        )
    return columns


EXPORT_COLUMNS: list[tuple[str, int, bool]] = _build_export_columns()


def sanitize_spreadsheet_text(value: str | None) -> str | None:
    """
    Previne Spreadsheet Formula Injection (OWASP) prefixando apóstrofo
    quando um texto livre inicia com '=', '+', '-', '@', TAB ou CR.
    """
    if value is None:
        return None
    if not value:
        return None
    if value.startswith(_FORMULA_TRIGGERS) or value.lstrip(" ").startswith(_FORMULA_TRIGGERS):
        return f"'{value}"
    return value


def _parse_iso_date_safe(raw: Any) -> date | None:
    if raw is None:
        return None
    if isinstance(raw, datetime):
        return raw.date()
    if isinstance(raw, date):
        return raw
    if isinstance(raw, str):
        cleaned = raw.strip()
        if not cleaned:
            return None
        try:
            return date.fromisoformat(cleaned.split("T")[0])
        except ValueError:
            return None
    return None


def _hybrid_cell_value(date_val: Any, text_val: str | None) -> date | str | None:
    parsed_date = _parse_iso_date_safe(date_val)
    if parsed_date is not None:
        return parsed_date
    if text_val and text_val.strip():
        return sanitize_spreadsheet_text(text_val.strip())
    return None


def _extract_arpe_cycles_by_slot(activity: Activity) -> dict[int, dict[str, Any]]:
    by_slot: dict[int, dict[str, Any]] = {}
    for raw_item in activity.arpe_ciclos or []:
        if not isinstance(raw_item, dict):
            continue
        slot_raw = raw_item.get("ciclo")
        if isinstance(slot_raw, int) and 1 <= slot_raw <= ARPE_MAX_CYCLES:
            by_slot[slot_raw] = raw_item

    if 1 not in by_slot and any(
        val is not None
        for val in (
            activity.arpe_entry_date,
            activity.arpe_entry_date_text,
            activity.arpe_final_date,
            activity.arpe_final_date_text,
            activity.arpe_status,
            activity.sei_2,
            activity.summary,
        )
    ):
        by_slot[1] = {
            "ciclo": 1,
            "data_entrada": activity.arpe_entry_date,
            "data_entrada_texto": activity.arpe_entry_date_text,
            "data_final": activity.arpe_final_date,
            "data_final_texto": activity.arpe_final_date_text,
            "status": activity.arpe_status,
            "sei": activity.sei_2,
            "resumo": activity.summary,
        }

    return by_slot


def build_export_row_values(
    activity: Activity,
    project_name: str,
    today: date,
) -> list[Any]:
    effective_deadline = activity.new_date or activity.deadline
    effective_status = classify_effective_status(
        activity.status, effective_deadline, today
    )
    executors_str = (
        " / ".join(d.strip() for d in activity.department if d and d.strip())
        if activity.department
        else None
    )

    start_month = (
        _MONTH_NAMES_PT.get(activity.start_date.month)
        if activity.start_date is not None
        else None
    )
    start_year = activity.start_date.year if activity.start_date is not None else None

    final_ref_date = effective_deadline
    final_month = (
        _MONTH_NAMES_PT.get(final_ref_date.month)
        if final_ref_date is not None
        else None
    )
    final_year = final_ref_date.year if final_ref_date is not None else None

    values: list[Any] = [
        sanitize_spreadsheet_text(project_name),
        sanitize_spreadsheet_text(activity.mrae),
        sanitize_spreadsheet_text(activity.instrument or activity.contract),
        sanitize_spreadsheet_text(activity.clause),
        sanitize_spreadsheet_text(activity.phase),
        sanitize_spreadsheet_text(activity.thematic_group or activity.group_item),
        sanitize_spreadsheet_text(activity.description),
        sanitize_spreadsheet_text(activity.nature),
        sanitize_spreadsheet_text(activity.prior_step),
        _hybrid_cell_value(
            activity.prior_step_deadline, activity.prior_step_deadline_text
        ),
        sanitize_spreadsheet_text(activity.primary_responsible),
        sanitize_spreadsheet_text(executors_str),
        sanitize_spreadsheet_text(activity.contractual_deadline_text),
        sanitize_spreadsheet_text(activity.periodicity),
        _hybrid_cell_value(activity.start_date, activity.initial_deadline_text),
        start_month,
        start_year,
        _hybrid_cell_value(final_ref_date, activity.final_deadline_text),
        final_month,
        final_year,
        _parse_iso_date_safe(activity.actual_start_date),
        _parse_iso_date_safe(activity.actual_end_date),
        sanitize_spreadsheet_text(activity.status),
        sanitize_spreadsheet_text(effective_status),
        sanitize_spreadsheet_text(activity.observations),
        sanitize_spreadsheet_text(activity.sei_number),
        sanitize_spreadsheet_text(activity.object_summary),
    ]

    cycles_by_slot = _extract_arpe_cycles_by_slot(activity)
    for slot in range(1, ARPE_MAX_CYCLES + 1):
        cycle = cycles_by_slot.get(slot)
        if not cycle:
            values.extend([None, None, None, None, None])
            continue

        values.extend(
            [
                _hybrid_cell_value(
                    cycle.get("data_entrada"), cycle.get("data_entrada_texto")
                ),
                _hybrid_cell_value(
                    cycle.get("data_final"), cycle.get("data_final_texto")
                ),
                sanitize_spreadsheet_text(cycle.get("status")),
                sanitize_spreadsheet_text(cycle.get("sei")),
                sanitize_spreadsheet_text(cycle.get("resumo")),
            ]
        )

    return values


def export_activities_to_excel_bytes(
    rows: list[tuple[Activity, str]],
    reference_date: date | None = None,
) -> bytes:
    """
    Gera um arquivo Excel (.xlsx) em memória com todas as colunas extraídas da planilha
    oficial (incluindo os 5 acompanhamentos ARPE), formatação de datas e filtro automático.
    """
    today = reference_date or datetime.now(RECIFE_TZ).date()

    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "Atividades Filtradas"

    base_header_fill = PatternFill(
        start_color="1E5B4A", end_color="1E5B4A", fill_type="solid"
    )
    arpe_header_fill = PatternFill(
        start_color="0C4A6E", end_color="0C4A6E", fill_type="solid"
    )
    arpe_cell_fill = PatternFill(
        start_color="F0F9FF", end_color="F0F9FF", fill_type="solid"
    )
    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    body_font = Font(name="Calibri", size=10, color="111827")
    thin_side = Side(border_style="thin", color="D1D5DB")
    cell_border = Border(
        left=thin_side, right=thin_side, top=thin_side, bottom=thin_side
    )
    header_alignment = Alignment(
        horizontal="left", vertical="center", wrap_text=True
    )
    body_alignment = Alignment(
        horizontal="left", vertical="top", wrap_text=True
    )

    for col_idx, (title, width, is_arpe_block) in enumerate(EXPORT_COLUMNS, start=1):
        cell = ws.cell(row=1, column=col_idx, value=title)
        cell.font = header_font
        cell.fill = arpe_header_fill if is_arpe_block else base_header_fill
        cell.alignment = header_alignment
        cell.border = cell_border
        ws.column_dimensions[get_column_letter(col_idx)].width = width

    ws.row_dimensions[1].height = 28

    for row_offset, (activity, project_name) in enumerate(rows, start=2):
        row_values = build_export_row_values(activity, project_name, today)
        for col_idx, val in enumerate(row_values, start=1):
            is_arpe_block = EXPORT_COLUMNS[col_idx - 1][2]
            cell = ws.cell(row=row_offset, column=col_idx, value=val)
            cell.font = body_font
            cell.alignment = body_alignment
            cell.border = cell_border
            if is_arpe_block:
                cell.fill = arpe_cell_fill
            if isinstance(val, date):
                cell.number_format = "DD/MM/YYYY"

    ws.freeze_panes = "A2"
    last_col_letter = get_column_letter(len(EXPORT_COLUMNS))
    last_row_num = max(1, len(rows) + 1)
    ws.auto_filter.ref = f"A1:{last_col_letter}{last_row_num}"

    buffer = BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def build_export_filename(
    project: str | Sequence[str] | None = None,
    reference_date: date | None = None,
) -> str:
    today_iso = (reference_date or datetime.now(RECIFE_TZ).date()).isoformat()
    selected_projects = normalize_multi_filter_values(project)
    if selected_projects:
        slugs = [
            "".join(
                ch if ch.isalnum() else "_"
                for ch in fold_accents(item.strip())
            ).strip("_")
            for item in selected_projects
        ]
        joined = "_".join(slug for slug in slugs if slug)[:60].strip("_")
        if joined:
            return f"atividades_arpe_{joined}_{today_iso}.xlsx"
    return f"atividades_arpe_{today_iso}.xlsx"
