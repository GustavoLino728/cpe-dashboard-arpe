import hashlib
import re
import unicodedata
from collections import Counter
from datetime import date
from typing import Any

from app.domain.projects.excel_parser import clean_cell, get_cell, parse_date


ACRONYMS = {
    "ANA",
    "ARPE",
    "CCPE",
    "CIA",
    "CJUR",
    "CNR",
    "COMPESA",
    "CPE",
    "CRJ",
    "DAF",
    "DEF",
    "DPRES",
    "DSAN",
    "MRAE",
    "OUV",
    "OUVI",
    "VI",
}

ARPE_MAX_CYCLES = 5

_ARPE_PREFIX_CYCLE_RE = re.compile(r"^([1-5])\s*[-º°ª._]?\s*(.+)$")
_ARPE_SUFFIX_CYCLE_RE = re.compile(r"^(.+?)\s*[-#_º°ª]?\s*([1-5])$")

_ARPE_ENTRY_ALIASES = {
    "data de entrada da arpe",
    "data entrada da arpe",
    "data de entrada arpe",
    "data entrada arpe",
    "data inicial da arpe",
    "data inicial arpe",
    "data de inicio da arpe",
    "data de inicio arpe",
    "data inicio da arpe",
    "data inicio arpe",
    "prazo inicial da arpe",
    "prazo inicial arpe",
    "prazo de entrada da arpe",
    "prazo entrada arpe",
}
_ARPE_FINAL_ALIASES = {
    "data de final da arpe",
    "data final da arpe",
    "data de final arpe",
    "data final arpe",
    "data de fim da arpe",
    "data fim da arpe",
    "data fim arpe",
    "prazo final da arpe",
    "prazo final arpe",
    "prazo de final da arpe",
}
_ARPE_STATUS_ALIASES = {"status", "status arpe", "status da arpe"}
_ARPE_SEI_ALIASES = {"sei", "sei arpe", "numero sei", "processo sei"}
_ARPE_SUMMARY_ALIASES = {"resumo", "resumo arpe"}


def _match_arpe_cycle_header(
    norm: str,
    *,
    has_main_sei: bool,
    has_cycle_1_sei: bool,
) -> tuple[int, str] | None:
    """
    Identifica colunas numeradas dos 5 ciclos de acompanhamento da ARPE (1 a 5),
    aceitando prefixo numérico ('1Data de final da ARPE', '1SEI', '5Resumo')
    ou sufixo numérico ('Data final ARPE 1', 'SEI 3' após a coluna SEI principal).
    """
    prefix_match = _ARPE_PREFIX_CYCLE_RE.match(norm)
    if prefix_match:
        cycle_num = int(prefix_match.group(1))
        rest = prefix_match.group(2).strip()
        if rest in _ARPE_ENTRY_ALIASES:
            return cycle_num, "entry_date"
        if rest in _ARPE_FINAL_ALIASES:
            return cycle_num, "final_date"
        if rest in _ARPE_STATUS_ALIASES:
            return cycle_num, "status"
        if rest in _ARPE_SEI_ALIASES:
            return cycle_num, "sei"
        if rest in _ARPE_SUMMARY_ALIASES:
            return cycle_num, "summary"

    suffix_match = _ARPE_SUFFIX_CYCLE_RE.match(norm)
    if suffix_match:
        base = suffix_match.group(1).strip()
        cycle_num = int(suffix_match.group(2))
        if base in _ARPE_ENTRY_ALIASES:
            return cycle_num, "entry_date"
        if base in _ARPE_FINAL_ALIASES:
            return cycle_num, "final_date"
        if base in {"status arpe", "status da arpe"}:
            return cycle_num, "status"
        if base == "resumo arpe":
            return cycle_num, "summary"
        if base == "sei arpe":
            return cycle_num, "sei"
        if base == "sei" and has_main_sei:
            if cycle_num == 2 and not has_cycle_1_sei:
                return None
            return cycle_num, "sei"

    return None


