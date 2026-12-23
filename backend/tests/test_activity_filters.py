import unittest
from datetime import date

from app.domain.projects.activity_filters import (
    classify_effective_status,
    clean_executor_label,
    escape_like_term,
    fold_accents,
    matches_period_scope,
    normalize_multi_filter_values,
    normalize_period_ref,
    normalize_sort_params,
    normalize_status_filter_key,
    normalize_status_filter_keys,
    parse_month_bounds,
    parse_status_filter_tokens,
    resolve_period_bounds,
    summarize_activity_kpis,
)


class TestActivityFiltersDomain(unittest.TestCase):
    def test_parse_month_bounds_supports_iso_br_leap_year_and_year_limits(self):
        self.assertIsNone(parse_month_bounds(None))
        self.assertIsNone(parse_month_bounds("   "))
        self.assertEqual(parse_month_bounds("2026-04"), (date(2026, 4, 1), date(2026, 4, 30)))
        self.assertEqual(parse_month_bounds("02/2024"), (date(2024, 2, 1), date(2024, 2, 29)))
        self.assertEqual(parse_month_bounds("2024-01"), (date(2024, 1, 1), date(2024, 1, 31)))
        self.assertEqual(parse_month_bounds("2100-12"), (date(2100, 12, 1), date(2100, 12, 31)))

        with self.assertRaises(ValueError):
            parse_month_bounds("2026-13")
        with self.assertRaises(ValueError):
            parse_month_bounds("2023-12")
        with self.assertRaises(ValueError):
            parse_month_bounds("2101-01")
        with self.assertRaises(ValueError):
            parse_month_bounds("abril")

    def test_resolve_period_bounds_with_separate_year_and_optional_month(self):
        # Somente ano (mês opcional): cobre o ano inteiro
        self.assertEqual(
            resolve_period_bounds(ano_inicial=2026, ano_final=2026),
            (date(2026, 1, 1), date(2026, 12, 31)),
        )
        self.assertEqual(
            resolve_period_bounds(ano_inicial=2024),
            (date(2024, 1, 1), None),
        )
        self.assertEqual(
            resolve_period_bounds(ano_final=2100),
            (None, date(2100, 12, 31)),
        )

        # Ano obrigatório + mês opcional separado
        self.assertEqual(
            resolve_period_bounds(mes_inicial="12", ano_inicial=2026),
            (date(2026, 12, 1), None),
        )
        self.assertEqual(
            resolve_period_bounds(mes_inicial="4", ano_inicial=2026, mes_final="11", ano_final=2026),
            (date(2026, 4, 1), date(2026, 11, 30)),
        )

        # Retrocompatibilidade com YYYY-MM e MM/YYYY
        self.assertEqual(
            resolve_period_bounds("2026-04", "11/2026"),
            (date(2026, 4, 1), date(2026, 11, 30)),
        )

        # Mês sem ano deve falhar (ano obrigatório)
        with self.assertRaises(ValueError):
            resolve_period_bounds(mes_inicial="12")
        with self.assertRaises(ValueError):
            resolve_period_bounds(mes_final="05")

        # Ano fora de 2024..2100 e intervalo invertido
        with self.assertRaises(ValueError):
            resolve_period_bounds(ano_inicial=2023)
        with self.assertRaises(ValueError):
            resolve_period_bounds(ano_final=2101)
        with self.assertRaises(ValueError):
            resolve_period_bounds(mes_inicial="12", ano_inicial=2026, mes_final="11", ano_final=2026)

    def test_escape_like_term_and_accent_folding(self):
        self.assertEqual(escape_like_term("50%_meta\\a"), "50\\%\\_meta\\\\a")
        self.assertEqual(
            fold_accents("Filtros de Água Recebidos — Concessão"),
            "filtros de agua recebidos — concessao",
        )

    def test_clean_executor_label_and_status_filter_normalization(self):
        self.assertEqual(clean_executor_label("ARPE (DSAN)"), "DSAN")
        self.assertEqual(clean_executor_label("  CCPE "), "CCPE")
        self.assertEqual(clean_executor_label(None), "")

        self.assertIsNone(normalize_status_filter_key("todos"))
        self.assertEqual(normalize_status_filter_key("Concluído"), "ok")
        self.assertEqual(normalize_status_filter_key("Em andamento"), "warn")
        self.assertEqual(normalize_status_filter_key("A Iniciar"), "pending")
        self.assertEqual(normalize_status_filter_key("pending"), "pending")
        self.assertEqual(normalize_status_filter_key("Atrasado"), "late")

    def test_summarize_activity_kpis_counts_all_five_buckets(self):
        result = summarize_activity_kpis(
            ["Concluído", "Atrasado", "Em andamento", "A Iniciar", "A Iniciar", "Suspenso"]
        )
        self.assertEqual(
            result,
            {
                "total": 6,
                "concluidas": 1,
                "atrasadas": 1,
                "em_andamento": 1,
                "a_iniciar": 2,
            },
        )

    def test_classify_effective_status_rn01_rules(self):
        ref = date(2026, 11, 26)
        self.assertEqual(classify_effective_status(None, None, ref), "A Iniciar")
        self.assertEqual(classify_effective_status("   ", date(2026, 12, 10), ref), "A Iniciar")
        # Prazo vencido NÃO transforma automaticamente em 'Atrasado' (status é manual na planilha)
        self.assertEqual(classify_effective_status("A Iniciar", date(2026, 11, 1), ref), "A Iniciar")
        self.assertEqual(classify_effective_status("Em andamento", date(2026, 12, 1), ref), "Em andamento")
        self.assertEqual(classify_effective_status("Em andamento", date(2026, 11, 20), ref), "Em andamento")
        self.assertEqual(classify_effective_status("Concluído", date(2025, 1, 1), ref), "Concluído")
        # 'Atrasado' vem exclusivamente quando marcado manualmente na planilha
        self.assertEqual(classify_effective_status("Atrasado", date(2027, 6, 1), ref), "Atrasado")
        # Novos status criados na planilha são preservados verbatim mesmo com data passada
        self.assertEqual(classify_effective_status("Suspenso", date(2025, 1, 1), ref), "Suspenso")
        self.assertEqual(classify_effective_status("  Aguardando   Concessionária ", date(2025, 1, 1), ref), "Aguardando Concessionária")

        self.assertEqual(
            parse_status_filter_tokens(["warn", "Suspenso", "Atrasado", "suspenso"]),
            (("canonical", "warn"), ("custom", "suspenso"), ("canonical", "late")),
        )

    def test_matches_period_scope_rn04_milestone_and_explicit_ref_modes(self):
        dec_start = date(2026, 12, 1)
        dec_end = date(2026, 12, 31)
        end_2027 = date(2027, 12, 31)

        # Normalização de periodo_ref
        self.assertEqual(normalize_period_ref(None), "ambos")
        self.assertEqual(normalize_period_ref("final"), "final")
        self.assertEqual(normalize_period_ref("prazo_inicial"), "inicial")
        with self.assertRaises(ValueError):
            normalize_period_ref("invalido")

        # Sem filtro: exibe inclusive sem datas
        self.assertTrue(matches_period_scope(None, None, None, None))
        # Com filtro e sem nenhuma data: exclui
        self.assertFalse(matches_period_scope(None, None, dec_start, None))
        self.assertFalse(matches_period_scope(None, None, None, dec_end))

        # Com Início e Fim, atividade iniciada em Nov/2026 (antes de Dez/2026) NÃO entra
        # no modo padrão ('ambos') nem em 'inicial' — só entra em 'final' (explicitamente por vencimento)
        self.assertFalse(
            matches_period_scope(date(2026, 11, 23), date(2027, 11, 23), dec_start, end_2027)
        )
        self.assertTrue(
            matches_period_scope(
                date(2026, 11, 23), date(2027, 11, 23), dec_start, end_2027, "final"
            )
        )
        self.assertFalse(
            matches_period_scope(
                date(2026, 11, 23), date(2027, 11, 23), dec_start, end_2027, "inicial"
            )
        )

        # Atividade de 35 anos (Abr/2026..Abr/2061) NÃO polui o recorte Dez/2026..Dez/2027
        self.assertFalse(
            matches_period_scope(date(2026, 4, 2), date(2061, 4, 2), dec_start, end_2027)
        )

        # Atividade iniciada em Nov/2027 com fim em 2032 NÃO pode vazar em 'ambos' nem 'final'
        # (só entra quando a referência explícita for 'inicial')
        self.assertFalse(
            matches_period_scope(date(2027, 11, 23), date(2032, 11, 23), dec_start, end_2027)
        )
        self.assertTrue(
            matches_period_scope(
                date(2027, 11, 23), date(2032, 11, 23), dec_start, end_2027, "inicial"
            )
        )
        self.assertFalse(
            matches_period_scope(
                date(2027, 11, 23), date(2032, 11, 23), dec_start, end_2027, "final"
            )
        )

        # Em Dez/2026..Dez/2026, atividade 01/12/2026..05/01/2027 NÃO vaza em 'ambos'/'final'
        # (só aparece em 'inicial')
        self.assertFalse(
            matches_period_scope(date(2026, 12, 1), date(2027, 1, 5), dec_start, dec_end)
        )
        self.assertTrue(
            matches_period_scope(
                date(2026, 12, 1), date(2027, 1, 5), dec_start, dec_end, "inicial"
            )
        )
        self.assertFalse(
            matches_period_scope(
                date(2026, 12, 1), date(2027, 1, 5), dec_start, dec_end, "final"
            )
        )

        # Regressões reportadas: contenção estrita nas duas pontas
        nov_2026_start = date(2026, 11, 1)
        feb_2027_start = date(2027, 2, 1)
        mar_2027_end = date(2027, 3, 31)
        # Caso 1: Nov/2026..Mar/2027 jamais exibe atividades que terminam após Mar/2027
        self.assertFalse(
            matches_period_scope(date(2026, 11, 23), date(2027, 11, 23), nov_2026_start, mar_2027_end)
        )
        self.assertFalse(
            matches_period_scope(date(2027, 1, 15), date(2027, 6, 15), nov_2026_start, mar_2027_end)
        )
        self.assertFalse(
            matches_period_scope(date(2026, 11, 23), date(2032, 11, 23), nov_2026_start, mar_2027_end)
        )
        self.assertFalse(
            matches_period_scope(date(2027, 4, 1), date(2027, 5, 1), nov_2026_start, mar_2027_end)
        )
        # Caso 2: Fev/2027..Mar/2027 jamais exibe atividades iniciadas antes de Fev/2027
        self.assertFalse(
            matches_period_scope(date(2026, 11, 23), date(2027, 2, 21), feb_2027_start, mar_2027_end)
        )
        self.assertFalse(
            matches_period_scope(date(2026, 11, 23), date(2027, 3, 31), feb_2027_start, mar_2027_end)
        )
        self.assertFalse(
            matches_period_scope(date(2026, 4, 2), date(2027, 2, 15), nov_2026_start, mar_2027_end)
        )
        # Datas inconsistentes/invertidas -> excluída
        self.assertFalse(
            matches_period_scope(date(2027, 5, 1), date(2027, 2, 15), nov_2026_start, mar_2027_end)
        )
        # Ambas as datas dentro do intervalo -> exibidas
        self.assertTrue(
            matches_period_scope(date(2026, 12, 1), date(2027, 1, 5), nov_2026_start, mar_2027_end)
        )
        self.assertTrue(
            matches_period_scope(date(2027, 2, 1), date(2027, 3, 31), feb_2027_start, mar_2027_end)
        )
        # Sem Prazo Final ('Não se aplica'): Prazo Inicial dentro de [Início..Fim]
        self.assertTrue(
            matches_period_scope(date(2026, 11, 23), None, nov_2026_start, mar_2027_end)
        )
        self.assertFalse(
            matches_period_scope(date(2026, 4, 2), None, nov_2026_start, mar_2027_end)
        )
        self.assertFalse(
            matches_period_scope(date(2027, 4, 1), None, nov_2026_start, mar_2027_end)
        )
        # Sem Prazo Inicial ('Não se aplica'): Prazo Final dentro de [Início..Fim]
        self.assertTrue(
            matches_period_scope(None, date(2026, 11, 23), nov_2026_start, mar_2027_end)
        )
        self.assertFalse(
            matches_period_scope(None, date(2027, 4, 1), nov_2026_start, mar_2027_end)
        )
        self.assertFalse(
            matches_period_scope(None, date(2027, 1, 15), feb_2027_start, mar_2027_end)
        )
        # Sem nenhuma data -> excluída
        self.assertFalse(
            matches_period_scope(None, None, feb_2027_start, mar_2027_end)
        )

        # Apenas period_start informado ('ambos'): start >= period_start (independente do fim)
        self.assertTrue(matches_period_scope(date(2026, 12, 1), None, dec_start, None))
        self.assertTrue(matches_period_scope(date(2035, 1, 1), date(2061, 4, 2), date(2035, 1, 1), None))
        self.assertFalse(matches_period_scope(date(2026, 4, 2), date(2061, 4, 2), date(2035, 1, 1), None))
        self.assertFalse(matches_period_scope(date(2026, 11, 23), date(2026, 12, 23), dec_start, None))
        self.assertFalse(matches_period_scope(date(2026, 11, 15), date(2026, 11, 30), dec_start, None))

        # Apenas period_end informado ('ambos'): exige effective_deadline <= period_end e start <= period_end
        self.assertTrue(matches_period_scope(date(2026, 11, 23), date(2026, 12, 23), None, dec_end))
        self.assertTrue(matches_period_scope(date(2026, 11, 23), date(2027, 2, 21), None, mar_2027_end))
        self.assertTrue(matches_period_scope(None, date(2026, 12, 20), None, dec_end))
        self.assertFalse(matches_period_scope(date(2026, 11, 15), None, None, dec_end))
        self.assertFalse(matches_period_scope(date(2026, 12, 1), date(2027, 1, 5), None, dec_end))
        self.assertFalse(matches_period_scope(date(2027, 5, 1), date(2026, 12, 20), None, dec_end))

    def test_normalize_multi_filter_values_and_status_keys(self):
        self.assertEqual(normalize_multi_filter_values(None), ())
        self.assertEqual(normalize_multi_filter_values("todos"), ())
        self.assertEqual(
            normalize_multi_filter_values(["DSAN", "  DEF ", "dsan", "todas", ""]),
            ("DSAN", "DEF"),
        )
        # Vírgulas em nomes de instrumentos não são quebradas quando split_commas=False
        self.assertEqual(
            normalize_multi_filter_values(["Contrato A, B", "Contrato C"]),
            ("Contrato A, B", "Contrato C"),
        )
        self.assertEqual(
            normalize_status_filter_keys(["warn", "late", "Em andamento", "pending"]),
            ("warn", "late", "pending"),
        )
        self.assertEqual(
            normalize_status_filter_keys("ok,late"),
            ("ok", "late"),
        )

    def test_normalize_sort_params_defaults_and_whitelist(self):
        self.assertEqual(normalize_sort_params(None, None), (None, "asc"))
        self.assertEqual(normalize_sort_params("   ", "desc"), (None, "asc"))
        # Datas e status iniciam em desc (mais recente -> mais antiga; Concluído -> A Iniciar)
        self.assertEqual(normalize_sort_params("data_fim"), ("data_fim", "desc"))
        self.assertEqual(normalize_sort_params("data_inicio"), ("data_inicio", "desc"))
        self.assertEqual(normalize_sort_params("arpe_final_date"), ("arpe_final_date", "desc"))
        self.assertEqual(normalize_sort_params("status"), ("status", "desc"))
        # Direção explícita respeitada e aliases resolvidos
        self.assertEqual(normalize_sort_params("prazo_final", "asc"), ("data_fim", "asc"))
        self.assertEqual(normalize_sort_params("executor", "desc"), ("responsavel", "desc"))
        self.assertEqual(normalize_sort_params("acao"), ("atividade", "asc"))
        # Whitelist rejeita campo ou direção arbitrários
        with self.assertRaises(ValueError):
            normalize_sort_params("drop_table")
        with self.assertRaises(ValueError):
            normalize_sort_params("data_fim", "sideways")


if __name__ == "__main__":
    unittest.main()
