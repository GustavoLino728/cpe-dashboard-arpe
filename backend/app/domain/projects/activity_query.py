from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from uuid import UUID

from sqlalchemy import Date, Text, and_, case, cast, exists, func, literal, not_, or_, select
from sqlalchemy.dialects.postgresql import JSONB, JSONPATH
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.activities.models import Activity
from app.domain.contract_links.models import ContractLink
from app.domain.notifications.deadline_policy import RECIFE_TZ
from app.domain.projects.activity_filters import (
    CANONICAL_STATUS_LABELS,
    clean_executor_label,
    escape_like_term,
    fold_accents,
    normalize_multi_filter_values,
    normalize_period_ref,
    normalize_sort_params,
    normalize_status_filter_key,
    parse_status_filter_tokens,
    resolve_period_bounds,
)
from app.domain.projects.models import Project
from app.domain.projects.schemas import (
    ActivityKpisOut,
    ActivityOutSchema,
    PaginatedActivitiesOut,
)

_ACCENTED_CHARS = "ÁÀÂÃÄÉÈÊËÍÌÎÏÓÒÔÕÖÚÙÛÜÇÑáàâãäéèêëíìîïóòôõöúùûüçñ"
_ASCII_CHARS = "aaaaaeeeeiiiiooooouuuucnaaaaaeeeeiiiiooooouuuucn"


@dataclass(frozen=True)
class ActivityQueryParams:
    page: int = 1
    limit: int = 15
    activity_id: UUID | None = None
    search: str | None = None
    mrae: str | None = None
    instrumento: str | Sequence[str] | None = None
    mes_inicial: str | None = None
    ano_inicial: int | None = None
    mes_final: str | None = None
    ano_final: int | None = None
    periodo_ref: str | None = None
    executor: str | Sequence[str] | None = None
    coordenadoria: str | Sequence[str] | None = None
    responsavel: str | None = None
    project: str | Sequence[str] | None = None
    status_filter: str | Sequence[str] | None = None
    natureza: str | Sequence[str] | None = None
    prazo: int | None = None
    sort_by: str | None = None
    sort_dir: str | None = None
    reference_date: date | None = None


def _split_contracts(contract: str | None) -> list[str]:
    if not contract:
        return []
    return [part.strip() for part in contract.split("/") if part.strip()]


def _fold_sql_column(column):
    """Normaliza acentos e caixa em SQL PostgreSQL sem exigir extensao unaccent."""
    return func.translate(
        func.lower(func.coalesce(cast(column, Text), "")),
        _ACCENTED_CHARS,
        _ASCII_CHARS,
    )


def build_status_predicates(today: date):
    """
    Retorna as 4 expressoes booleanas mutuamente exclusivas baseadas exclusivamente
    no status preenchido manualmente na planilha (sem conversao automatica para
    'Atrasado' por prazo vencido e sem engolir status customizados em 'A Iniciar'):
    (contractual_deadline, is_done, is_late, is_in_progress, is_to_start).
    """
    _ = today
    effective_deadline = Activity.deadline
    status_folded = func.trim(_fold_sql_column(Activity.status))

    is_done = status_folded.like("%conclu%")
    is_late = and_(
        not_(is_done),
        status_folded.like("%atrasad%"),
    )
    is_in_progress = and_(
        not_(is_done),
        not_(is_late),
        or_(status_folded.like("%andamento%"), status_folded.like("%em_andamento%")),
    )
    is_to_start = and_(
        not_(is_done),
        not_(is_late),
        not_(is_in_progress),
        or_(
            status_folded == "",
            status_folded.like("%iniciar%"),
            status_folded.like("%iniciado%"),
        ),
    )
    return effective_deadline, is_done, is_late, is_in_progress, is_to_start


