import unittest
from datetime import date, datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy.dialects import postgresql

from app.dependencies import require_roles
from app.domain.activities.models import Activity
from app.domain.projects import router as projects_router
from app.domain.projects.activity_query import (
    ActivityQueryParams,
    build_activities_export_query,
    build_activities_select_and_kpis_queries,
    build_full_row_search_clause,
)
from app.domain.projects.excel_exporter import EXCEL_MEDIA_TYPE
from app.domain.users.models import User


class _FakeScalarResult:
    def __init__(self, values):
        self._values = values

    def scalars(self):
        return self

    def all(self):
        return self._values


class _FakeKpiResult:
    def __init__(self, row):
        self._row = row

    def one(self):
        return self._row


class _FakeRowsResult:
    def __init__(self, rows):
        self._rows = rows

    def all(self):
        return self._rows


class TestActivityQueryAndRouter(unittest.IsolatedAsyncioTestCase):
    def test_full_row_search_compiles_secondary_columns_and_escapes_wildcards(self):
        clause = build_full_row_search_clause("50%_água recebida")
        compiled = clause.compile(dialect=postgresql.dialect())
        sql_text = str(compiled)

        for column_name in (
            "activities.observations",
            "activities.sei_number",
            "activities.sei_2",
            "activities.arpe_entry_date_text",
            "activities.arpe_final_date_text",
            "jsonb_path_query_array",
            "activities.arpe_ciclos",
            "activities.clause",
            "activities.prior_step",
            "activities.final_deadline_text",
            "activities.object_summary",
            "activities.description",
        ):
            self.assertIn(column_name, sql_text)

        self.assertIn("ESCAPE '\\'", sql_text)
        self.assertTrue(
            any(
                val == "%50\\%\\_agua recebida%"
                for val in compiled.params.values()
            )
        )

    def test_combined_filters_and_period_compile_with_kpis_and_open_end_rule(self):
        params = ActivityQueryParams(
            page=2,
            limit=15,
            mrae="MRAE - I",
            instrumento="Contrato de Concessão",
            mes_inicial="4",
            ano_inicial=2026,
            mes_final="11",
            ano_final=2026,
            executor="DSAN",
            status_filter="pending",
            search="filtros de agua",
            reference_date=date(2026, 11, 26),
        )
        items_stmt, kpis_stmt = build_activities_select_and_kpis_queries(params)

        items_compiled = items_stmt.compile(dialect=postgresql.dialect())
        kpis_compiled = kpis_stmt.compile(dialect=postgresql.dialect())
        items_sql = str(items_compiled)
        kpis_sql = str(kpis_compiled)

        self.assertIn("translate(lower(coalesce(CAST(activities.mrae", items_sql)
        self.assertIn("translate(lower(coalesce(CAST(activities.instrument", items_sql)
        self.assertIn("unnest(activities.department)", items_sql)
        self.assertIn("mrae - i", items_compiled.params.values())
        self.assertIn("contrato de concessao", items_compiled.params.values())
        self.assertIn("dsan", items_compiled.params.values())
        self.assertIn("activities.start_date IS NOT NULL", items_sql)
        self.assertIn("activities.deadline IS NOT NULL", items_sql)
        self.assertNotIn("coalesce(activities.new_date, activities.deadline)", items_sql)
        self.assertRegex(items_sql, r"activities\.start_date IS NULL OR \(?activities\.start_date >=")
        self.assertRegex(items_sql, r"activities\.deadline IS NULL OR \(?activities\.deadline >=")
        self.assertIn(" OR ", items_sql)
        self.assertIn("ORDER BY activities.start_date ASC NULLS LAST", items_sql)
        self.assertIn("activities.id ASC", items_sql)
        self.assertIn(date(2026, 4, 1), items_compiled.params.values())
        self.assertIn(date(2026, 11, 30), items_compiled.params.values())

        for alias in ("total", "concluidas", "atrasadas", "em_andamento", "a_iniciar"):
            self.assertIn(f"AS {alias}", kpis_sql)

    def test_period_filter_default_enforces_both_bounds_strictly(self):
        stmt, _ = build_activities_select_and_kpis_queries(
            ActivityQueryParams(
                mes_inicial="2",
                ano_inicial=2027,
                mes_final="3",
                ano_final=2027,
            )
        )
        compiled = stmt.compile(dialect=postgresql.dialect())
        sql_text = str(compiled)

        self.assertIn(date(2027, 2, 1), compiled.params.values())
        self.assertIn(date(2027, 3, 31), compiled.params.values())
        where_and_order_sql = sql_text.split("WHERE", 1)[1]
        self.assertNotIn("activities.new_date", where_and_order_sql)
        # Exige ao menos uma data contratual preenchida
        self.assertIn(
            "activities.start_date IS NOT NULL OR activities.deadline IS NOT NULL",
            sql_text,
        )
        # Toda data contratual existente deve respeitar [Início..Fim] nas duas pontas
        self.assertRegex(sql_text, r"activities\.start_date IS NULL OR \(?activities\.start_date >=")
        self.assertIn("activities.start_date <=", sql_text)
        self.assertRegex(sql_text, r"activities\.deadline IS NULL OR \(?activities\.deadline >=")
        self.assertIn("activities.deadline <=", sql_text)

    def test_period_ref_modes_compile_distinct_sql_predicates(self):
        final_stmt, _ = build_activities_select_and_kpis_queries(
            ActivityQueryParams(
                mes_inicial="12",
                ano_inicial=2026,
                mes_final="12",
                ano_final=2027,
                periodo_ref="final",
            )
        )
        final_sql = str(final_stmt.compile(dialect=postgresql.dialect()))
        self.assertNotIn("activities.start_date >=", final_sql)
        self.assertIn("activities.deadline >=", final_sql)
        self.assertIn("activities.deadline <=", final_sql)

        inicial_stmt, _ = build_activities_select_and_kpis_queries(
            ActivityQueryParams(
                mes_inicial="12",
                ano_inicial=2026,
                mes_final="12",
                ano_final=2027,
                periodo_ref="inicial",
            )
        )
        inicial_sql = str(inicial_stmt.compile(dialect=postgresql.dialect()))
        self.assertIn("activities.start_date >=", inicial_sql)
        self.assertIn("activities.start_date <=", inicial_sql)

    async def test_list_paginated_activities_returns_kpis_and_dynamic_options(self):
        now = datetime.now(timezone.utc)
        proj_id = uuid4()
        act_id = uuid4()
        activity = Activity(
            id=act_id,
            project_id=proj_id,
            source_row_key="row-key-1",
            mrae="MRAE - I",
            instrument="Contrato de Concessão",
            clause="Cláusula 8.5.6",
            phase="Transição",
            thematic_group="Qualidade da Água",
            description="Monitorar recebimento",
            department=["DSAN"],
            start_date=date(2026, 2, 1),
            deadline=None,
            final_deadline_text="Não se aplica",
            status="A Iniciar",
            observations="Filtros de água recebidos",
            created_at=now,
            updated_at=now,
        )

        db = AsyncMock()
        db.execute = AsyncMock(
            side_effect=[
                _FakeScalarResult(["Concessão"]),
                _FakeScalarResult(["MRAE - I", "MRAE - II"]),
                _FakeScalarResult(["Contrato de Concessão", "Contrato de Interdependência"]),
                _FakeScalarResult([["ARPE (DSAN)"], ["CCPE", "DEF"], ["Sem Setor"]]),
                _FakeScalarResult(["A Iniciar", "Em andamento", "Suspenso"]),
                _FakeScalarResult(["Por demanda", "Vigência do contrato"]),
                _FakeKpiResult(
                    SimpleNamespace(
                        total=12,
                        concluidas=2,
                        atrasadas=1,
                        em_andamento=3,
                        a_iniciar=5,
                    )
                ),
                _FakeRowsResult([("Suspenso", 1)]),
                _FakeRowsResult([(activity, "Concessão")]),
            ]
        )

        response = await projects_router.list_paginated_activities(
            db=db,
            page=1,
            limit=15,
            mrae="MRAE - I",
            instrumento="Contrato de Concessão",
            mes_inicial="2026-04",
            mes_final="2026-11",
            executor="DSAN",
            status_filter="pending",
            natureza="Por demanda",
            search="filtros de agua recebidos",
        )

        self.assertEqual(response.total, 12)
        self.assertEqual(response.kpis.total, 12)
        self.assertEqual(response.kpis.concluidas, 2)
        self.assertEqual(response.kpis.atrasadas, 1)
        self.assertEqual(response.kpis.em_andamento, 3)
        self.assertEqual(response.kpis.a_iniciar, 5)
        self.assertEqual(response.kpis.outros_status, {"Suspenso": 1})
        self.assertEqual(
            response.statuses,
            ["A Iniciar", "Em andamento", "Concluído", "Atrasado", "Suspenso"],
        )
        self.assertEqual(
            response.naturezas,
            ["Por demanda", "Vigência do contrato"],
        )
        self.assertEqual(response.mraes, ["MRAE - I", "MRAE - II"])
        self.assertEqual(
            response.instrumentos,
            ["Contrato de Concessão", "Contrato de Interdependência"],
        )
        self.assertEqual(response.executores, ["CCPE", "DEF", "DSAN"])
        self.assertEqual(response.coordenadorias, ["CCPE", "DEF", "DSAN"])
        self.assertEqual(len(response.activities), 1)
        self.assertEqual(response.activities[0].observations, "Filtros de água recebidos")

    async def test_list_paginated_activities_rejects_invalid_period_with_400(self):
        db = AsyncMock()

        with self.assertRaises(HTTPException) as inverted_ctx:
            await projects_router.list_paginated_activities(
                db=db,
                mes_inicial="2026-11",
                mes_final="2026-04",
            )
        self.assertEqual(inverted_ctx.exception.status_code, 400)

        with self.assertRaises(HTTPException) as bad_fmt_ctx:
            await projects_router.list_paginated_activities(
                db=db,
                mes_inicial="13/2026",
            )
        self.assertEqual(bad_fmt_ctx.exception.status_code, 400)

        with self.assertRaises(HTTPException) as month_without_year_ctx:
            await projects_router.list_paginated_activities(
                db=db,
                mes_inicial="12",
            )
        self.assertEqual(month_without_year_ctx.exception.status_code, 400)

        with self.assertRaises(HTTPException) as year_out_of_range_ctx:
            await projects_router.list_paginated_activities(
                db=db,
                ano_inicial=2023,
            )
        self.assertEqual(year_out_of_range_ctx.exception.status_code, 400)

    async def test_protected_routes_keep_rbac_403_for_servidor(self):
        dep = require_roles("admin", "coordenador")
        servidor = User(
            name="Servidor",
            email="servidor@arpe.pe.gov.br",
            password_hash="hash",
            role="servidor",
            is_active=True,
        )
        with self.assertRaises(HTTPException) as ctx:
            await dep(current_user=servidor)
        self.assertEqual(ctx.exception.status_code, 403)

    def test_export_query_omits_pagination_limit_and_keeps_filters_and_ordering(self):
        params = ActivityQueryParams(
            page=3,
            limit=15,
            mrae="MRAE - I",
            project="Água",
            status_filter="pending",
            reference_date=date(2026, 12, 18),
        )
        export_stmt = build_activities_export_query(params)
        compiled = export_stmt.compile(dialect=postgresql.dialect())
        sql_text = str(compiled)

        self.assertNotIn("LIMIT", sql_text)
        self.assertNotIn("OFFSET", sql_text)
        self.assertIn("ORDER BY activities.start_date ASC NULLS LAST", sql_text)
        self.assertIn("mrae - i", compiled.params.values())
        self.assertIn("agua", compiled.params.values())

    async def test_export_filtered_activities_excel_returns_xlsx_attachment(self):
        now = datetime.now(timezone.utc)
        proj_id = uuid4()
        activity = Activity(
            id=uuid4(),
            project_id=proj_id,
            source_row_key="row-exp-1",
            mrae="MRAE - I",
            instrument="Contrato de Produção de Água",
            clause="3.2",
            description="Dirimir dúvidas do contrato",
            department=["DSAN"],
            start_date=date(2026, 4, 2),
            status="A Iniciar",
            created_at=now,
            updated_at=now,
        )
        fake_user = User(
            name="Servidor",
            email="servidor@arpe.pe.gov.br",
            password_hash="hash",
            role="servidor",
            is_active=True,
        )
        db = AsyncMock()
        db.execute = AsyncMock(return_value=_FakeRowsResult([(activity, "Água")]))

        response = await projects_router.export_filtered_activities_excel(
            _=fake_user,
            db=db,
            project="Água",
            mrae="MRAE - I",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.media_type, EXCEL_MEDIA_TYPE)
        self.assertIn(
            'attachment; filename="atividades_arpe_agua_',
            response.headers.get("content-disposition", ""),
        )
        self.assertTrue(response.body.startswith(b"PK"))

    def test_multi_select_filters_compile_in_and_or_clauses_keeping_mrae_single(self):
        params = ActivityQueryParams(
            mrae="MRAE - I",
            project=["Concessão", "Água"],
            instrumento=["Contrato de Concessão", "Contrato de Produção de Água"],
            executor=["DSAN", "DEF", "ARPE (DSAN)"],
            status_filter=["warn", "late", "Suspenso"],
            natureza=["Por demanda", "Vigência do contrato"],
            reference_date=date(2026, 12, 22),
        )
        items_stmt, kpis_stmt = build_activities_select_and_kpis_queries(params)
        compiled = items_stmt.compile(dialect=postgresql.dialect())
        sql_text = str(compiled)

        # MRAE permanece comparação única (=)
        self.assertIn("mrae - i", compiled.params.values())
        # Projeto, Instrumento e Executor usam IN (...) com valores normalizados
        self.assertIn(" IN (", sql_text)
        flat_params = []
        for val in compiled.params.values():
            if isinstance(val, (list, tuple)):
                flat_params.extend(val)
            else:
                flat_params.append(val)
        self.assertIn("concessao", flat_params)
        self.assertIn("agua", flat_params)
        self.assertIn("contrato de concessao", flat_params)
        self.assertIn("contrato de producao de agua", flat_params)
        self.assertIn("dsan", flat_params)
        self.assertIn("arpe (dsan)", flat_params)
        self.assertIn("def", flat_params)
        self.assertIn("arpe (def)", flat_params)
        # Status customizado ('Suspenso') + status manual 'Atrasado' (sem prazo < hoje)
        self.assertIn("suspenso", flat_params)
        self.assertIn("%atrasad%", flat_params)
        self.assertIn("por demanda", flat_params)
        self.assertIn("vigencia do contrato", flat_params)
        self.assertNotIn("activities.deadline <", sql_text)
        # Status múltiplos combinados com OR
        self.assertIn(" OR ", sql_text)
        # KPIs recebem os mesmos filtros
        kpis_sql = str(kpis_stmt.compile(dialect=postgresql.dialect()))
        self.assertIn(" IN (", kpis_sql)

    async def test_export_filtered_activities_supports_multi_select_lists_and_filename(self):
        now = datetime.now(timezone.utc)
        proj_id = uuid4()
        activity = Activity(
            id=uuid4(),
            project_id=proj_id,
            source_row_key="row-exp-multi",
            mrae="MRAE - I",
            instrument="Contrato de Concessão",
            nature="Por demanda",
            description="Ação filtrada por múltiplos critérios",
            department=["DSAN", "DEF"],
            start_date=date(2026, 4, 2),
            status="Em andamento",
            created_at=now,
            updated_at=now,
        )
        fake_user = User(
            name="Coordenador",
            email="coord@arpe.pe.gov.br",
            password_hash="hash",
            role="coordenador",
            is_active=True,
        )
        db = AsyncMock()
        db.execute = AsyncMock(return_value=_FakeRowsResult([(activity, "Concessão")]))

        response = await projects_router.export_filtered_activities_excel(
            _=fake_user,
            db=db,
            project=["Concessão", "Água"],
            executor=["DSAN", "DEF"],
            status_filter=["warn", "late"],
            mrae="MRAE - I",
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            'attachment; filename="atividades_arpe_concessao_agua_',
            response.headers.get("content-disposition", ""),
        )
        self.assertTrue(response.body.startswith(b"PK"))

    def test_server_side_sorting_compiles_extremes_nulls_last_and_status_rank(self):
        # Prazo Final Contratual DESC (mais recente -> mais antiga, nulos no final)
        desc_stmt, _ = build_activities_select_and_kpis_queries(
            ActivityQueryParams(sort_by="data_fim", sort_dir="desc")
        )
        desc_sql = str(desc_stmt.compile(dialect=postgresql.dialect()))
        self.assertIn(
            "ORDER BY activities.deadline DESC NULLS LAST, activities.start_date DESC NULLS LAST",
            desc_sql,
        )

        # Prazo Final Contratual ASC (mais antiga -> mais recente, nulos no final)
        asc_stmt, _ = build_activities_select_and_kpis_queries(
            ActivityQueryParams(sort_by="data_fim", sort_dir="asc")
        )
        asc_sql = str(asc_stmt.compile(dialect=postgresql.dialect()))
        self.assertIn(
            "ORDER BY activities.deadline ASC NULLS LAST, activities.start_date ASC NULLS LAST",
            asc_sql,
        )

        # Status DESC (Concluído=4 -> Em andamento=3 -> Custom=2 -> Atrasado=1 -> A Iniciar=0)
        status_stmt, _ = build_activities_select_and_kpis_queries(
            ActivityQueryParams(sort_by="status", sort_dir="desc")
        )
        status_sql = str(status_stmt.compile(dialect=postgresql.dialect()))
        order_part = status_sql.split("ORDER BY", 1)[1]
        self.assertIn("CASE WHEN", order_part)
        self.assertIn("DESC NULLS LAST", order_part)

        # Todas as 14 colunas suportadas compilam em ambas as direções (incluindo exportação)
        for field in (
            "projeto",
            "mrae",
            "instrument",
            "atividade",
            "responsavel",
            "data_inicio",
            "data_fim",
            "status",
            "nature",
            "sei_number",
            "object_summary",
            "arpe_entry_date",
            "arpe_final_date",
            "sei_2",
        ):
            for direction in ("asc", "desc"):
                stmt = build_activities_export_query(
                    ActivityQueryParams(sort_by=field, sort_dir=direction)
                )
                compiled = str(stmt.compile(dialect=postgresql.dialect()))
                self.assertIn("ORDER BY", compiled)
                self.assertIn("NULLS LAST", compiled.split("ORDER BY", 1)[1])

    async def test_list_paginated_activities_rejects_invalid_sort_with_400(self):
        db = AsyncMock()
        with self.assertRaises(HTTPException) as bad_field:
            await projects_router.list_paginated_activities(
                db=db,
                sort_by="coluna_inexistente",
            )
        self.assertEqual(bad_field.exception.status_code, 400)

        with self.assertRaises(HTTPException) as bad_dir:
            await projects_router.list_paginated_activities(
                db=db,
                sort_by="data_fim",
                sort_dir="aleatorio",
            )
        self.assertEqual(bad_dir.exception.status_code, 400)


if __name__ == "__main__":
    unittest.main()
