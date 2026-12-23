import unittest
from datetime import date
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from app.config import Settings
from app.core.email import EmailDeliveryResult
from app.domain.activities.models import Activity
from app.domain.coordenadorias.models import Coordenadoria
from app.domain.notifications import router as notifications_router
from app.domain.projects.services import scheduled_google_sheets_sync_job
from app.domain.users.models import User
from app.main import (
    SCHEDULER_TIMEZONE,
    configure_application_schedulers,
    configure_deadline_scheduler,
)
from app.scripts import check_deadlines


class _FakeScalarResult:
    def __init__(self, items):
        self._items = items

    def scalars(self):
        return self

    def all(self):
        return self._items


class _FakeRowsResult:
    def __init__(self, rows):
        self._rows = rows

    def all(self):
        return self._rows


class TestCheckDeadlinesAndScheduler(unittest.IsolatedAsyncioTestCase):
    async def test_sends_90_60_30_overdue_once_and_deduplicates_second_run(self):
        ref = date(2026, 11, 30)
        proj_id = uuid4()
        activities = [
            Activity(
                id=uuid4(),
                project_id=proj_id,
                description="Ação 89d",
                status="A Iniciar",
                department=["DSAN"],
                deadline=date(2027, 2, 27),
            ),
            Activity(
                id=uuid4(),
                project_id=proj_id,
                description="Ação 59d",
                status="Em andamento",
                department=["ARPE (DSAN)"],
                deadline=date(2027, 1, 28),
            ),
            Activity(
                id=uuid4(),
                project_id=proj_id,
                description="Ação 29d pelo prazo final contratual (ignora new_date)",
                status="A Iniciar",
                department=["DSAN"],
                deadline=date(2026, 12, 29),
                new_date=date(2027, 6, 1),
            ),
            Activity(
                id=uuid4(),
                project_id=proj_id,
                description="Ação vencida",
                status="A Iniciar",
                department=["DSAN"],
                deadline=date(2026, 11, 29),
            ),
            Activity(
                id=uuid4(),
                project_id=proj_id,
                description="Ação sem setor (não faz broadcast)",
                status="A Iniciar",
                department=None,
                deadline=date(2026, 12, 10),
            ),
        ]

        user_dsan = User(
            id=uuid4(),
            name="Analista DSAN",
            email="analista@arpe.pe.gov.br",
            password_hash="hash",
            role="coordenador",
            department="DSAN",
            is_active=True,
        )
        coord_dsan = Coordenadoria(
            id=uuid4(),
            name="DSAN",
            emails=["analista@arpe.pe.gov.br", "dsan@arpe.pe.gov.br"],
        )

        # 1ª rodada: nenhum log prévio
        db_first = AsyncMock()
        db_first.add = MagicMock()
        db_first.commit = AsyncMock()
        db_first.rollback = AsyncMock()
        db_first.execute = AsyncMock(
            side_effect=[
                _FakeScalarResult(activities),
                _FakeScalarResult([user_dsan]),
                _FakeScalarResult([coord_dsan]),
                _FakeRowsResult([]),
            ]
        )

        with patch.object(check_deadlines, "send_email") as mock_send_email:
            first_summary = await check_deadlines.check_deadlines_job(
                reference_date=ref, db_session=db_first
            )

        self.assertEqual(first_summary["alerts_sent"], 4)
        self.assertEqual(first_summary["skipped_duplicate"], 0)
        self.assertEqual(first_summary["skipped_no_recipients"], 1)
        self.assertEqual(first_summary["notifications_created"], 4)
        # 2 e-mails únicos por atividade (analista + dsan, sem duplicar analista) * 4 atividades = 8
        self.assertEqual(first_summary["emails_sent"], 8)
        self.assertEqual(mock_send_email.call_count, 8)

        # 2ª rodada (ex.: 11:30 no mesmo dia): logs já gravados -> 0 duplicatas
        existing_log_rows = [
            (activities[0].id, "90d", date(2027, 2, 27)),
            (activities[1].id, "60d", date(2027, 1, 28)),
            (activities[2].id, "30d", date(2026, 12, 29)),
            (activities[3].id, "overdue", date(2026, 11, 29)),
        ]
        db_second = AsyncMock()
        db_second.add = MagicMock()
        db_second.commit = AsyncMock()
        db_second.rollback = AsyncMock()
        db_second.execute = AsyncMock(
            side_effect=[
                _FakeScalarResult(activities),
                _FakeScalarResult([user_dsan]),
                _FakeScalarResult([coord_dsan]),
                _FakeRowsResult(existing_log_rows),
            ]
        )

        with patch.object(check_deadlines, "send_email") as mock_send_email_2:
            second_summary = await check_deadlines.check_deadlines_job(
                reference_date=ref, db_session=db_second
            )

        self.assertEqual(second_summary["alerts_sent"], 0)
        self.assertEqual(second_summary["skipped_duplicate"], 4)
        self.assertEqual(second_summary["emails_sent"], 0)
        self.assertEqual(mock_send_email_2.call_count, 0)

    async def test_coordination_only_failure_does_not_burn_dedup_log(self):
        ref = date(2026, 12, 7)
        activity = Activity(
            id=uuid4(),
            project_id=uuid4(),
            description="Pagamento DAF atrasado",
            status="A Iniciar",
            department=["DAF"],
            deadline=date(2026, 11, 22),
        )
        coord_daf = Coordenadoria(
            id=uuid4(),
            name="DAF",
            emails=["luiz@example.com"],
        )

        db = AsyncMock()
        db.add = MagicMock()
        db.commit = AsyncMock()
        db.rollback = AsyncMock()
        db.execute = AsyncMock(
            side_effect=[
                _FakeScalarResult([activity]),
                _FakeScalarResult([]),
                _FakeScalarResult([coord_daf]),
                _FakeRowsResult([]),
            ]
        )

        failed = EmailDeliveryResult(
            sent=False,
            provider="smtp",
            to_email="luiz@example.com",
            error="Connection timed out",
        )
        with patch.object(check_deadlines, "send_email", return_value=failed):
            summary = await check_deadlines.check_deadlines_job(
                reference_date=ref, db_session=db
            )

        self.assertEqual(summary["alerts_sent"], 0)
        self.assertEqual(summary["emails_sent"], 0)
        self.assertEqual(summary["emails_failed"], 1)
        db.commit.assert_not_awaited()

    def test_configure_deadline_scheduler_uses_recife_0600_and_1130_without_auto_sync(self):
        scheduler = AsyncIOScheduler(timezone=SCHEDULER_TIMEZONE)
        configure_deadline_scheduler(scheduler, check_deadlines.check_deadlines_job)

        jobs = {job.id: job for job in scheduler.get_jobs()}
        self.assertEqual(set(jobs.keys()), {"check_deadlines_0600", "check_deadlines_1130"})
        self.assertEqual(str(jobs["check_deadlines_0600"].trigger.timezone), "America/Recife")
        self.assertEqual(str(jobs["check_deadlines_1130"].trigger.timezone), "America/Recife")
        self.assertIn("hour='6'", str(jobs["check_deadlines_0600"].trigger))
        self.assertIn("minute='0'", str(jobs["check_deadlines_0600"].trigger))
        self.assertIn("hour='11'", str(jobs["check_deadlines_1130"].trigger))
        self.assertIn("minute='30'", str(jobs["check_deadlines_1130"].trigger))

    async def test_deadline_alerts_suspended_by_default_keeping_hourly_sync_active(self):
        from fastapi import HTTPException

        self.assertFalse(Settings.model_fields["deadline_alerts_enabled"].default)

        # Quando suspenso (padrão): agenda APENAS a sincronização horária (07h–13h)
        scheduler_off = AsyncIOScheduler(timezone=SCHEDULER_TIMEZONE)
        configure_application_schedulers(
            scheduler_off,
            deadline_job_func=check_deadlines.check_deadlines_job,
            sync_job_func=scheduled_google_sheets_sync_job,
            enable_deadline_alerts=False,
        )
        self.assertEqual(
            {job.id for job in scheduler_off.get_jobs()},
            {"sync_google_sheets_hourly"},
        )

        # Quando reativado: agenda sincronização horária + alertas 06:00 e 11:30
        scheduler_on = AsyncIOScheduler(timezone=SCHEDULER_TIMEZONE)
        configure_application_schedulers(
            scheduler_on,
            deadline_job_func=check_deadlines.check_deadlines_job,
            sync_job_func=scheduled_google_sheets_sync_job,
            enable_deadline_alerts=True,
        )
        self.assertEqual(
            {job.id for job in scheduler_on.get_jobs()},
            {"check_deadlines_0600", "check_deadlines_1130", "sync_google_sheets_hourly"},
        )

        # Disparo manual via rota admin também fica bloqueado com 503 enquanto suspenso
        fake_admin = User(
            id=uuid4(),
            name="Admin",
            email="admin@arpe.pe.gov.br",
            password_hash="hash",
            role="admin",
            is_active=True,
        )
        with (
            patch.object(notifications_router.settings, "deadline_alerts_enabled", False),
            patch.object(notifications_router, "check_deadlines_job", AsyncMock()) as mock_job,
            self.assertRaises(HTTPException) as ctx,
        ):
            await notifications_router.trigger_deadline_check(db=AsyncMock(), _=fake_admin)

        self.assertEqual(ctx.exception.status_code, 503)
        mock_job.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