def _build_executors_match_clause(executors_raw: Sequence[str]):
    """
    Compara elementos de Activity.department contra um ou mais executores
    (disjunção OR) ignorando acentos, caixa e wrapper 'ARPE (...)'.
    """
    targets: list[str] = []
    seen: set[str] = set()
    for raw in executors_raw:
        cleaned = clean_executor_label(raw)
        if not cleaned:
            continue
        folded = fold_accents(cleaned)
        for candidate in (folded, f"arpe ({folded})"):
            if candidate not in seen:
                seen.add(candidate)
                targets.append(candidate)

    dept_elem = func.unnest(Activity.department).column_valued("dept_elem")
    elem_folded = func.trim(_fold_sql_column(dept_elem))
    if len(targets) == 2:
        return exists(
            select(1).where(or_(elem_folded == targets[0], elem_folded == targets[1]))
        )
    return exists(select(1).where(elem_folded.in_(targets)))


def _build_executor_match_clause(executor_raw: str):
    """
    Compara elementos de Activity.department ignorando acentos e caixa (upper/lower).
    """
    return _build_executors_match_clause([executor_raw])


def build_full_row_search_clause(search: str):
    """
    Constroi clausula OR abrangendo todas as colunas relevantes da linha (RF04),
    com escape seguro de curingas LIKE ('\\', '%', '_') e tolerancia a acentos (RNF01).
    """
    cleaned = search.strip()
    if not cleaned:
        return None

    pattern = f"%{escape_like_term(fold_accents(cleaned))}%"
    searchable_columns = (
        Project.name,
        Activity.mrae,
        Activity.instrument,
        Activity.clause,
        Activity.phase,
        Activity.thematic_group,
        Activity.nature,
        Activity.description,
        Activity.prior_step,
        Activity.prior_step_deadline,
        Activity.prior_step_deadline_text,
        Activity.primary_responsible,
        Activity.department,
        Activity.contractual_deadline_text,
        Activity.periodicity,
        Activity.start_date,
        Activity.initial_deadline_text,
        Activity.deadline,
        Activity.final_deadline_text,
        Activity.working_days,
        Activity.new_date,
        Activity.actual_start_date,
        Activity.actual_end_date,
        Activity.status,
        Activity.observations,
        Activity.sei_number,
        Activity.object_summary,
        Activity.arpe_entry_date,
        Activity.arpe_entry_date_text,
        Activity.arpe_final_date,
        Activity.arpe_final_date_text,
        Activity.arpe_status,
        Activity.sei_2,
        Activity.summary,
        func.jsonb_path_query_array(
            func.coalesce(Activity.arpe_ciclos, cast(literal("[]"), JSONB)),
            cast(literal("$[*].*"), JSONPATH),
        ),
        Activity.group_item,
        Activity.contract,
        Activity.step_number,
        Activity.delay_justification_problem,
        Activity.delay_justification_action,
        Activity.delay_justification_responsible,
    )
    return or_(*[_fold_sql_column(col).like(pattern, escape="\\") for col in searchable_columns])


def _column_in_period_clause(
    column,
    period_start: date | None,
    period_end: date | None,
):
    conditions = [column.is_not(None)]
    if period_start is not None:
        conditions.append(column >= period_start)
    if period_end is not None:
        conditions.append(column <= period_end)
    return and_(*conditions)


def build_period_filter_clause(
    period_start: date | None,
    period_end: date | None,
    effective_deadline,
    period_ref: str | None = "ambos",
):
    """
    Traduz RN04 para predicado SQLAlchemy (espelhando matches_period_scope):
    - 'ambos' (padrão):
      * Início e Fim informados: contenção estrita nas duas pontas — exige ao menos
        uma data preenchida e que toda data existente (start_date e/ou effective_deadline)
        caia dentro de [Início..Fim];
      * Apenas Início informado: start_date >= Início (independente do Prazo Final);
      * Apenas Fim informado: effective_deadline <= Fim e (start_date IS NULL ou start_date <= Fim).
    - 'final': effective_deadline em [Início..Fim].
    - 'inicial': start_date em [Início..Fim].
    """
    ref = normalize_period_ref(period_ref)
    if period_start is None and period_end is None:
        return None

    if ref == "inicial":
        return _column_in_period_clause(Activity.start_date, period_start, period_end)

    if ref == "final":
        return _column_in_period_clause(effective_deadline, period_start, period_end)

    # ref == "ambos"
    if period_start is not None and period_end is not None:
        return and_(
            or_(Activity.start_date.is_not(None), effective_deadline.is_not(None)),
            or_(
                Activity.start_date.is_(None),
                and_(
                    Activity.start_date >= period_start,
                    Activity.start_date <= period_end,
                ),
            ),
            or_(
                effective_deadline.is_(None),
                and_(
                    effective_deadline >= period_start,
                    effective_deadline <= period_end,
                ),
            ),
        )
    if period_start is not None:
        return and_(Activity.start_date.is_not(None), Activity.start_date >= period_start)
    return and_(
        effective_deadline.is_not(None),
        effective_deadline <= period_end,
        or_(Activity.start_date.is_(None), Activity.start_date <= period_end),
    )


