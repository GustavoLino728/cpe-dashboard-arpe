import asyncio
import logging
from datetime import date, datetime

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.email import send_email
from app.database.session import async_session_maker
from app.domain.activities.models import Activity
from app.domain.coordenadorias.models import Coordenadoria
from app.domain.notifications.deadline_policy import (
    RECIFE_TZ,
    build_deadline_email_html,
    collect_unique_emails,
    evaluate_deadline_alert,
)
from app.domain.notifications.models import ActivityAlertLog, Notification
from app.domain.projects.activity_filters import clean_executor_label
from app.domain.users.models import User

logger = logging.getLogger("Gestão de Projetos")
_deadline_check_lock = asyncio.Lock()


def _normalize_departments(departments: list[str] | None) -> list[str]:
    if not departments:
        return []
    cleaned: list[str] = []
    seen: set[str] = set()
    for dept in departments:
        label = clean_executor_label(dept)
        if not label or label == "Sem Setor":
            continue
        key = label.lower()
        if key not in seen:
            seen.add(key)
            cleaned.append(label)
    return cleaned


async def _run_deadline_check(
    db: AsyncSession,
    reference_date: date,
) -> dict[str, int]:
    metrics = {
        "checked": 0,
        "alerts_sent": 0,
        "skipped_duplicate": 0,
        "skipped_no_recipients": 0,
        "notifications_created": 0,
        "emails_sent": 0,
        "emails_failed": 0,
    }

    activities_result = await db.execute(
        select(Activity).where(
            or_(Activity.new_date.is_not(None), Activity.deadline.is_not(None))
        )
    )
    activities = list(activities_result.scalars().all())
    if not activities:
        return metrics

    users_result = await db.execute(select(User).where(User.is_active == True))  # noqa: E712
    active_users = list(users_result.scalars().all())
    users_by_dept: dict[str, list[User]] = {}
    for user in active_users:
        dept_key = clean_executor_label(user.department).lower()
        if dept_key:
            users_by_dept.setdefault(dept_key, []).append(user)

    coords_result = await db.execute(select(Coordenadoria))
    coords_by_name: dict[str, list[str]] = {}
    for coord in coords_result.scalars().all():
        coord_key = clean_executor_label(coord.name).lower()
        if coord_key and coord.emails:
            coords_by_name.setdefault(coord_key, []).extend(coord.emails)

    existing_logs_result = await db.execute(
        select(
            ActivityAlertLog.activity_id,
            ActivityAlertLog.milestone,
            ActivityAlertLog.target_date,
        )
    )
    sent_keys = {
        (row[0], row[1], row[2]) for row in existing_logs_result.all()
    }

    for activity in activities:
        metrics["checked"] += 1
        effective_deadline = activity.new_date or activity.deadline
        spec = evaluate_deadline_alert(
            description=activity.description,
            status=activity.status,
            effective_deadline=effective_deadline,
            reference_date=reference_date,
        )
        if spec is None:
            continue

        dedup_key = (activity.id, spec.milestone, spec.target_date)
        if dedup_key in sent_keys:
            metrics["skipped_duplicate"] += 1
            continue

        normalized_depts = _normalize_departments(activity.department)
        if not normalized_depts:
            metrics["skipped_no_recipients"] += 1
            continue

        matched_users: list[User] = []
        seen_user_ids = set()
        coordination_emails: list[str] = []

        for dept in normalized_depts:
            dept_key = dept.lower()
            for user in users_by_dept.get(dept_key, []):
                if user.id not in seen_user_ids:
                    seen_user_ids.add(user.id)
                    matched_users.append(user)
            coordination_emails.extend(coords_by_name.get(dept_key, []))

        unique_emails = collect_unique_emails(
            (u.email for u in matched_users),
            coordination_emails,
        )
        if not matched_users and not unique_emails:
            metrics["skipped_no_recipients"] += 1
            continue

        user_by_email = {
            u.email.strip().lower(): u for u in matched_users if u.email
        }
        subject = f"[CPE - ARPE] {spec.title}"

        async def _dispatch_emails() -> tuple[int, int]:
            sent_count = 0
            failed_count = 0
            for recipient_email in unique_emails:
                matched_user = user_by_email.get(recipient_email.lower())
                email_html = build_deadline_email_html(
                    title=spec.title,
                    content=spec.content,
                    description=activity.description,
                    status=activity.status,
                    target_date=spec.target_date,
                    sei_number=activity.sei_number,
                    departments=normalized_depts,
                    mrae=activity.mrae,
                    instrument=activity.instrument,
                    recipient_name=matched_user.name if matched_user else None,
                )
                delivery = await asyncio.to_thread(
                    send_email, recipient_email, subject, email_html
                )
                if delivery:
                    sent_count += 1
                else:
                    failed_count += 1
            return sent_count, failed_count

        if matched_users:
            alert_log = ActivityAlertLog(
                activity_id=activity.id,
                milestone=spec.milestone,
                target_date=spec.target_date,
            )
            db.add(alert_log)
            for user in matched_users:
                db.add(
                    Notification(
                        user_id=user.id,
                        title=spec.title,
                        content=spec.content,
                        activity_id=activity.id,
                        type=spec.msg_type,
                    )
                )

            try:
                await db.commit()
            except IntegrityError:
                await db.rollback()
                metrics["skipped_duplicate"] += 1
                continue

            sent_keys.add(dedup_key)
            metrics["alerts_sent"] += 1
            metrics["notifications_created"] += len(matched_users)

            sent_count, failed_count = await _dispatch_emails()
            metrics["emails_sent"] += sent_count
            metrics["emails_failed"] += failed_count
        else:
            # Sem usuários no sino (apenas e-mails de coordenadoria):
            # só grava deduplicação se pelo menos 1 e-mail for efetivamente entregue.
            sent_count, failed_count = await _dispatch_emails()
            metrics["emails_sent"] += sent_count
            metrics["emails_failed"] += failed_count
            if sent_count == 0:
                continue

            db.add(
                ActivityAlertLog(
                    activity_id=activity.id,
                    milestone=spec.milestone,
                    target_date=spec.target_date,
                )
            )
            try:
                await db.commit()
            except IntegrityError:
                await db.rollback()
                metrics["skipped_duplicate"] += 1
                continue

            sent_keys.add(dedup_key)
            metrics["alerts_sent"] += 1

    return metrics


