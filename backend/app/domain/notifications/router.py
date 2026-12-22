import asyncio
from datetime import datetime
import uuid
from fastapi import APIRouter, HTTPException, status
from app.config import settings
from app.core.email import EmailDeliveryError, send_email
from app.dependencies import AdminUser, CurrentUser, DBSession
from app.domain.notifications.deadline_policy import RECIFE_TZ, build_deadline_email_html
from app.domain.notifications.schemas import (
    DeadlineCheckOut,
    NotificationOut,
    TestEmailIn,
    TestEmailOut,
    UnreadCountOut,
)
from app.domain.notifications import services
from app.scripts.check_deadlines import check_deadlines_job

router = APIRouter(prefix="/notifications", tags=["Notifications"])


@router.get("", response_model=list[NotificationOut])
async def get_notifications(
    db: DBSession,
    current_user: CurrentUser,
    only_unread: bool = False,
):
    return await services.list_notifications(db, current_user.id, only_unread)


@router.get("/unread-count", response_model=UnreadCountOut)
async def get_unread_count(
    db: DBSession,
    current_user: CurrentUser,
):
    count = await services.get_unread_count(db, current_user.id)
    return UnreadCountOut(count=count)


@router.patch("/{notification_id}/read", response_model=NotificationOut)
async def mark_notification_as_read(
    notification_id: uuid.UUID,
    db: DBSession,
    current_user: CurrentUser,
):
    notification = await services.mark_as_read(db, current_user.id, notification_id)
    if not notification:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Notificação não encontrada.",
        )
    return notification


@router.patch("/read-all", status_code=status.HTTP_204_NO_CONTENT)
async def mark_all_notifications_as_read(
    db: DBSession,
    current_user: CurrentUser,
):
    await services.mark_all_as_read(db, current_user.id)


@router.post("/test-email", response_model=TestEmailOut)
async def send_test_email(
    admin_user: AdminUser,
    payload: TestEmailIn | None = None,
):
    """Dispara um e-mail de teste autenticado (restrito a administradores)."""
    target_email = str(payload.to_email) if payload and payload.to_email else admin_user.email
    today_recife = datetime.now(RECIFE_TZ).date()
    html = build_deadline_email_html(
        title="Teste de envio de alertas — CPE/ARPE",
        content=(
            "Este é um e-mail de teste disparado manualmente pelo painel administrativo "
            "para validar o transporte de notificações de prazo."
        ),
        description="Validação de integração de alertas automáticos (90/60/30 dias e atrasos)",
        status="Em andamento",
        target_date=today_recife,
        departments=[admin_user.department] if admin_user.department else ["CPE"],
        recipient_name=admin_user.name,
    )
    try:
        result = await asyncio.to_thread(
            send_email,
            target_email,
            "[CPE - ARPE] Teste de envio de alertas",
            html,
            raise_on_error=True,
        )
    except EmailDeliveryError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Falha ao entregar e-mail de teste: {exc}",
        )

    return TestEmailOut(
        status="sent",
        provider=result.provider,
        to_email=result.to_email,
        message_id=result.message_id,
    )


@router.post("/check-deadlines", response_model=DeadlineCheckOut)
async def trigger_deadline_check(
    db: DBSession,
    _: AdminUser,
):
    """Executa a checagem da régua de prazos sob demanda (restrito a administradores)."""
    if not settings.deadline_alerts_enabled:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Os alertas de prazo (30/60/90 dias) estão temporariamente suspensos.",
        )
    metrics = await check_deadlines_job(db_session=db)
    return DeadlineCheckOut(**metrics)