def build_activity_where_clauses(params: ActivityQueryParams) -> tuple[list, tuple]:
    """
    Monta todas as clausulas WHERE combinadas em AND e retorna tambem as expressoes de status.
    """
    today = params.reference_date or datetime.now(RECIFE_TZ).date()
    effective_deadline, is_done, is_late, is_in_progress, is_to_start = build_status_predicates(
        today
    )
    clauses = []

    if params.activity_id:
        clauses.append(Activity.id == params.activity_id)

    if params.search and params.search.strip():
        search_clause = build_full_row_search_clause(params.search)
        if search_clause is not None:
            clauses.append(search_clause)

    if params.mrae and params.mrae.strip().lower() not in ("todos", "todas"):
        clauses.append(
            func.trim(_fold_sql_column(Activity.mrae)) == fold_accents(params.mrae.strip())
        )

    instrumentos = normalize_multi_filter_values(params.instrumento)
    if len(instrumentos) == 1:
        clauses.append(
            func.trim(_fold_sql_column(Activity.instrument))
            == fold_accents(instrumentos[0])
        )
    elif len(instrumentos) > 1:
        clauses.append(
            func.trim(_fold_sql_column(Activity.instrument)).in_(
                [fold_accents(item) for item in instrumentos]
            )
        )

    projects = normalize_multi_filter_values(params.project)
    if len(projects) == 1:
        clauses.append(
            func.trim(_fold_sql_column(Project.name)) == fold_accents(projects[0])
        )
    elif len(projects) > 1:
        clauses.append(
            func.trim(_fold_sql_column(Project.name)).in_(
                [fold_accents(item) for item in projects]
            )
        )

    raw_executors = (
        *normalize_multi_filter_values(params.executor),
        *normalize_multi_filter_values(params.coordenadoria),
    )
    cleaned_executors: list[str] = []
    seen_executors: set[str] = set()
    for exec_val in raw_executors:
        cleaned_exec = clean_executor_label(exec_val)
        if not cleaned_exec:
            continue
        folded_exec = fold_accents(cleaned_exec)
        if folded_exec not in seen_executors:
            seen_executors.add(folded_exec)
            cleaned_executors.append(cleaned_exec)
    if cleaned_executors:
        clauses.append(_build_executors_match_clause(cleaned_executors))

    if params.responsavel and params.responsavel.strip():
        cleaned_resp = clean_executor_label(params.responsavel)
        resp_pattern = f"%{escape_like_term(fold_accents(params.responsavel.strip()))}%"
        clauses.append(
            or_(
                _build_executor_match_clause(cleaned_resp),
                _fold_sql_column(Activity.primary_responsible).like(
                    resp_pattern, escape="\\"
                ),
            )
        )

    period_start, period_end = resolve_period_bounds(
        mes_inicial=params.mes_inicial,
        mes_final=params.mes_final,
        ano_inicial=params.ano_inicial,
        ano_final=params.ano_final,
    )
    period_clause = build_period_filter_clause(
        period_start,
        period_end,
        effective_deadline,
        period_ref=params.periodo_ref,
    )
    if period_clause is not None:
        clauses.append(period_clause)

    status_tokens = parse_status_filter_tokens(params.status_filter)
    status_predicate_map = {
        "ok": is_done,
        "warn": is_in_progress,
        "pending": is_to_start,
        "late": is_late,
    }
    status_predicates = []
    for token_kind, token_val in status_tokens:
        if token_kind == "canonical" and token_val in status_predicate_map:
            status_predicates.append(status_predicate_map[token_val])
        elif token_kind == "custom":
            status_predicates.append(
                func.trim(_fold_sql_column(Activity.status)) == token_val
            )
    if len(status_predicates) == 1:
        clauses.append(status_predicates[0])
    elif len(status_predicates) > 1:
        clauses.append(or_(*status_predicates))

    naturezas = normalize_multi_filter_values(params.natureza)
    if len(naturezas) == 1:
        clauses.append(
            func.trim(_fold_sql_column(Activity.nature))
            == fold_accents(naturezas[0])
        )
    elif len(naturezas) > 1:
        clauses.append(
            func.trim(_fold_sql_column(Activity.nature)).in_(
                [fold_accents(item) for item in naturezas]
            )
        )

    if params.prazo is not None:
        prazo_final = today + timedelta(days=params.prazo)
        clauses.append(
            and_(
                not_(is_done),
                effective_deadline.is_not(None),
                effective_deadline >= today,
                effective_deadline <= prazo_final,
            )
        )

    return clauses, (is_done, is_late, is_in_progress, is_to_start)


