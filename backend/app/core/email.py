from dataclasses import dataclass
import json
import logging
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from app.config import settings

logger = logging.getLogger("Gestão de Projetos")

BREVO_API_URL = "https://api.brevo.com/v3/smtp/email"
DEFAULT_EMAIL_TIMEOUT_SECONDS = 15


class EmailDeliveryError(RuntimeError):
    """Erro de infraestrutura ao entregar e-mail pelo provedor configurado."""


@dataclass(frozen=True)
class EmailDeliveryResult:
    sent: bool
    provider: str
    to_email: str
    message_id: str | None = None
    error: str | None = None

    def __bool__(self) -> bool:
        return self.sent


def _send_via_brevo(
    to_email: str,
    subject: str,
    html_content: str,
    *,
    api_key: str,
    sender_email: str,
    sender_name: str,
    timeout: int = DEFAULT_EMAIL_TIMEOUT_SECONDS,
) -> EmailDeliveryResult:
    payload = {
        "sender": {"name": sender_name, "email": sender_email},
        "to": [{"email": to_email}],
        "subject": subject,
        "htmlContent": html_content,
    }
    data = json.dumps(payload).encode("utf-8")
    req = Request(
        BREVO_API_URL,
        data=data,
        method="POST",
        headers={
            "accept": "application/json",
            "content-type": "application/json",
            "api-key": api_key.strip(),
        },
    )

    try:
        with urlopen(req, timeout=timeout) as response:
            raw_body = response.read().decode("utf-8", errors="replace")
            parsed = json.loads(raw_body) if raw_body.strip() else {}
            message_id = parsed.get("messageId") if isinstance(parsed, dict) else None
            logger.info(
                "📧 E-mail enviado via Brevo HTTP API para %s (messageId=%s)",
                to_email,
                message_id,
            )
            return EmailDeliveryResult(
                sent=True,
                provider="brevo",
                to_email=to_email,
                message_id=message_id,
            )
    except HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")
        err_msg = f"Brevo HTTP {exc.code}: {err_body or exc.reason}"
        logger.error("❌ Erro ao enviar e-mail via Brevo para %s: %s", to_email, err_msg)
        return EmailDeliveryResult(
            sent=False,
            provider="brevo",
            to_email=to_email,
            error=err_msg,
        )
    except (URLError, TimeoutError, OSError) as exc:
        err_msg = f"Falha de rede na API da Brevo: {exc}"
        logger.error("❌ Erro de rede ao enviar e-mail via Brevo para %s: %s", to_email, err_msg)
        return EmailDeliveryResult(
            sent=False,
            provider="brevo",
            to_email=to_email,
            error=err_msg,
        )


def _send_via_smtp(
    to_email: str,
    subject: str,
    html_content: str,
    *,
    timeout: int = DEFAULT_EMAIL_TIMEOUT_SECONDS,
) -> EmailDeliveryResult:
    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = settings.smtp_from
    msg["To"] = to_email

    part = MIMEText(html_content, "html", "utf-8")
    msg.attach(part)

    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=timeout) as server:
            if settings.smtp_tls:
                server.starttls()
            if settings.smtp_user and settings.smtp_password:
                server.login(settings.smtp_user, settings.smtp_password)
            server.sendmail(settings.smtp_from, to_email, msg.as_string())
        logger.info("📧 E-mail enviado via SMTP (%s) para %s", settings.smtp_host, to_email)
        return EmailDeliveryResult(
            sent=True,
            provider="smtp",
            to_email=to_email,
        )
    except Exception as exc:
        err_msg = str(exc)
        logger.error("❌ Erro ao enviar e-mail via SMTP para %s: %s", to_email, err_msg)
        return EmailDeliveryResult(
            sent=False,
            provider="smtp",
            to_email=to_email,
            error=err_msg,
        )


def send_email(
    to_email: str,
    subject: str,
    html_content: str,
    *,
    raise_on_error: bool = False,
) -> EmailDeliveryResult:
    """
    Envia e-mail HTML com seleção automática de transporte:
    1. Brevo HTTP API (porta 443) quando BREVO_API_KEY estiver configurada (ideal p/ Render Free).
    2. SMTP tradicional (fallback p/ Mailpit local ou servidores com porta 587 liberada).
    """
    brevo_key = (settings.brevo_api_key or "").strip()
    if brevo_key:
        result = _send_via_brevo(
            to_email=to_email,
            subject=subject,
            html_content=html_content,
            api_key=brevo_key,
            sender_email=settings.smtp_from,
            sender_name=settings.email_sender_name,
        )
    elif settings.smtp_host and settings.smtp_user:
        result = _send_via_smtp(
            to_email=to_email,
            subject=subject,
            html_content=html_content,
        )
    else:
        err_msg = (
            "Nenhum provedor de e-mail configurado "
            "(defina BREVO_API_KEY ou SMTP_HOST/SMTP_USER)."
        )
        logger.warning("⚠️ %s Destino=%s Assunto=%s", err_msg, to_email, subject)
        result = EmailDeliveryResult(
            sent=False,
            provider="none",
            to_email=to_email,
            error=err_msg,
        )

    if not result.sent and raise_on_error:
        raise EmailDeliveryError(result.error or "Falha ao enviar e-mail.")

    return result
