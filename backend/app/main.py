import logging
from contextlib import asynccontextmanager

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.config import settings
from app.core.exceptions import AppException
from app.core.middleware import logging_middleware, register_middlewares
from app.domain.auth.router import router as auth_router
from app.domain.contract_links.router import router as contract_links_router
from app.domain.coordenadorias.router import router as coordenadorias_router
from app.domain.dashboard.router import router as dashboard_router
from app.domain.notifications.deadline_policy import RECIFE_TZ
from app.domain.notifications.router import router as notifications_router
from app.domain.projects.router import router as projects_router
from app.domain.users.router import router as users_router

SCHEDULER_TIMEZONE = RECIFE_TZ


def configure_deadline_scheduler(
    scheduler: AsyncIOScheduler,
    job_func,
) -> AsyncIOScheduler:
    """
    Configura disparos de alertas de prazo (sino + e-mail) às 06:00 e 11:30 no fuso de Recife.
    """
    scheduler.add_job(
        job_func,
        "cron",
        hour=6,
        minute=0,
        timezone=SCHEDULER_TIMEZONE,
        id="check_deadlines_0600",
        replace_existing=True,
        misfire_grace_time=300,
    )
    scheduler.add_job(
        job_func,
        "cron",
        hour=11,
        minute=30,
        timezone=SCHEDULER_TIMEZONE,
        id="check_deadlines_1130",
        replace_existing=True,
        misfire_grace_time=300,
    )
    return scheduler


def configure_sync_scheduler(
    scheduler: AsyncIOScheduler,
    job_func,
) -> AsyncIOScheduler:
    """
    Configura sincronização automática com o Google Sheets de hora em hora,
    das 07:00 às 13:00 (07:00, 08:00, 09:00, 10:00, 11:00, 12:00 e 13:00),
    no fuso de Recife (America/Recife).
    """
    scheduler.add_job(
        job_func,
        "cron",
        hour="7-13",
        minute=0,
        timezone=SCHEDULER_TIMEZONE,
        id="sync_google_sheets_hourly",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
        misfire_grace_time=300,
    )
    return scheduler


def configure_application_schedulers(
    scheduler: AsyncIOScheduler,
    *,
    deadline_job_func,
    sync_job_func,
    enable_deadline_alerts: bool,
) -> AsyncIOScheduler:
    """
    Registra os jobs agendados da aplicação.
    - Sincronização horária (07:00–13:00 Recife): sempre ativa.
    - Alertas de prazo (30/60/90 dias e atrasadas): ativos apenas quando enable_deadline_alerts=True.
    """
    if enable_deadline_alerts:
        configure_deadline_scheduler(scheduler, deadline_job_func)
    configure_sync_scheduler(scheduler, sync_job_func)
    return scheduler

logging.basicConfig(
    level=logging.DEBUG if settings.app_debug else logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)

TAGS_METADATA = [
    {"name": "Projects", "description": "Gestão de Projetos e Carga de Atividades"},
    {"name": "Auth", "description": "Autenticação e sessão"},
    {"name": "Users", "description": "Gestão de usuários"},
]


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger = logging.getLogger("Gestão de Projetos")
    logger.info("🚀 Gestão de Projetos - API iniciado")

    # --- Imports tardios (evita import circular / dependência de env no topo) ---
    from app.database.base import Base
    from app.database.session import engine
    from app.domain.activities.models import Activity
    from app.domain.projects.models import Project, SyncLog  # noqa: F401
    from app.domain.users.models import User
    from app.domain.notifications.models import Notification, ActivityAlertLog  # noqa: F401
    from app.domain.coordenadorias.models import Coordenadoria
    from app.domain.contract_links.models import ContractLink  # noqa: F401

    from app.scripts.seed_admin import seed_admin
    from app.scripts.check_deadlines import check_deadlines_job
    from app.domain.projects.services import scheduled_google_sheets_sync_job

    if not settings.is_production:
        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            logger.info("✅ [dev] Tabelas verificadas/criadas via create_all.")
        except Exception as e:
            logger.error(f"❌ Erro no create_all: {str(e)}")
    else:
        logger.info(
            "ℹ️  create_all desabilitado em produção. "
            "Schema gerenciado por Alembic (rode `alembic upgrade head` no deploy)."
        )

    try:
        await seed_admin()
    except Exception as e:
        logger.error(f"❌ Erro ao executar seed do admin: {str(e)}")

    scheduler = AsyncIOScheduler(timezone=SCHEDULER_TIMEZONE)
    configure_application_schedulers(
        scheduler,
        deadline_job_func=check_deadlines_job,
        sync_job_func=scheduled_google_sheets_sync_job,
        enable_deadline_alerts=settings.deadline_alerts_enabled,
    )
    if not settings.deadline_alerts_enabled:
        logger.info(
            "⏸️  Alertas automáticos de prazo (30/60/90 dias) suspensos temporariamente "
            "(DEADLINE_ALERTS_ENABLED=false)."
        )
    scheduler.start()

    for job in scheduler.get_jobs():
        logger.info(
            "⏰ Job agendado: id=%s next_run_time=%s",
            job.id,
            job.next_run_time.isoformat() if job.next_run_time else "N/A",
        )

    yield

    scheduler.shutdown()
    logger.info("⏰ Agendador de jobs (alertas e sincronização) encerrado")
    logger.info("🛑 Gestão de Projetos - API encerrado")


def create_app() -> FastAPI:
    app = FastAPI(
        title="Gestão de Projetos - API",
        version="1.0.0",
        debug=settings.app_debug,
        lifespan=lifespan,
        openapi_tags=TAGS_METADATA,
        docs_url="/docs" if not settings.is_production else None,
        redoc_url="/redoc" if not settings.is_production else None,
        openapi_url="/openapi.json" if not settings.is_production else None,
    )

    register_middlewares(app)
    app.middleware("http")(logging_middleware)

    app.include_router(projects_router, prefix="/api/v1")
    app.include_router(dashboard_router)
    app.include_router(auth_router, prefix="/api/v1")
    app.include_router(users_router, prefix="/api/v1")
    app.include_router(notifications_router, prefix="/api/v1")
    app.include_router(coordenadorias_router, prefix="/api/v1")
    app.include_router(contract_links_router, prefix="/api/v1")

    @app.exception_handler(AppException)
    async def app_exception_handler(request: Request, exc: AppException):
        return JSONResponse(
            status_code=exc.code,
            content={"detail": exc.message},
        )

    @app.get("/health", tags=["Health"])
    async def health_check():
        return {"status": "ok", "env": settings.app_env}

    return app


app = create_app()