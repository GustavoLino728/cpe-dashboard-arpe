import calendar
import re
import unicodedata
from collections.abc import Sequence
from datetime import date

MIN_FILTER_YEAR = 2024
MAX_FILTER_YEAR = 2100
VALID_PERIOD_REFS = ("ambos", "final", "inicial")
VALID_SORT_DIRECTIONS = ("asc", "desc")

_SORT_FIELD_ALIASES: dict[str, str] = {
    "projeto": "projeto",
    "project": "projeto",
    "tabela": "projeto",
    "mrae": "mrae",
    "instrument": "instrument",
    "instrumento": "instrument",
    "atividade": "atividade",
    "acao": "atividade",
    "description": "atividade",
    "responsavel": "responsavel",
    "executor": "responsavel",
    "data_inicio": "data_inicio",
    "start_date": "data_inicio",
    "prazo_inicial": "data_inicio",
    "data_fim": "data_fim",
    "deadline": "data_fim",
    "prazo_final": "data_fim",
    "status": "status",
    "nature": "nature",
    "natureza": "nature",
    "sei_number": "sei_number",
    "sei": "sei_number",
    "object_summary": "object_summary",
    "resumo_objeto": "object_summary",
    "arpe_entry_date": "arpe_entry_date",
    "arpe_final_date": "arpe_final_date",
    "sei_2": "sei_2",
}

DEFAULT_DESC_SORT_FIELDS: frozenset[str] = frozenset(
    {
        "data_inicio",
        "data_fim",
        "arpe_entry_date",
        "arpe_final_date",
        "status",
    }
)

_ISO_MONTH_RE = re.compile(r"^(\d{4})-(\d{1,2})$")
_BR_MONTH_RE = re.compile(r"^(\d{1,2})/(\d{4})$")
_MONTH_ONLY_RE = re.compile(r"^(\d{1,2})$")
_ARPE_WRAPPER_RE = re.compile(r"^ARPE\s*\(([^)]+)\)$", re.IGNORECASE)


def _validate_year(year: int, label: str = "") -> int:
    if not MIN_FILTER_YEAR <= year <= MAX_FILTER_YEAR:
        suffix = f" {label}" if label else ""
        raise ValueError(
            f"Ano{suffix} fora do intervalo permitido ({MIN_FILTER_YEAR} a {MAX_FILTER_YEAR}): '{year}'."
        )
    return year


def _validate_month(month: int, raw_value: str) -> int:
    if not 1 <= month <= 12:
        raise ValueError(f"Mês fora do intervalo 1..12: '{raw_value}'.")
    return month


def parse_month_bounds(month_value: str | None) -> tuple[date, date] | None:
    """
    Converte 'YYYY-MM' ou 'MM/YYYY' para (primeiro_dia_do_mes, ultimo_dia_do_mes).
    Retorna None quando vazio e lanca ValueError em formato/mes/ano invalido.
    """
    if month_value is None:
        return None
    cleaned = month_value.strip()
    if not cleaned:
        return None

    iso_match = _ISO_MONTH_RE.match(cleaned)
    br_match = _BR_MONTH_RE.match(cleaned)
    if iso_match:
        year, month = int(iso_match.group(1)), int(iso_match.group(2))
    elif br_match:
        month, year = int(br_match.group(1)), int(br_match.group(2))
    else:
        raise ValueError(
            f"Formato de mês inválido: '{month_value}'. Use AAAA-MM, MM/AAAA ou mês (1..12) com ano."
        )

    _validate_year(year)
    _validate_month(month, month_value)

    last_day = calendar.monthrange(year, month)[1]
    return date(year, month, 1), date(year, month, last_day)


