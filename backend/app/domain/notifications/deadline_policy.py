from dataclasses import dataclass
from datetime import date, timedelta, timezone, tzinfo
import html
from typing import Iterable
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def get_recife_timezone() -> tzinfo:
    """Retorna America/Recife com fallback seguro para UTC-03:00 sem horário de verão."""
    try:
        return ZoneInfo("America/Recife")
    except ZoneInfoNotFoundError:
        return timezone(timedelta(hours=-3), name="America/Recife")


RECIFE_TZ = get_recife_timezone()


@dataclass(frozen=True)
class DeadlineAlertSpec:
    milestone: str
    title: str
    content: str
    msg_type: str
    days_left: int
    target_date: date


def evaluate_deadline_alert(
    description: str,
    status: str | None,
    effective_deadline: date | None,
    reference_date: date | None = None,
) -> DeadlineAlertSpec | None:
    """
    Regra pura da régua de alertas (90, 60, 30 dias e atrasadas).
    - Ignora atividades concluídas ou sem prazo efetivo.
    - Classifica na faixa mais urgente aplicável até a data de entrega.
    """
    if effective_deadline is None:
        return None

    normalized_status = (status or "").strip().lower()
    if "conclu" in normalized_status:
        return None

    today = reference_date or date.today()
    days_left = (effective_deadline - today).days
    formatted_date = effective_deadline.strftime("%d/%m/%Y")

    if days_left < 0:
        overdue_days = abs(days_left)
        day_label = "1 dia" if overdue_days == 1 else f"{overdue_days} dias"
        return DeadlineAlertSpec(
            milestone="overdue",
            title="ALERTA: Atividade ATRASADA",
            content=(
                f"A atividade '{description}' está atrasada há {day_label} "
                f"(prazo final era {formatted_date})."
            ),
            msg_type="critical",
            days_left=days_left,
            target_date=effective_deadline,
        )

    if days_left <= 30:
        if days_left == 0:
            when_text = "vence hoje"
        elif days_left == 1:
            when_text = "vence em 1 dia"
        else:
            when_text = f"vence em {days_left} dias"
        return DeadlineAlertSpec(
            milestone="30d",
            title="Aviso urgente: prazo em até 30 dias",
            content=f"A atividade '{description}' {when_text} (prazo: {formatted_date}).",
            msg_type="warning",
            days_left=days_left,
            target_date=effective_deadline,
        )

    if days_left <= 60:
        return DeadlineAlertSpec(
            milestone="60d",
            title="Atenção ao prazo: até 60 dias",
            content=(
                f"A atividade '{description}' vence em {days_left} dias "
                f"(prazo: {formatted_date})."
            ),
            msg_type="info",
            days_left=days_left,
            target_date=effective_deadline,
        )

    if days_left <= 90:
        return DeadlineAlertSpec(
            milestone="90d",
            title="Aviso antecipado: até 90 dias",
            content=(
                f"A atividade '{description}' vence em {days_left} dias "
                f"(prazo: {formatted_date})."
            ),
            msg_type="info",
            days_left=days_left,
            target_date=effective_deadline,
        )

    return None


def collect_unique_emails(
    user_emails: Iterable[str | None],
    coordination_emails: Iterable[str | None],
) -> list[str]:
    """Deduplica endereços de e-mail ignorando caixa e espaços extras."""
    seen: set[str] = set()
    unique: list[str] = []
    for raw in (*user_emails, *coordination_emails):
        if not raw:
            continue
        cleaned = raw.strip()
        if not cleaned:
            continue
        key = cleaned.lower()
        if key not in seen:
            seen.add(key)
            unique.append(cleaned)
    return unique


def build_deadline_email_html(
    *,
    title: str,
    content: str,
    description: str,
    status: str | None,
    target_date: date,
    sei_number: str | None = None,
    departments: list[str] | None = None,
    mrae: str | None = None,
    instrument: str | None = None,
    recipient_name: str | None = None,
) -> str:
    """Monta corpo HTML escapado para notificações de prazo da CPE - ARPE."""
    safe_title = html.escape(title)
    safe_content = html.escape(content)
    safe_description = html.escape(description)
    safe_status = html.escape(status or "A Iniciar")
    safe_sei = html.escape(sei_number) if sei_number else "—"
    safe_mrae = html.escape(mrae) if mrae else "—"
    safe_instrument = html.escape(instrument) if instrument else "—"
    safe_depts = html.escape(", ".join(departments)) if departments else "—"
    formatted_date = target_date.strftime("%d/%m/%Y")

    if recipient_name:
        greeting = (
            f"Prezado(a), <strong>{html.escape(recipient_name)}</strong>. "
            "A equipe de Projetos Estratégicos da ARPE informa que:"
        )
    else:
        greeting = "Prezados, a equipe de Projetos Estratégicos da ARPE informa que:"

    return f"""
    <html>
        <body style="font-family: sans-serif; color: #16283C; line-height: 1.5;">
            <h2 style="color: #1B7F79;">{safe_title}</h2>
            <p>{greeting}</p>
            <p>{safe_content}</p>
            <hr style="border: 0; border-top: 1px solid #D5DBE1; margin: 20px 0;"/>
            <p style="font-size: 13px; color: #5C7185;">
                <strong>MRAE:</strong> {safe_mrae}<br/>
                <strong>Instrumento:</strong> {safe_instrument}<br/>
                <strong>Atividade:</strong> {safe_description}<br/>
                <strong>SEI:</strong> {safe_sei}<br/>
                <strong>Status Atual:</strong> {safe_status}<br/>
                <strong>Prazo Final:</strong> {formatted_date}<br/>
                <strong>Setor(es) Executor(es):</strong> {safe_depts}
            </p>
            <p style="font-size: 13px; color: #5C7185; margin-top: 20px;">
                Acesse o sistema para verificar o detalhamento completo.
            </p>
        </body>
    </html>
    """