def _safe_arpe_cycles_array_expr():
    """Garante um JSONB array válido mesmo quando arpe_ciclos é SQL NULL ou JSONB 'null'."""
    return case(
        (func.jsonb_typeof(Activity.arpe_ciclos) == "array", Activity.arpe_ciclos),
        else_=cast(literal("[]"), JSONB),
    )


def _latest_arpe_cycle_date_expr(json_key: str, fallback_column):
    """
    Retorna expressão SQL escalar com a maior data ISO válida entre os ciclos ARPE (1–5),
    com fallback para a coluna legada correspondente (ciclo 1).
    """
    cycle_elem = func.jsonb_array_elements(_safe_arpe_cycles_array_expr()).table_valued(
        "value"
    )
    raw_val = cycle_elem.c.value.op("->>")(json_key)
    subq = (
        select(func.max(cast(raw_val, Date)))
        .select_from(cycle_elem)
        .where(raw_val.op("~")(r"^\d{4}-\d{2}-\d{2}$"))
        .scalar_subquery()
    )
    return func.coalesce(subq, fallback_column)


def _latest_arpe_cycle_sei_expr():
    """
    Retorna o SEI preenchido do ciclo ARPE mais recente (maior número de ciclo 1–5),
    com fallback para Activity.sei_2.
    """
    cycle_elem = func.jsonb_array_elements(_safe_arpe_cycles_array_expr()).table_valued(
        "value"
    )
    raw_sei = func.nullif(func.trim(cycle_elem.c.value.op("->>")("sei")), "")
    cycle_num = cast(cycle_elem.c.value.op("->>")("ciclo"), Text)
    subq = (
        select(raw_sei)
        .select_from(cycle_elem)
        .where(raw_sei.is_not(None))
        .order_by(cycle_num.desc())
        .limit(1)
        .scalar_subquery()
    )
    return func.nullif(func.trim(_fold_sql_column(func.coalesce(subq, Activity.sei_2))), "")