def _resolve_single_period_bound(
    month_value: str | None,
    year_value: int | None,
    *,
    is_end: bool,
    label: str,
) -> date | None:
    cleaned_month = month_value.strip() if month_value else ""

    if year_value is not None:
        year = _validate_year(year_value, label)
        if not cleaned_month:
            return date(year, 12, 31) if is_end else date(year, 1, 1)

        month_only = _MONTH_ONLY_RE.match(cleaned_month)
        if month_only:
            month = _validate_month(int(month_only.group(1)), cleaned_month)
            last_day = calendar.monthrange(year, month)[1]
            return date(year, month, last_day) if is_end else date(year, month, 1)

        bounds = parse_month_bounds(cleaned_month)
        assert bounds is not None
        return bounds[1] if is_end else bounds[0]

    if not cleaned_month:
        return None

    if _MONTH_ONLY_RE.match(cleaned_month):
        raise ValueError(f"Informe o ano {label} ao selecionar o mês {label}.")

    bounds = parse_month_bounds(cleaned_month)
    assert bounds is not None
    return bounds[1] if is_end else bounds[0]


def resolve_period_bounds(
    mes_inicial: str | None = None,
    mes_final: str | None = None,
    ano_inicial: int | None = None,
    ano_final: int | None = None,
) -> tuple[date | None, date | None]:
    """
    Resolve os limites [data_inicial, data_final] aceitando:
    - Campos separados: ano_inicial/ano_final obrigatorios (2024..2100) + mes opcional (1..12);
    - Retrocompatibilidade com mes_inicial/mes_final em 'YYYY-MM' ou 'MM/YYYY'.
    """
    period_start = _resolve_single_period_bound(
        mes_inicial, ano_inicial, is_end=False, label="inicial"
    )
    period_end = _resolve_single_period_bound(
        mes_final, ano_final, is_end=True, label="final"
    )

    if period_start is not None and period_end is not None and period_start > period_end:
        raise ValueError("Período inicial não pode ser posterior ao período final.")

    return period_start, period_end


def fold_accents(value: str) -> str:
    """
    Remove marcas diacriticas e normaliza caixa para comparacoes tolerantes a acentuacao.
    """
    decomposed = unicodedata.normalize("NFKD", value)
    without_marks = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return without_marks.lower()


def escape_like_term(term: str) -> str:
    """
    Escapa curingas SQL LIKE ('\\', '%' e '_') antes de montar filtros ILIKE (RNF01).
    """
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def clean_executor_label(name: str | None) -> str:
    """
    Extrai sigla canonica de executores (ex.: 'ARPE (DSAN)' -> 'DSAN') removendo espacos.
    """
    if not name:
        return ""
    trimmed = name.strip()
    match = _ARPE_WRAPPER_RE.match(trimmed)
    if match:
        return match.group(1).strip()
    return trimmed


def normalize_multi_filter_values(
    raw: str | Sequence[str] | None,
    *,
    split_commas: bool = False,
) -> tuple[str, ...]:
    """
    Normaliza parâmetros de filtro de múltipla escolha aceitando string única
    ou lista de valores repetidos na query string, ignorando 'todos'/'todas' e duplicatas.
    """
    if raw is None:
        return ()

    raw_items: list[str]
    if isinstance(raw, str):
        raw_items = [raw]
    else:
        raw_items = [str(item) for item in raw if item is not None]

    normalized: list[str] = []
    seen: set[str] = set()
    for item in raw_items:
        parts = item.split(",") if split_commas else [item]
        for part in parts:
            cleaned = part.strip()
            if not cleaned:
                continue
            folded = fold_accents(cleaned)
            if folded in ("todos", "todas"):
                continue
            if folded not in seen:
                seen.add(folded)
                normalized.append(cleaned)
    return tuple(normalized)


def normalize_status_filter_key(status_filter: str | None) -> str | None:
    """
    Normaliza chaves de API ('ok', 'warn', 'pending', 'late') ou rotulos de UI para chave canonica.
    """
    if not status_filter:
        return None
    cleaned = fold_accents(status_filter.strip())
    if not cleaned or cleaned in ("todos", "todas"):
        return None
    if cleaned == "ok" or "conclu" in cleaned:
        return "ok"
    if cleaned == "warn" or "andamento" in cleaned:
        return "warn"
    if cleaned == "late" or "atrasad" in cleaned:
        return "late"
    if cleaned == "pending" or "iniciar" in cleaned or "iniciado" in cleaned:
        return "pending"
    return None


