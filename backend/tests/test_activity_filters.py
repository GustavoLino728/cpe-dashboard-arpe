import unittest
from datetime import date

from app.domain.projects.activity_filters import (
    classify_effective_status,
    clean_executor_label,
    escape_like_term,
    fold_accents,
    matches_period_scope,
    normalize_period_ref,
    normalize_status_filter_key,
    parse_month_bounds,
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
            ["Concluído", "Atrasado", "Em andamento", "A Iniciar", "A Iniciar"]
        )
        self.assertEqual(
            result,
            {
                "total": 5,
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
        self.assertEqual(classify_effective_status("A Iniciar", date(2026, 11, 1), ref), "Atrasado")
        self.assertEqual(classify_effective_status("Em andamento", date(2026, 12, 1), ref), "Em andamento")
        self.assertEqual(classify_effective_status("Em andamento", date(2026, 11, 20), ref), "Atrasado")
        self.assertEqual(classify_effective_status("Concluído", date(2025, 1, 1), ref), "Concluído")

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

        # Caso real reportado: atividade iniciada em Nov/2026 com prazo final em Nov/2027
        # DEVE aparecer no filtro Dez/2026..Dez/2027 no modo padrão ('ambos') e em 'final'
        self.assertTrue(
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

        # Atividade iniciada em Nov/2027 com fim em 2032 aparece em 'ambos' e 'inicial', não em 'final'
        self.assertTrue(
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

        # Em Dez/2026..Dez/2026, atividade 01/12/2026..05/01/2027 entra em 'ambos'/'inicial', mas sai em 'final'
        self.assertTrue(
            matches_period_scope(date(2026, 12, 1), date(2027, 1, 5), dec_start, dec_end)
        )
        self.assertFalse(
            matches_period_scope(
                date(2026, 12, 1), date(2027, 1, 5), dec_start, dec_end, "final"
            )
        )

        # Apenas period_start informado ('ambos'): start >= period_start (independente do fim)
        self.assertTrue(matches_period_scope(date(2026, 12, 1), None, dec_start, None))
        self.assertTrue(matches_period_scope(date(2035, 1, 1), date(2061, 4, 2), date(2035, 1, 1), None))
        self.assertFalse(matches_period_scope(date(2026, 4, 2), date(2061, 4, 2), date(2035, 1, 1), None))
        self.assertFalse(matches_period_scope(date(2026, 11, 23), date(2026, 12, 23), dec_start, None))
        self.assertFalse(matches_period_scope(date(2026, 11, 15), date(2026, 11, 30), dec_start, None))

        # Apenas period_end informado ('ambos'): exige effective_deadline <= period_end
        self.assertTrue(matches_period_scope(date(2026, 11, 23), date(2026, 12, 23), None, dec_end))
        self.assertTrue(matches_period_scope(None, date(2026, 12, 20), None, dec_end))
        self.assertFalse(matches_period_scope(date(2026, 11, 15), None, None, dec_end))
        self.assertFalse(matches_period_scope(date(2026, 12, 1), date(2027, 1, 5), None, dec_end))


if __name__ == "__main__":
    unittest.main()