def _build_activity_order_by_clauses(
    params: ActivityQueryParams,
    status_predicates: tuple,
) -> tuple:
    """
    Constrói a ordenação server-side determinística sobre todo o recorte filtrado:
    - NULLS LAST em ambas as direções (asc/desc) para que vazios nunca ocupem as extremidades;
    - Datas: mais recente -> mais antiga (desc) ou mais antiga -> mais recente (asc);
    - Status: progressão real (Concluído -> Em andamento -> Outros -> Atrasado -> A Iniciar em desc,
      e inverso em asc);
    - Textos: ordenação normalizada sem acentos/caixa, vazios sempre no final.
    """
    is_done, is_late, is_in_progress, is_to_start = status_predicates
    effective_deadline = Activity.deadline
    default_tie_breakers = (
        Activity.start_date.asc().nulls_last(),
        effective_deadline.asc().nulls_last(),
        Project.name.asc(),
        Activity.mrae.asc().nulls_last(),
        Activity.step_number.asc().nulls_last(),
        Activity.created_at.asc(),
        Activity.id.asc(),
    )

    canonical_field, direction = normalize_sort_params(params.sort_by, params.sort_dir)
    if canonical_field is None:
        return default_tie_breakers

    def _ordered(expr):
        return (
            expr.desc().nulls_last()
            if direction == "desc"
            else expr.asc().nulls_last()
        )

    def _clean_text(column):
        return func.nullif(func.trim(_fold_sql_column(column)), "")

    if canonical_field == "projeto":
        primary = (_ordered(_clean_text(Project.name)),)
    elif canonical_field == "mrae":
        primary = (_ordered(_clean_text(Activity.mrae)),)
    elif canonical_field == "instrument":
        primary = (_ordered(_clean_text(func.coalesce(Activity.instrument, Activity.contract))),)
    elif canonical_field == "atividade":
        primary = (_ordered(_clean_text(Activity.description)),)
    elif canonical_field == "responsavel":
        normalized_exec = func.nullif(
            func.trim(
                func.regexp_replace(
                    _fold_sql_column(func.array_to_string(Activity.department, ", ")),
                    r"arpe\s*\(([^)]+)\)",
                    r"\1",
                    "g",
                )
            ),
            "",
        )
        exec_expr = case(
            (
                or_(
                    Activity.department.is_(None),
                    func.cardinality(Activity.department) == 0,
                    normalized_exec == "sem setor",
                ),
                None,
            ),
            else_=normalized_exec,
        )
        primary = (_ordered(exec_expr),)
    elif canonical_field == "data_inicio":
        primary = (
            _ordered(Activity.start_date),
            _ordered(effective_deadline),
        )
    elif canonical_field == "data_fim":
        primary = (
            _ordered(effective_deadline),
            _ordered(Activity.start_date),
        )
    elif canonical_field == "status":
        # Progressão nas extremidades:
        # desc -> Concluído (4) -> Em andamento (3) -> Customizados (2) -> Atrasado (1) -> A Iniciar (0)
        # asc  -> A Iniciar (0) -> Atrasado (1) -> Customizados (2) -> Em andamento (3) -> Concluído (4)
        status_rank = case(
            (is_done, 4),
            (is_in_progress, 3),
            (is_late, 1),
            (is_to_start, 0),
            else_=2,
        )
        primary = (
            _ordered(status_rank),
            _ordered(_clean_text(Activity.status)),
        )
    elif canonical_field == "nature":
        primary = (_ordered(_clean_text(Activity.nature)),)
    elif canonical_field == "sei_number":
        primary = (_ordered(_clean_text(Activity.sei_number)),)
    elif canonical_field == "object_summary":
        primary = (_ordered(_clean_text(Activity.object_summary)),)
    elif canonical_field == "arpe_entry_date":
        primary = (_ordered(_latest_arpe_cycle_date_expr("data_entrada", Activity.arpe_entry_date)),)
    elif canonical_field == "arpe_final_date":
        primary = (_ordered(_latest_arpe_cycle_date_expr("data_final", Activity.arpe_final_date)),)
    elif canonical_field == "sei_2":
        primary = (_ordered(_latest_arpe_cycle_sei_expr()),)
    else:
        return default_tie_breakers

    return (*primary, *default_tie_breakers)