def normalize_status_filter_keys(
    status_filter: str | Sequence[str] | None,
) -> tuple[str, ...]:
    """
    Normaliza múltiplos filtros de status ('pending', 'warn', 'ok', 'late' ou rótulos PT-BR)
    sem duplicatas, preservando a ordem informada.
    """
    raw_values = normalize_multi_filter_values(status_filter, split_commas=True)
    keys: list[str] = []
    seen: set[str] = set()
    for val in raw_values:
        key = normalize_status_filter_key(val)
        if key and key not in seen:
            seen.add(key)
            keys.append(key)
    return tuple(keys)


CANONICAL_STATUS_LABELS: tuple[str, ...] = (
    "A Iniciar",
    "Em andamento",
    "Concluído",
    "Atrasado",
)


def parse_status_filter_tokens(
    status_filter: str | Sequence[str] | None,
) -> tuple[tuple[str, str], ...]:
    """
    Interpreta filtros de status (único ou múltiplos) aceitando tanto os 4 status
    padrão ('pending'/'A Iniciar', 'warn'/'Em andamento', 'ok'/'Concluído',
    'late'/'Atrasado') quanto qualquer status customizado criado na planilha.

    Retorna tuplas ('canonical', key) ou ('custom', folded_label).
    """
    raw_values = normalize_multi_filter_values(status_filter, split_commas=True)
    tokens: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for val in raw_values:
        canonical = normalize_status_filter_key(val)
        token = ("canonical", canonical) if canonical else ("custom", fold_accents(val))
        if token not in seen:
            seen.add(token)
            tokens.append(token)
    return tuple(tokens)


def classify_effective_status(
    raw_status: str | None,
    effective_deadline: date | None = None,
    reference_date: date | None = None,
) -> str:
    """
    Classifica o status da atividade respeitando integralmente o valor preenchido
    na planilha (sem conversão automática para 'Atrasado' por prazo vencido).
    Status novos criados na planilha são preservados verbatim.
    """
    _ = effective_deadline, reference_date
    cleaned = re.sub(r"\s+", " ", (raw_status or "")).strip()
    if not cleaned:
        return "A Iniciar"
    folded = fold_accents(cleaned)

    if "conclu" in folded:
        return "Concluído"
    if "atrasad" in folded:
        return "Atrasado"
    if "andamento" in folded or "em_andamento" in folded:
        return "Em andamento"
    if "iniciar" in folded or "iniciado" in folded:
        return "A Iniciar"
    return cleaned


def normalize_period_ref(period_ref: str | None) -> str:
    """
    Normaliza a referência temporal do filtro de período:
    - 'ambos' (padrão): contenção estrita nas duas pontas quando Início e Fim são
      informados (toda data existente deve cair em [Início..Fim]); com apenas Início
      filtra Prazo Inicial >= Início; com apenas Fim filtra Prazo Final <= Fim;
    - 'final': somente atividades cujo Prazo Final (vencimento) caia no período;
    - 'inicial': somente atividades cujo Prazo Inicial caia no período.
    """
    if not period_ref or not period_ref.strip():
        return "ambos"
    cleaned = fold_accents(period_ref.strip())
    aliases = {
        "ambos": "ambos",
        "inicio_ou_fim": "ambos",
        "final": "final",
        "prazo_final": "final",
        "vencimento": "final",
        "inicial": "inicial",
        "prazo_inicial": "inicial",
    }
    normalized = aliases.get(cleaned)
    if normalized is None:
        raise ValueError(
            f"Referência de período inválida: '{period_ref}'. Use 'ambos', 'final' ou 'inicial'."
        )
    return normalized


