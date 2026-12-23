import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi import HTTPException

from app.core.exceptions import TooManyRequestsError
from app.dependencies import get_current_user, require_roles
from app.domain.projects import router as projects_router
from app.domain.projects import services
from app.domain.users.models import User


class TestSyncServiceAndRouter(unittest.IsolatedAsyncioTestCase):
    async def test_manual_sync_blocked_during_one_minute_cooldown(self):
        fake_session = AsyncMock()
        fake_ctx = MagicMock()
        fake_ctx.__aenter__ = AsyncMock(return_value=fake_session)
        fake_ctx.__aexit__ = AsyncMock(return_value=False)

        with (
            patch.object(
                services.settings,
                "google_sheet_url",
                "https://docs.google.com/spreadsheets/d/abc123/edit",
            ),
            patch.object(services, "async_session_maker", return_value=fake_ctx),
            patch.object(
                services,
                "get_manual_sync_status",
                AsyncMock(
                    return_value={
                        "can_sync_now": False,
                        "cooldown_seconds": 60,
                        "retry_after_seconds": 42,
                        "next_allowed_at": datetime.now(timezone.utc) + timedelta(seconds=42),
                        "last_sync_at": datetime.now(timezone.utc) - timedelta(seconds=18),
                        "last_sync_by": "manual",
                        "last_sync_items": 344,
                    }
                ),
            ),
        ):
            with self.assertRaises(TooManyRequestsError) as ctx:
                await services.sync_projects_from_google_sheets(triggered_by="manual")

            self.assertEqual(ctx.exception.code, 429)
            self.assertEqual(ctx.exception.retry_after_seconds, 42)
            self.assertIn("42s", ctx.exception.message)

    def test_fetch_google_sheets_data_raises_when_sheet_returns_empty_activities(self):
        fake_client = MagicMock()
        fake_client.read_sheet_rows.return_value = ("Concessão", [["MRAE", "Ação"]])

        with self.assertRaises(ValueError):
            services.fetch_google_sheets_data("sheet-123", client=fake_client)

    def test_fetch_google_sheets_data_reads_concessao_agua_and_extra_contratuais_by_default(self):
        fake_client = MagicMock()
        fake_client.read_sheet_rows.side_effect = [
            (
                "Concessão",
                [
                    ["MRAE", "Instrumento", "Ação"],
                    ["MRAE - I", "Contrato de Concessão", "Fiscalizar contrato"],
                ],
            ),
            (
                "Água ",
                [
                    [],
                    ["MRAE", "Instrumento", "Ação"],
                    ["MRAE - II", "Contrato de Produção de Água", "Monitorar potabilidade"],
                ],
            ),
            (
                "Extra - contratuais",
                [
                    ["MRAE", "Instrumento", "Ação", "Executor (áreas da ARPE)"],
                    ["MRAE-I", "Resolução ARPE", "Validar contratos de adesão", "DSAN/CRJ"],
                ],
            ),
        ]

        projects = services.fetch_google_sheets_data("sheet-123", client=fake_client)
        self.assertEqual(
            [p["project_name"] for p in projects],
            ["Concessão", "Água", "Extra - contratuais"],
        )
        self.assertEqual(len(projects[0]["activities"]), 1)
        self.assertEqual(len(projects[1]["activities"]), 1)
        self.assertEqual(len(projects[2]["activities"]), 1)
        self.assertEqual(
            projects[1]["activities"][0]["instrument"],
            "Contrato de Produção de Água",
        )
        self.assertEqual(
            projects[2]["activities"][0]["instrument"],
            "Resolução ARPE",
        )
        self.assertEqual(
            projects[2]["activities"][0]["mrae"],
            "MRAE - I",
        )
        self.assertEqual(
            projects[2]["activities"][0]["department"],
            ["DSAN", "CRJ"],
        )

    def test_fetch_google_sheets_data_skips_empty_extra_contratuais_without_breaking_sync(self):
        fake_client = MagicMock()
        fake_client.read_sheet_rows.side_effect = [
            (
                "Concessão",
                [
                    ["MRAE", "Instrumento", "Ação"],
                    ["MRAE - I", "Contrato de Concessão", "Fiscalizar contrato"],
                ],
            ),
            (
                "Água",
                [
                    ["MRAE", "Instrumento", "Ação"],
                    ["MRAE - I", "Contrato de Produção de Água", "Monitorar potabilidade"],
                ],
            ),
            (
                "Extra - contratuais",
                [["MRAE", "Instrumento", "Ação"]],
            ),
        ]

        projects = services.fetch_google_sheets_data("sheet-123", client=fake_client)
        self.assertEqual([p["project_name"] for p in projects], ["Concessão", "Água"])

    async def test_get_current_user_raises_401_without_credentials(self):
        with self.assertRaises(HTTPException) as ctx:
            await get_current_user(db=AsyncMock(), credentials=None)
        self.assertEqual(ctx.exception.status_code, 401)

    async def test_require_roles_rejects_servidor_and_allows_coordenador(self):
        dep = require_roles("admin", "coordenador")
        servidor = User(
            name="Servidor",
            email="servidor@arpe.pe.gov.br",
            password_hash="hash",
            role="servidor",
            is_active=True,
        )
        coordenador = User(
            name="Coordenador",
            email="coord@arpe.pe.gov.br",
            password_hash="hash",
            role="coordenador",
            is_active=True,
        )

        with self.assertRaises(HTTPException) as ctx:
            await dep(current_user=servidor)
        self.assertEqual(ctx.exception.status_code, 403)

        allowed = await dep(current_user=coordenador)
        self.assertEqual(allowed.email, "coord@arpe.pe.gov.br")

    async def test_sync_router_maps_cooldown_to_429_with_retry_after_header(self):
        fake_admin = User(
            name="Admin",
            email="admin@arpe.pe.gov.br",
            password_hash="hash",
            role="admin",
            is_active=True,
        )
        with patch.object(
            projects_router,
            "sync_projects_from_google_sheets",
            AsyncMock(
                side_effect=TooManyRequestsError(
                    message="Sincronização manual realizada recentemente. Aguarde 35s para sincronizar novamente.",
                    retry_after_seconds=35,
                )
            ),
        ):
            with self.assertRaises(HTTPException) as ctx:
                await projects_router.sync_google_sheets(_=fake_admin)

        self.assertEqual(ctx.exception.status_code, 429)
        self.assertEqual(ctx.exception.headers, {"Retry-After": "35"})
        self.assertIn("35s", str(ctx.exception.detail))

    def test_apply_activity_fields_clamps_oversized_varchar_and_resets_new_date(self):
        from datetime import date
        from app.domain.activities.models import Activity

        act = Activity(description="Ação inicial", new_date=date(2026, 12, 31))
        long_nature = (
            "Disponibilizar, para acesso público, os autos dos processos administrativos "
            "cuja decisão tenha se tornado definitiva na esfera administrativa."
        )
        services._apply_activity_fields(
            act,
            {
                "description": "Ação atualizada",
                "nature": long_nature,
                "status": "Concluído",
                "new_date": None,
            },
        )
        self.assertIsNone(act.new_date)
        self.assertIsNotNone(act.nature)
        self.assertLessEqual(len(act.nature), 100)
        self.assertTrue(act.nature.endswith("…"))

    def test_configure_sync_scheduler_runs_hourly_from_07_to_13_recife(self):
        from apscheduler.schedulers.asyncio import AsyncIOScheduler
        from app.main import SCHEDULER_TIMEZONE, configure_sync_scheduler

        scheduler = AsyncIOScheduler(timezone=SCHEDULER_TIMEZONE)
        configure_sync_scheduler(scheduler, services.scheduled_google_sheets_sync_job)

        jobs = {job.id: job for job in scheduler.get_jobs()}
        self.assertEqual(set(jobs.keys()), {"sync_google_sheets_hourly"})
        job = jobs["sync_google_sheets_hourly"]
        self.assertEqual(str(job.trigger.timezone), "America/Recife")
        self.assertIn("hour='7-13'", str(job.trigger))
        self.assertIn("minute='0'", str(job.trigger))
        self.assertEqual(job.max_instances, 1)
        self.assertTrue(job.coalesce)

        # Valida os 7 horários reais de disparo (07:00..13:00) e o salto para 07:00 do dia seguinte
        cursor = datetime(2026, 12, 22, 6, 30, tzinfo=SCHEDULER_TIMEZONE)
        fired_hours = []
        for _ in range(8):
            next_fire = job.trigger.get_next_fire_time(None, cursor)
            self.assertIsNotNone(next_fire)
            fired_hours.append((next_fire.day, next_fire.hour, next_fire.minute))
            cursor = next_fire + timedelta(seconds=1)

        self.assertEqual(
            fired_hours,
            [
                (22, 7, 0),
                (22, 8, 0),
                (22, 9, 0),
                (22, 10, 0),
                (22, 11, 0),
                (22, 12, 0),
                (22, 13, 0),
                (23, 7, 0),
            ],
        )

    async def test_scheduled_google_sheets_sync_job_calls_cron_and_handles_errors(self):
        fake_project = MagicMock()
        fake_project.activities = [MagicMock(), MagicMock(), MagicMock()]

        with (
            patch.object(
                services.settings,
                "google_sheet_url",
                "https://docs.google.com/spreadsheets/d/abc123/edit",
            ),
            patch.object(
                services,
                "sync_projects_from_google_sheets",
                AsyncMock(return_value=[fake_project]),
            ) as mock_sync,
        ):
            total = await services.scheduled_google_sheets_sync_job()

        self.assertEqual(total, 3)
        mock_sync.assert_awaited_once_with(triggered_by="cron")

        # Sem GOOGLE_SHEET_URL configurada -> ignora silenciosamente sem erro
        with (
            patch.object(services.settings, "google_sheet_url", ""),
            patch.object(
                services,
                "sync_projects_from_google_sheets",
                AsyncMock(),
            ) as mock_sync_skipped,
        ):
            total_skipped = await services.scheduled_google_sheets_sync_job()

        self.assertEqual(total_skipped, 0)
        mock_sync_skipped.assert_not_awaited()

        # Exceção durante o sync -> capturada para não quebrar o loop do agendador
        with (
            patch.object(
                services.settings,
                "google_sheet_url",
                "https://docs.google.com/spreadsheets/d/abc123/edit",
            ),
            patch.object(
                services,
                "sync_projects_from_google_sheets",
                AsyncMock(side_effect=RuntimeError("Google Sheets timeout")),
            ),
        ):
            total_failed = await services.scheduled_google_sheets_sync_job()

        self.assertEqual(total_failed, 0)

    def test_access_token_default_expiration_is_one_day_24h(self):
        from app.config import Settings
        from app.core.security import create_access_token, decode_access_token

        self.assertEqual(
            Settings.model_fields["access_token_expire_minutes"].default, 1440
        )
        with patch.object(services.settings, "access_token_expire_minutes", 1440):
            before = datetime.now(timezone.utc)
            token = create_access_token(subject="user-123", role="coordenador")
            decoded = decode_access_token(token)

        self.assertIsNotNone(decoded)
        assert decoded is not None
        exp_dt = datetime.fromtimestamp(decoded["exp"], tz=timezone.utc)
        delta_minutes = (exp_dt - before).total_seconds() / 60
        self.assertGreaterEqual(delta_minutes, 1439)
        self.assertLessEqual(delta_minutes, 1441)

    async def test_rbac_delete_project_is_admin_only_and_rejects_coordenador_and_servidor(self):
        import importlib
        from fastapi.security import HTTPAuthorizationCredentials
        from uuid import uuid4
        from app.core.security import create_access_token
        from app.dependencies import AdminUser, CoordinatorOrAdminUser, require_role

        auth_router = importlib.import_module("app.domain.auth.router")
        coord_router = importlib.import_module("app.domain.coordenadorias.router")

        admin_dep = require_role("admin")
        admin_user = User(
            name="Admin",
            email="admin@arpe.pe.gov.br",
            password_hash="hash",
            role="admin",
            is_active=True,
        )
        coord_user = User(
            name="Coordenador",
            email="coord@arpe.pe.gov.br",
            password_hash="hash",
            role="coordenador",
            is_active=True,
        )
        servidor_user = User(
            name="Servidor",
            email="servidor@arpe.pe.gov.br",
            password_hash="hash",
            role="servidor",
            is_active=True,
        )

        # Admin pode; coordenador e servidor recebem 403
        self.assertEqual((await admin_dep(current_user=admin_user)).role, "admin")
        for blocked_user in (coord_user, servidor_user):
            with self.assertRaises(HTTPException) as ctx:
                await admin_dep(current_user=blocked_user)
            self.assertEqual(ctx.exception.status_code, 403)

        # Verifica anotações reais das rotas críticas (protege contra regressão de RBAC)
        self.assertIs(projects_router.delete_project.__annotations__["_"], AdminUser)
        self.assertIs(projects_router.sync_status.__annotations__["_"], CoordinatorOrAdminUser)
        self.assertIs(projects_router.sync_google_sheets.__annotations__["_"], CoordinatorOrAdminUser)
        self.assertIs(auth_router.register.__annotations__["_"], AdminUser)
        for endpoint in (
            coord_router.list_coords,
            coord_router.create_coord,
            coord_router.update_coord,
            coord_router.delete_coord,
        ):
            self.assertIs(endpoint.__annotations__["current_user"], CoordinatorOrAdminUser)

        # Usuário desativado recebe 401 mesmo com JWT válido
        inactive_id = uuid4()
        inactive_user = User(
            id=inactive_id,
            name="Inativo",
            email="inativo@arpe.pe.gov.br",
            password_hash="hash",
            role="coordenador",
            is_active=False,
        )
        fake_result = MagicMock()
        fake_result.scalar_one_or_none.return_value = inactive_user
        fake_db = AsyncMock()
        fake_db.execute = AsyncMock(return_value=fake_result)

        valid_token = create_access_token(subject=str(inactive_id), role="coordenador")
        creds = HTTPAuthorizationCredentials(scheme="Bearer", credentials=valid_token)
        with self.assertRaises(HTTPException) as inactive_ctx:
            await get_current_user(db=fake_db, credentials=creds)
        self.assertEqual(inactive_ctx.exception.status_code, 401)


if __name__ == "__main__":
    unittest.main()