def build_activities_select_and_kpis_queries(params: ActivityQueryParams):
    """
    Constroi as queries SQLAlchemy para: (items_stmt, kpis_stmt).
    """
    clauses, status_predicates = build_activity_where_clauses(params)
    is_done, is_late, is_in_progress, is_to_start = status_predicates

    items_stmt = (
        select(Activity, Project.name.label("project_name"))
        .select_from(Activity)
        .join(Project, Project.id == Activity.project_id)
    )
    kpis_stmt = (
        select(
            func.count().label("total"),
            func.coalesce(func.sum(case((is_done, 1), else_=0)), 0).label("concluidas"),
            func.coalesce(func.sum(case((is_late, 1), else_=0)), 0).label("atrasadas"),
            func.coalesce(func.sum(case((is_in_progress, 1), else_=0)), 0).label(
                "em_andamento"
            ),
            func.coalesce(func.sum(case((is_to_start, 1), else_=0)), 0).label("a_iniciar"),
        )
        .select_from(Activity)
        .join(Project, Project.id == Activity.project_id)
    )

    if clauses:
        items_stmt = items_stmt.where(*clauses)
        kpis_stmt = kpis_stmt.where(*clauses)

    safe_page = max(1, params.page)
    safe_limit = max(1, min(params.limit, 500))
    offset = (safe_page - 1) * safe_limit

    order_clauses = _build_activity_order_by_clauses(params, status_predicates)
    items_stmt = items_stmt.order_by(*order_clauses).limit(safe_limit).offset(offset)
    return items_stmt, kpis_stmt


def build_activities_export_query(params: ActivityQueryParams):
    """
    Constrói a query SQLAlchemy para exportação completa do recorte filtrado
    (mesmos filtros combinados e mesma ordenação selecionada na tabela, sem paginação).
    """
    clauses, status_predicates = build_activity_where_clauses(params)

    export_stmt = (
        select(Activity, Project.name.label("project_name"))
        .select_from(Activity)
        .join(Project, Project.id == Activity.project_id)
    )
    if clauses:
        export_stmt = export_stmt.where(*clauses)

    order_clauses = _build_activity_order_by_clauses(params, status_predicates)
    export_stmt = export_stmt.order_by(*order_clauses)
    return export_stmt


async def query_activities_for_export(
    db: AsyncSession,
    params: ActivityQueryParams,
) -> list[tuple[Activity, str]]:
    """Executa a busca completa sem paginação para geração do arquivo Excel."""
    export_stmt = build_activities_export_query(params)
    rows = (await db.execute(export_stmt)).all()
    return [(activity, project_name) for activity, project_name in rows]