def matches_period_scope(
    start_date: date | None,
    effective_deadline: date | None,
    period_start: date | None,
    period_end: date | None,
    period_ref: str | None = "ambos",
) -> bool:
    """
    RN04 — Regra definitiva de filtro por período (fidelidade estrita nas duas pontas):
    - 'ambos' (padrão):
      * Com Início e Fim: exige ao menos uma data preenchida e que TODA data existente
        (Prazo Inicial e/ou Prazo Final) esteja dentro de [Início..Fim] — nunca exibe
        atividades iniciadas antes de Início nem encerradas após Fim;
      * Apenas Início: Prazo Inicial >= Início (independente do Prazo Final);
      * Apenas Fim: Prazo Final <= Fim e Prazo Inicial (quando existir) <= Fim.
    - 'final': exige Prazo Final dentro de [Início..Fim] (respeitando limites abertos).
    - 'inicial': exige Prazo Inicial dentro de [Início..Fim] (respeitando limites abertos).
    """
    ref = normalize_period_ref(period_ref)
    if period_start is None and period_end is None:
        return True

    def _in_range(candidate: date | None) -> bool:
        if candidate is None:
            return False
        if period_start is not None and candidate < period_start:
            return False
        if period_end is not None and candidate > period_end:
            return False
        return True

    if ref == "inicial":
        return _in_range(start_date)

    if ref == "final":
        return _in_range(effective_deadline)

    # ref == "ambos"
    if period_start is not None and period_end is not None:
        if start_date is None and effective_deadline is None:
            return False
        if start_date is not None and not _in_range(start_date):
            return False
        if effective_deadline is not None and not _in_range(effective_deadline):
            return False
        return True
    if period_start is not None:
        return start_date is not None and start_date >= period_start
    if effective_deadline is None or effective_deadline > period_end:
        return False
    return start_date is None or start_date <= period_end


def normalize_sort_params(
    sort_by: str | None,
    sort_dir: str | None = None,
) -> tuple[str | None, str]:
    """
    Valida e normaliza parâmetros de ordenação server-side via whitelist estrita:
    - Retorna (campo_canônico | None, 'asc' | 'desc').
    - Para datas e status, o padrão sem sort_dir explícito é 'desc' (mais recente -> mais antigo;
      Concluído -> A Iniciar). Para textos, o padrão é 'asc' (A -> Z).
    """
    if not sort_by or not sort_by.strip():
        return None, "asc"

    cleaned_field = fold_accents(sort_by.strip()).replace("-", "_").replace(" ", "_")
    canonical_field = _SORT_FIELD_ALIASES.get(cleaned_field)
    if canonical_field is None:
        raise ValueError(f"Campo de ordenação inválido: '{sort_by}'.")

    if not sort_dir or not sort_dir.strip():
        default_dir = "desc" if canonical_field in DEFAULT_DESC_SORT_FIELDS else "asc"
        return canonical_field, default_dir

    cleaned_dir = sort_dir.strip().lower()
    if cleaned_dir not in VALID_SORT_DIRECTIONS:
        raise ValueError(
            f"Direção de ordenação inválida: '{sort_dir}'. Use 'asc' ou 'desc'."
        )
    return canonical_field, cleaned_dir


def summarize_activity_kpis(effective_statuses: list[str]) -> dict[str, int]:
    """
    Agrega os 5 contadores reativos da faixa de KPIs sobre um conjunto de status.
    Status customizados entram em 'total' sem inflar 'a_iniciar'.
    """
    summary = {
        "total": len(effective_statuses),
        "concluidas": 0,
        "atrasadas": 0,
        "em_andamento": 0,
        "a_iniciar": 0,
    }
    for current in effective_statuses:
        key = normalize_status_filter_key(current)
        if key == "ok":
            summary["concluidas"] += 1
        elif key == "late":
            summary["atrasadas"] += 1
        elif key == "warn":
            summary["em_andamento"] += 1
        elif key == "pending":
            summary["a_iniciar"] += 1
    return summary