async def check_deadlines_job(
    reference_date: date | None = None,
    db_session: AsyncSession | None = None,
) -> dict[str, int]:
    """
    Executa a régua de alertas 90/60/30 dias e atrasadas com deduplicação persistente.
    Protegido por lock assíncrono para evitar execuções concorrentes.
    """
    today_recife = reference_date or datetime.now(RECIFE_TZ).date()

    async with _deadline_check_lock:
        if db_session is not None:
            metrics = await _run_deadline_check(db_session, today_recife)
        else:
            async with async_session_maker() as db:
                metrics = await _run_deadline_check(db, today_recife)

        logger.info(
            "📬 Checagem de prazos concluída (%s): checked=%s alerts_sent=%s "
            "skipped_duplicate=%s skipped_no_recipients=%s notifications=%s "
            "emails_sent=%s emails_failed=%s",
            today_recife.isoformat(),
            metrics["checked"],
            metrics["alerts_sent"],
            metrics["skipped_duplicate"],
            metrics["skipped_no_recipients"],
            metrics["notifications_created"],
            metrics["emails_sent"],
            metrics["emails_failed"],
        )
        return metrics


if __name__ == "__main__":
    print("⏳ Executando checagem de prazos (90/60/30d e atrasadas)...")
    summary = asyncio.run(check_deadlines_job())
    print(f"✅ Checagem concluída: {summary}")