async def _load_filter_metadata(
    db: AsyncSession,
    project: str | Sequence[str] | None = None,
) -> tuple[list[str], list[str], list[str], list[str], list[str], list[str]]:
    proj_result = await db.execute(select(Project.name).order_by(Project.name.asc()))
    projetos = [p for p in proj_result.scalars().all() if p]

    selected_projects = normalize_multi_filter_values(project)
    if len(selected_projects) == 1:
        project_clause = func.trim(_fold_sql_column(Project.name)) == fold_accents(
            selected_projects[0]
        )
    elif len(selected_projects) > 1:
        project_clause = func.trim(_fold_sql_column(Project.name)).in_(
            [fold_accents(item) for item in selected_projects]
        )
    else:
        project_clause = None

    mrae_stmt = (
        select(func.trim(Activity.mrae))
        .where(Activity.mrae.is_not(None), func.trim(Activity.mrae) != "")
        .distinct()
        .order_by(func.trim(Activity.mrae).asc())
    )
    inst_stmt = (
        select(func.trim(Activity.instrument))
        .where(Activity.instrument.is_not(None), func.trim(Activity.instrument) != "")
        .distinct()
        .order_by(func.trim(Activity.instrument).asc())
    )
    dept_stmt = select(Activity.department).where(Activity.department.is_not(None))
    status_stmt = (
        select(func.trim(Activity.status))
        .where(Activity.status.is_not(None), func.trim(Activity.status) != "")
        .distinct()
        .order_by(func.trim(Activity.status).asc())
    )
    nature_stmt = (
        select(func.trim(Activity.nature))
        .where(Activity.nature.is_not(None), func.trim(Activity.nature) != "")
        .distinct()
        .order_by(func.trim(Activity.nature).asc())
    )

    if project_clause is not None:
        mrae_stmt = mrae_stmt.join(Project, Project.id == Activity.project_id).where(project_clause)
        inst_stmt = inst_stmt.join(Project, Project.id == Activity.project_id).where(project_clause)
        dept_stmt = dept_stmt.join(Project, Project.id == Activity.project_id).where(project_clause)
        status_stmt = status_stmt.join(Project, Project.id == Activity.project_id).where(project_clause)
        nature_stmt = nature_stmt.join(Project, Project.id == Activity.project_id).where(project_clause)

    mrae_result = await db.execute(mrae_stmt)
    mraes = [m for m in mrae_result.scalars().all() if m]

    inst_result = await db.execute(inst_stmt)
    instrumentos = [i for i in inst_result.scalars().all() if i]

    dept_result = await db.execute(dept_stmt)
    executores_set: set[str] = set()
    for depts in dept_result.scalars().all():
        if not depts:
            continue
        for dept in depts:
            cleaned = clean_executor_label(dept)
            if cleaned and cleaned != "Sem Setor":
                executores_set.add(cleaned)

    status_result = await db.execute(status_stmt)
    custom_statuses: dict[str, str] = {}
    for raw_status in status_result.scalars().all():
        if not raw_status:
            continue
        trimmed = raw_status.strip()
        if not trimmed:
            continue
        if normalize_status_filter_key(trimmed) is not None:
            continue
        folded = fold_accents(trimmed)
        custom_statuses.setdefault(folded, trimmed)

    statuses = [
        *CANONICAL_STATUS_LABELS,
        *sorted(custom_statuses.values(), key=fold_accents),
    ]

    nature_result = await db.execute(nature_stmt)
    nature_map: dict[str, str] = {}
    for raw_nature in nature_result.scalars().all():
        if not raw_nature:
            continue
        trimmed = raw_nature.strip()
        if not trimmed:
            continue
        nature_map.setdefault(fold_accents(trimmed), trimmed)
    naturezas = sorted(nature_map.values(), key=fold_accents)

    return projetos, mraes, instrumentos, sorted(executores_set), statuses, naturezas


async def _load_contract_links_map(
    db: AsyncSession,
    rows: list,
) -> dict[tuple[UUID, str], str]:
    needed_contracts = {
        (activity.project_id, contract)
        for activity, _project_name in rows
        for contract in _split_contracts(activity.contract)
    }
    if not needed_contracts:
        return {}

    link_result = await db.execute(
        select(ContractLink).where(
            or_(
                *[
                    and_(
                        ContractLink.project_id == proj_id,
                        ContractLink.contract == contract,
                    )
                    for proj_id, contract in needed_contracts
                ]
            )
        )
    )
    return {
        (link.project_id, link.contract): link.url
        for link in link_result.scalars().all()
    }