def normalize_header(text: Any) -> str:
    """Normaliza nome de cabeçalho removendo acentos, espaços extras e caixa."""
    if text is None:
        return ""
    nfkd = unicodedata.normalize("NFKD", str(text))
    without_accents = "".join(c for c in nfkd if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", without_accents).strip().lower()


def normalize_mrae(val: Any) -> str | None:
    """Padroniza identificadores MRAE (ex.: 'MRAE - I ' -> 'MRAE - I')."""
    text = clean_cell(val)
    if not text:
        return None
    collapsed = re.sub(r"\s+", " ", text).strip().upper()
    return re.sub(r"\s*-\s*", " - ", collapsed)


def normalize_concession_status(val: Any) -> str:
    """
    Normaliza o status da ação respeitando qualquer status customizado vindo da planilha.
    Valores vazios convergem para 'A Iniciar'; variações dos 4 status conhecidos são
    padronizadas ('Concluído', 'Em andamento', 'Atrasado', 'A Iniciar') e qualquer
    novo status criado na planilha é preservado integralmente.
    """
    text = clean_cell(val)
    if not text:
        return "A Iniciar"
    cleaned = re.sub(r"\s+", " ", text).strip()
    lower = cleaned.lower()
    if "conclu" in lower:
        return "Concluído"
    if "andamento" in lower or "em_andamento" in lower:
        return "Em andamento"
    if "atrasad" in lower:
        return "Atrasado"
    if "iniciar" in lower or "nao iniciado" in lower or "não iniciado" in lower:
        return "A Iniciar"
    return cleaned


def _smart_title_token(token: str) -> str:
    upper = token.upper()
    if upper in ACRONYMS:
        return upper
    if token.lower() in {"da", "de", "do", "das", "dos", "e", "ou", "a", "o"}:
        return token.lower()
    return token.capitalize()


def normalize_responsible(val: Any) -> str | None:
    """Uniformiza variações de caixa e ponto final no campo Responsável."""
    text = clean_cell(val)
    if not text:
        return None
    cleaned = re.sub(r"\s+", " ", text).strip().rstrip(".")
    lower = cleaned.lower()

    canonical_map = {
        "nao se aplica": "Não se aplica",
        "não se aplica": "Não se aplica",
        "concessionaria": "Concessionária",
        "concessionária": "Concessionária",
        "poder concedente": "Poder Concedente",
        "verificador independente": "Verificador Independente",
        "certificador independente": "Certificador Independente",
        "comite tecnico": "Comitê Técnico",
        "comitê técnico": "Comitê Técnico",
        "partes": "Partes",
    }
    if lower in canonical_map:
        return canonical_map[lower]

    if cleaned.isupper():
        parts = re.split(r"(\s+|/)", cleaned)
        return "".join(
            part if part in {"/", " "} or part.isspace() else _smart_title_token(part)
            for part in parts
        )
    return cleaned


def normalize_nature(val: Any) -> str | None:
    """Padroniza espaços extras em Natureza preservando o texto regulatório original."""
    text = clean_cell(val)
    if not text:
        return None
    return re.sub(r"\s+", " ", text).strip()


def normalize_periodicity(val: Any) -> str | None:
    """Uniformiza variações simples de caixa/gênero em Periodicidade."""
    text = clean_cell(val)
    if not text:
        return None
    cleaned = re.sub(r"\s+", " ", text).strip()
    lower = cleaned.lower()
    canonical = {
        "anual": "Anual",
        "mensal": "Mensal",
        "unica": "Única",
        "única": "Única",
        "unico": "Única",
        "único": "Única",
        "por demanda": "Por demanda",
        "nao se aplica": "Não se aplica",
        "não se aplica": "Não se aplica",
    }
    return canonical.get(lower, cleaned)


def split_executors(val: Any) -> list[str] | None:
    """
    Extrai lista normalizada de áreas executoras da ARPE.
    Divide por '/', ';', ',' ou conjunção ' e ' (palavra inteira).
    """
    text = clean_cell(val)
    if not text:
        return None
    parts = re.split(r"\s*[/;,]\s*|\s+e\s+", text)
    normalized = [re.sub(r"\s+", " ", part).strip() for part in parts if part and part.strip()]
    return normalized or None


def parse_hybrid_date(val: Any) -> tuple[date | None, str | None]:
    """
    Trata colunas híbridas de prazo:
    - Se for data válida -> (date, None)
    - Se for texto regulatório ('Não se aplica', '90 dias', '14/12') -> (None, texto)
    - Se for vazio -> (None, None)
    """
    text = clean_cell(val)
    if not text:
        return None, None
    parsed = parse_date(val)
    if parsed is not None:
        return parsed, None
    return None, text


_MONTH_CANONICAL_PT: dict[str, str] = {
    "janeiro": "Janeiro",
    "fevereiro": "Fevereiro",
    "marco": "Março",
    "abril": "Abril",
    "maio": "Maio",
    "junho": "Junho",
    "julho": "Julho",
    "agosto": "Agosto",
    "setembro": "Setembro",
    "outubro": "Outubro",
    "novembro": "Novembro",
    "dezembro": "Dezembro",
}


def _compose_month_year_fallback(
    month_raw: str | None,
    year_raw: str | None,
) -> str | None:
    """
    Compõe rótulo textual ('Novembro/2026' ou '2026') quando a célula principal
    de Prazo inicial/final Contratual está vazia mas Mês/Ano foram preenchidos na planilha.
    """
    m_clean = clean_cell(month_raw)
    y_clean = clean_cell(year_raw)
    if not m_clean and not y_clean:
        return None

    m_norm = normalize_header(m_clean) if m_clean else ""
    y_norm = normalize_header(y_clean) if y_clean else ""

    if m_norm == "nao se aplica" and (not y_norm or y_norm == "nao se aplica"):
        return "Não se aplica"
    if y_norm == "nao se aplica" and not m_norm:
        return "Não se aplica"

    month_label = _MONTH_CANONICAL_PT.get(m_norm, m_clean) if m_clean and m_norm != "nao se aplica" else None
    year_label = y_clean if y_clean and y_norm != "nao se aplica" else None

    if month_label and year_label:
        return f"{month_label}/{year_label}"
    return year_label or month_label


def build_concession_header_map(headers: list[Any]) -> dict[str, int]:
    """
    Localiza dinamicamente os índices das colunas da aba 'Concessão'.
    Lida com colunas duplicadas na planilha ao vivo (ex.: duas colunas chamadas 'SEI').
    """
    col_map: dict[str, int] = {}

    single_field_aliases = {
        "mrae": "mrae",
        "instrumento": "instrument",
        "clausula": "clause",
        "fase": "phase",
        "grupos tematicos": "thematic_group",
        "acao": "description",
        "natureza": "nature",
        "natureza da acao": "nature",
        "natureza da atividade": "nature",
        "etapa previa": "prior_step",
        "prazo da etapa previa": "prior_step_deadline",
        "responsavel": "primary_responsible",
        "executor (areas da arpe)": "department",
        "prazo contratual da arpe": "contractual_deadline_text",
        "periodicidade": "periodicity",
        "prazo inicial": "start_date",
        "prazo inicial contratual": "start_date",
        "prazo inicial (contratual)": "start_date",
        "data inicial": "start_date",
        "data inicial contratual": "start_date",
        "prazo de inicio": "start_date",
        "prazo de inicio contratual": "start_date",
        "mes inicial": "start_month",
        "ano inicial": "start_year",
        "prazo final": "deadline",
        "prazo final contratual": "deadline",
        "prazo final (contratual)": "deadline",
        "data final": "deadline",
        "data final contratual": "deadline",
        "mes final": "end_month",
        "ano final": "end_year",
        "prazo inicial realizado": "actual_start_date",
        "prazo inicial (realizado)": "actual_start_date",
        "data inicial realizada": "actual_start_date",
        "data inicial realizado": "actual_start_date",
        "inicio realizado": "actual_start_date",
        "prazo final realizado": "actual_end_date",
        "prazo final (realizado)": "actual_end_date",
        "data final realizada": "actual_end_date",
        "data final realizado": "actual_end_date",
        "fim realizado": "actual_end_date",
        "status da acao": "status",
        "observacoes": "observations",
        "resumo do objeto": "object_summary",
        "status": "arpe_status",
        "sei 1": "sei_number",
        "sei1": "sei_number",
        "sei - 1": "sei_number",
        "numero sei": "sei_number",
        "processo sei": "sei_number",
        "sei 2": "sei_2",
        "sei2": "sei_2",
        "sei - 2": "sei_2",
        "resumo": "summary",
    }
    for alias in _ARPE_ENTRY_ALIASES:
        single_field_aliases.setdefault(alias, "arpe_entry_date")
    for alias in _ARPE_FINAL_ALIASES:
        single_field_aliases.setdefault(alias, "arpe_final_date")

    legacy_cycle_1_alias = {
        "entry_date": "arpe_entry_date",
        "final_date": "arpe_final_date",
        "status": "arpe_status",
        "sei": "sei_2",
        "summary": "summary",
    }

    for idx, raw_header in enumerate(headers):
        norm = normalize_header(raw_header)
        if not norm:
            continue
        if norm == "sei":
            if "sei_number" not in col_map:
                col_map["sei_number"] = idx
            elif "sei_2" not in col_map:
                col_map["sei_2"] = idx
                col_map.setdefault("arpe_1_sei", idx)
            continue

        cycle_match = _match_arpe_cycle_header(
            norm,
            has_main_sei="sei_number" in col_map,
            has_cycle_1_sei="arpe_1_sei" in col_map,
        )
        if cycle_match is not None:
            cycle_num, cycle_field = cycle_match
            cycle_key = f"arpe_{cycle_num}_{cycle_field}"
            if cycle_key not in col_map:
                col_map[cycle_key] = idx
            if cycle_num == 1:
                legacy_key = legacy_cycle_1_alias[cycle_field]
                col_map.setdefault(legacy_key, idx)
            continue

        mapped_field = single_field_aliases.get(norm)
        if mapped_field and mapped_field not in col_map:
            col_map[mapped_field] = idx

    missing = [req for req in ("mrae", "description") if req not in col_map]
    if missing:
        raise ValueError(
            "Estrutura da aba 'Concessão' inválida: colunas obrigatórias ausentes "
            f"({', '.join(missing)})."
        )

    return col_map


def _build_source_row_key(
    mrae: str | None,
    instrument: str | None,
    clause: str | None,
    description: str,
    occurrence: int,
) -> str:
    raw = "|".join([mrae or "", instrument or "", clause or "", description, str(occurrence)])
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


def _locate_header_row_index(rows: list[list[Any]], max_scan: int = 10) -> int:
    """
    Localiza o índice da linha de cabeçalho ignorando linhas iniciais vazias
    (ex.: aba 'Água', onde a linha 1 vem em branco e o cabeçalho inicia na linha 2).
    """
    first_non_empty_idx: int | None = None
    limit = min(len(rows), max_scan)
    for idx in range(limit):
        row = rows[idx]
        if all(clean_cell(cell) is None for cell in row):
            continue
        if first_non_empty_idx is None:
            first_non_empty_idx = idx
        normalized_cells = {normalize_header(cell) for cell in row if cell is not None}
        if "mrae" in normalized_cells and "acao" in normalized_cells:
            return idx
    return first_non_empty_idx if first_non_empty_idx is not None else 0


def parse_concession_sheet(rows: list[list[Any]]) -> list[dict[str, Any]]:
    """
    Converte a matriz bruta de uma aba regulatória ('Concessão', 'Água', etc.)
    em registros normalizados para persistência.
    """
    if not rows:
        return []

    header_idx = _locate_header_row_index(rows)
    col_map = build_concession_header_map(rows[header_idx])
    activities: list[dict[str, Any]] = []
    occurrence_counter: Counter[tuple[str, str, str, str]] = Counter()

    def read_field(row: list[Any], field: str) -> str | None:
        idx = col_map.get(field)
        if idx is None:
            return None
        return get_cell(row, idx)

    for row in rows[header_idx + 1 :]:
        if all(clean_cell(cell) is None for cell in row):
            continue

        description = read_field(row, "description")
        if not description:
            continue

        mrae = normalize_mrae(read_field(row, "mrae"))
        instrument = read_field(row, "instrument")
        clause = read_field(row, "clause")
        phase = read_field(row, "phase")
        thematic_group = read_field(row, "thematic_group")
        nature = normalize_nature(read_field(row, "nature"))
        prior_step = read_field(row, "prior_step")
        prior_step_deadline, prior_step_deadline_text = parse_hybrid_date(
            read_field(row, "prior_step_deadline")
        )
        primary_responsible = normalize_responsible(read_field(row, "primary_responsible"))
        department = split_executors(read_field(row, "department"))
        contractual_deadline_text = read_field(row, "contractual_deadline_text")
        periodicity = normalize_periodicity(read_field(row, "periodicity"))
        start_date, initial_deadline_text = parse_hybrid_date(read_field(row, "start_date"))
        if start_date is None and initial_deadline_text is None:
            initial_deadline_text = _compose_month_year_fallback(
                read_field(row, "start_month"),
                read_field(row, "start_year"),
            )

        deadline, final_deadline_text = parse_hybrid_date(read_field(row, "deadline"))
        if deadline is None and final_deadline_text is None:
            final_deadline_text = _compose_month_year_fallback(
                read_field(row, "end_month"),
                read_field(row, "end_year"),
            )

        actual_start_date, _ = parse_hybrid_date(read_field(row, "actual_start_date"))
        actual_end_date, _ = parse_hybrid_date(read_field(row, "actual_end_date"))
        status = normalize_concession_status(read_field(row, "status"))
        observations = read_field(row, "observations")
        sei_number = read_field(row, "sei_number")
        object_summary = read_field(row, "object_summary")

        arpe_entry_date: date | None = None
        arpe_entry_date_text: str | None = None
        arpe_final_date: date | None = None
        arpe_final_date_text: str | None = None
        arpe_status: str | None = None
        sei_2: str | None = None
        summary: str | None = None
        arpe_ciclos: list[dict[str, Any]] = []

        for cycle_num in range(1, ARPE_MAX_CYCLES + 1):
            raw_entry = read_field(row, f"arpe_{cycle_num}_entry_date")
            raw_final = read_field(row, f"arpe_{cycle_num}_final_date")
            cycle_status = read_field(row, f"arpe_{cycle_num}_status")
            cycle_sei = read_field(row, f"arpe_{cycle_num}_sei")
            cycle_summary = read_field(row, f"arpe_{cycle_num}_summary")

            if cycle_num == 1:
                if raw_entry is None:
                    raw_entry = read_field(row, "arpe_entry_date")
                if raw_final is None:
                    raw_final = read_field(row, "arpe_final_date")
                if cycle_status is None:
                    cycle_status = read_field(row, "arpe_status")
                if cycle_sei is None:
                    cycle_sei = read_field(row, "sei_2")
                if cycle_summary is None:
                    cycle_summary = read_field(row, "summary")

            c_entry_date, c_entry_text = parse_hybrid_date(raw_entry)
            c_final_date, c_final_text = parse_hybrid_date(raw_final)

            if cycle_num == 1:
                arpe_entry_date = c_entry_date
                arpe_entry_date_text = c_entry_text
                arpe_final_date = c_final_date
                arpe_final_date_text = c_final_text
                arpe_status = cycle_status
                sei_2 = cycle_sei
                summary = cycle_summary

            if any(
                val is not None
                for val in (
                    c_entry_date,
                    c_entry_text,
                    c_final_date,
                    c_final_text,
                    cycle_status,
                    cycle_sei,
                    cycle_summary,
                )
            ):
                arpe_ciclos.append(
                    {
                        "ciclo": cycle_num,
                        "data_entrada": (
                            c_entry_date.isoformat() if c_entry_date is not None else None
                        ),
                        "data_entrada_texto": c_entry_text,
                        "data_final": (
                            c_final_date.isoformat() if c_final_date is not None else None
                        ),
                        "data_final_texto": c_final_text,
                        "status": cycle_status,
                        "sei": cycle_sei,
                        "resumo": cycle_summary,
                    }
                )

        identity_tuple = (mrae or "", instrument or "", clause or "", description)
        occurrence_counter[identity_tuple] += 1
        source_row_key = _build_source_row_key(
            mrae, instrument, clause, description, occurrence_counter[identity_tuple]
        )

        activities.append(
            {
                "source_row_key": source_row_key,
                "mrae": mrae,
                "instrument": instrument,
                "contract": instrument,
                "clause": clause,
                "phase": phase,
                "thematic_group": thematic_group,
                "group_item": thematic_group,
                "description": description,
                "nature": nature,
                "prior_step": prior_step,
                "prior_step_deadline": prior_step_deadline,
                "prior_step_deadline_text": prior_step_deadline_text,
                "primary_responsible": primary_responsible,
                "department": department,
                "contractual_deadline_text": contractual_deadline_text,
                "periodicity": periodicity,
                "start_date": start_date,
                "initial_deadline_text": initial_deadline_text,
                "deadline": deadline,
                "final_deadline_text": final_deadline_text,
                "new_date": None,
                "actual_start_date": actual_start_date,
                "actual_end_date": actual_end_date,
                "status": status,
                "observations": observations,
                "sei_number": sei_number,
                "object_summary": object_summary,
                "arpe_entry_date": arpe_entry_date,
                "arpe_entry_date_text": arpe_entry_date_text,
                "arpe_final_date": arpe_final_date,
                "arpe_final_date_text": arpe_final_date_text,
                "arpe_status": arpe_status,
                "sei_2": sei_2,
                "summary": summary,
                "arpe_ciclos": arpe_ciclos or None,
            }
        )

    return activities