def _map_row_to_schema(
    activity: Activity,
    project_name: str,
    contract_lookup: dict[tuple[UUID, str], str],
) -> ActivityOutSchema:
    contract_links = [
        {
            "contract": contract,
            "url": contract_lookup.get((activity.project_id, contract)),
        }
        for contract in _split_contracts(activity.contract)
    ]
    first_contract_url = next(
        (item["url"] for item in contract_links if item["url"]),
        None,
    )
    return ActivityOutSchema(
        id=activity.id,
        project_id=activity.project_id,
        project_name=project_name,
        source_row_key=activity.source_row_key,
        mrae=activity.mrae,
        instrument=activity.instrument,
        clause=activity.clause,
        phase=activity.phase,
        thematic_group=activity.thematic_group,
        nature=activity.nature,
        description=activity.description,
        prior_step=activity.prior_step,
        prior_step_deadline=activity.prior_step_deadline,
        prior_step_deadline_text=activity.prior_step_deadline_text,
        primary_responsible=activity.primary_responsible,
        sei_number=activity.sei_number,
        department=activity.department,
        contractual_deadline_text=activity.contractual_deadline_text,
        periodicity=activity.periodicity,
        start_date=activity.start_date,
        initial_deadline_text=activity.initial_deadline_text,
        deadline=activity.deadline,
        final_deadline_text=activity.final_deadline_text,
        working_days=activity.working_days,
        new_date=activity.new_date,
        status=activity.status,
        observations=activity.observations,
        object_summary=activity.object_summary,
        arpe_entry_date=activity.arpe_entry_date,
        arpe_entry_date_text=activity.arpe_entry_date_text,
        arpe_final_date=activity.arpe_final_date,
        arpe_final_date_text=activity.arpe_final_date_text,
        arpe_status=activity.arpe_status,
        sei_2=activity.sei_2,
        summary=activity.summary,
        arpe_ciclos=activity.arpe_ciclos or [],
        group_item=activity.group_item,
        contract=activity.contract,
        contract_url=first_contract_url,
        contract_links=contract_links,
        step_number=activity.step_number,
        actual_start_date=activity.actual_start_date,
        actual_end_date=activity.actual_end_date,
        delay_justification_problem=activity.delay_justification_problem,
        delay_justification_action=activity.delay_justification_action,
        delay_justification_responsible=activity.delay_justification_responsible,
        created_at=activity.created_at,
        updated_at=activity.updated_at,
    )


async def query_paginated_activities(
    db: AsyncSession,
    params: ActivityQueryParams,
) -> PaginatedActivitiesOut:
    """
    Executa consulta combinada (AND) + busca full-row + calculo dos KPIs reativos
    (incluindo eventuais status customizados da planilha) e retorna os metadados
    dinamicos de filtros.
    """
    items_stmt, kpis_stmt = build_activities_select_and_kpis_queries(params)

    projetos, mraes, instrumentos, executores, statuses, naturezas = (
        await _load_filter_metadata(db, project=params.project)
    )

    kpi_row = (await db.execute(kpis_stmt)).one()

    # Só dispara agregação de status customizados quando existem status além dos 4 padrões
    outros_status: dict[str, int] = {}
    has_custom_statuses = len(statuses) > len(CANONICAL_STATUS_LABELS)
    if has_custom_statuses:
        clauses, (is_done, is_late, is_in_progress, is_to_start) = (
            build_activity_where_clauses(params)
        )
        custom_stmt = (
            select(
                func.trim(Activity.status).label("status_label"),
                func.count().label("cnt"),
            )
            .select_from(Activity)
            .join(Project, Project.id == Activity.project_id)
            .where(
                not_(is_done),
                not_(is_late),
                not_(is_in_progress),
                not_(is_to_start),
                Activity.status.is_not(None),
                func.trim(Activity.status) != "",
            )
            .group_by(func.trim(Activity.status))
            .order_by(func.trim(Activity.status).asc())
        )
        if clauses:
            custom_stmt = custom_stmt.where(*clauses)
        custom_rows = (await db.execute(custom_stmt)).all()
        for label, cnt in custom_rows:
            if label and cnt:
                outros_status[str(label).strip()] = int(cnt)

    kpis = ActivityKpisOut(
        total=int(kpi_row.total or 0),
        concluidas=int(kpi_row.concluidas or 0),
        atrasadas=int(kpi_row.atrasadas or 0),
        em_andamento=int(kpi_row.em_andamento or 0),
        a_iniciar=int(kpi_row.a_iniciar or 0),
        outros_status=outros_status,
    )

    rows = (await db.execute(items_stmt)).all()
    contract_lookup = await _load_contract_links_map(db, rows)
    activities_out = [
        _map_row_to_schema(activity, project_name, contract_lookup)
        for activity, project_name in rows
    ]

    return PaginatedActivitiesOut(
        total=kpis.total,
        page=max(1, params.page),
        limit=max(1, min(params.limit, 500)),
        activities=activities_out,
        kpis=kpis,
        coordenadorias=executores,
        projetos=projetos,
        mraes=mraes,
        instrumentos=instrumentos,
        executores=executores,
        statuses=statuses,
        naturezas=naturezas,
    )
