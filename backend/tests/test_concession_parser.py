import unittest
from datetime import date

from app.domain.projects.concession_parser import (
    build_concession_header_map,
    normalize_concession_status,
    normalize_mrae,
    normalize_periodicity,
    normalize_responsible,
    parse_concession_sheet,
    parse_hybrid_date,
    split_executors,
)


LIVE_LIKE_HEADER = [
    "MRAE",
    "Instrumento",
    "Cláusula",
    "Fase",
    "Grupos temáticos",
    "Ação",
    "Natureza",
    "Etapa prévia",
    "Prazo da etapa prévia",
    "Responsável",
    "Executor (áreas da ARPE)",
    "Prazo contratual da ARPE",
    "Periodicidade",
    "Prazo inicial",
    "Mês inicial",
    "Ano inicial",
    "Prazo final",
    "Mês final",
    "Ano final",
    "Prazo inicial realizado ",
    "Prazo final realizado",
    "Status da ação",
    "Observações",
    "SEI",
    "Resumo DO OBJETO",
    "Data de entrada da ARPE",
    "Data de final da ARPE",
    "Status",
    "SEI",
    "Resumo",
]


class TestConcessionParser(unittest.TestCase):
    def test_normalizers_clean_spaces_case_and_empty_status(self):
        self.assertEqual(normalize_mrae("  MRAE - I "), "MRAE - I")
        self.assertEqual(normalize_mrae("MRAE-II"), "MRAE - II")
        self.assertEqual(normalize_concession_status(None), "A Iniciar")
        self.assertEqual(normalize_concession_status("   "), "A Iniciar")
        self.assertEqual(normalize_concession_status("A Iniciar"), "A Iniciar")
        self.assertEqual(normalize_concession_status("Em andamento"), "Em andamento")
        self.assertEqual(normalize_concession_status("Concluído"), "Concluído")
        self.assertEqual(normalize_responsible("VERIFICADOR INDEPENDENTE."), "Verificador Independente")
        self.assertEqual(normalize_responsible("CONCESSIONÁRIA"), "Concessionária")
        self.assertEqual(normalize_responsible("ARPE"), "ARPE")
        self.assertEqual(normalize_periodicity("anual"), "Anual")
        self.assertEqual(normalize_periodicity("Único"), "Única")

    def test_split_executors_handles_slashes_and_word_e_without_breaking_de(self):
        self.assertEqual(split_executors("DSAN/ CCPE"), ["DSAN", "CCPE"])
        self.assertEqual(split_executors("DSAN e DPRES"), ["DSAN", "DPRES"])
        self.assertEqual(
            split_executors("Membros ARPE do Comitê de Transição"),
            ["Membros ARPE do Comitê de Transição"],
        )
        self.assertIsNone(split_executors("   "))

    def test_parse_hybrid_date_separates_dates_from_text_rules(self):
        self.assertEqual(parse_hybrid_date("02/04/2026"), (date(2026, 4, 2), None))
        self.assertEqual(parse_hybrid_date("Não se aplica"), (None, "Não se aplica"))
        self.assertEqual(parse_hybrid_date("90 dias"), (None, "90 dias"))
        self.assertEqual(parse_hybrid_date("   "), (None, None))

    def test_header_map_handles_duplicate_sei_and_rejects_missing_required(self):
        col_map = build_concession_header_map(LIVE_LIKE_HEADER)
        self.assertEqual(col_map["sei_number"], 23)
        self.assertEqual(col_map["sei_2"], 28)
        self.assertEqual(col_map["arpe_status"], 27)
        self.assertEqual(col_map["status"], 21)

        explicit_sei_header = [
            "SEI 1" if i == 23 else ("SEI 2" if i == 28 else col)
            for i, col in enumerate(LIVE_LIKE_HEADER)
        ]
        explicit_map = build_concession_header_map(explicit_sei_header)
        self.assertEqual(explicit_map["sei_number"], 23)
        self.assertEqual(explicit_map["sei_2"], 28)

        with self.assertRaises(ValueError):
            build_concession_header_map(["Instrumento", "Cláusula"])

    def test_parse_concession_sheet_handles_ragged_rows_null_status_and_duplicates(self):
        rows = [
            LIVE_LIKE_HEADER,
            [
                "MRAE - I ",
                "Contrato de Concessão",
                "2.3.1",
                "Transição + Operação",
                "Normas",
                "Observar resoluções",
                "Condicionada",
                "      ",
                "Não se aplica",
                "CONCESSIONÁRIA",
                "DSAN/DEF",
                "35 anos",
                "anual",
                "02/04/2026",
                "",
                "",
                "Não se aplica",
            ],
            [],
            [
                "MRAE - I",
                "Contrato de Concessão",
                "2.3.1",
                "Transição + Operação",
                "Normas",
                "Observar resoluções",
                "Condicionada",
                "Não se aplica",
                "90 dias",
                "ARPE",
                "DSAN e DPRES",
                "35 anos",
                "Por demanda",
                "Não se aplica",
                "",
                "",
                "23/11/2026",
                "",
                "",
                "",
                "",
                "",
                "Filtros de água recebidos",
                "0030215479/2026",
                "",
                "",
                "",
                "",
                "SEI-SEC-01",
                "Resumo teste",
            ],
        ]

        parsed = parse_concession_sheet(rows)
        self.assertEqual(len(parsed), 2)

        first, second = parsed
        self.assertEqual(first["mrae"], "MRAE - I")
        self.assertEqual(first["status"], "A Iniciar")
        self.assertIsNone(first["prior_step"])
        self.assertEqual(first["start_date"], date(2026, 4, 2))
        self.assertIsNone(first["deadline"])
        self.assertEqual(first["final_deadline_text"], "Não se aplica")
        self.assertEqual(first["department"], ["DSAN", "DEF"])
        self.assertEqual(first["periodicity"], "Anual")

        self.assertEqual(second["status"], "A Iniciar")
        self.assertEqual(second["department"], ["DSAN", "DPRES"])
        self.assertEqual(second["deadline"], date(2026, 11, 23))
        self.assertEqual(second["sei_number"], "0030215479/2026")
        self.assertEqual(second["sei_2"], "SEI-SEC-01")
        self.assertEqual(second["summary"], "Resumo teste")
        self.assertNotEqual(first["source_row_key"], second["source_row_key"])

    def test_parse_concession_sheet_skips_leading_blank_rows_like_agua_tab(self):
        rows = [
            [],
            ["   ", None],
            LIVE_LIKE_HEADER,
            [
                "MRAE - I ",
                "Contrato de Produção de Água ",
                "3.2",
                "Transição + Operação",
                "Mediação",
                "Dirimir dúvidas surgidas na aplicação do contrato",
                "Por demanda",
                "Não se aplica",
                "Não se aplica",
                "COMPANHIA",
                "DSAN/CJUR",
                "35 anos",
                "Por demanda",
                "02/04/2026",
            ],
        ]
        parsed = parse_concession_sheet(rows)
        self.assertEqual(len(parsed), 1)
        self.assertEqual(parsed[0]["mrae"], "MRAE - I")
        self.assertEqual(parsed[0]["instrument"], "Contrato de Produção de Água")
        self.assertEqual(parsed[0]["department"], ["DSAN", "CJUR"])
        self.assertEqual(parsed[0]["start_date"], date(2026, 4, 2))
        self.assertEqual(parsed[0]["status"], "A Iniciar")

    def test_parse_50_column_concessao_with_contratual_deadlines_five_arpe_cycles_and_partial_dates(self):
        headers_50 = [
            "Mrae",
            "Instrumento",
            "Cláusula",
            "Fase",
            "Grupos temáticos",
            "Ação",
            "Natureza",
            "Etapa prévia",
            "Prazo da etapa prévia",
            "Responsável",
            "Executor (áreas da ARPE)",
            "Prazo contratual da ARPE",
            "Periodicidade",
            "Prazo inicial Contratual",
            "Mês inicial",
            "Ano inicial",
            "Prazo final Contratual",
            "Mês final",
            "Ano final",
            "Prazo inicial realizado ",
            "Prazo final realizado",
            "Status da ação",
            "Observações",
            "SEI",
            "Resumo DO OBJETO",
            "1Data de entrada da ARPE ",
            "1Data de final da ARPE ",
            "1Status ",
            "1SEI ",
            "1Resumo ",
            "2Data de entrada da ARPE ",
            "2Data de final da ARPE ",
            "2Status",
            "2SEI",
            "2Resumo",
            "3Data de entrada da ARPE ",
            "3Data de final da ARPE ",
            "3Status ",
            "3SEI ",
            "3Resumo ",
            "4Data de entrada da ARPE ",
            "4Data de final da ARPE",
            "4Status ",
            "4SEI ",
            "4Resumo",
            "5Data de entrada da ARPE",
            "5Data de final da ARPE",
            "5Status ",
            "5SEI",
            "5Resumo",
        ]

        row_full_5_cycles = [""] * 50
        row_full_5_cycles[0] = "MRAE - II"
        row_full_5_cycles[1] = "Contrato de Concessão"
        row_full_5_cycles[2] = "9.6"
        row_full_5_cycles[5] = "Receber mensalmente relatório de inventário"
        row_full_5_cycles[10] = "DSAN/DEF"
        row_full_5_cycles[13] = "28/04/2026"
        row_full_5_cycles[16] = "22/11/2027"
        row_full_5_cycles[21] = "Em andamento"
        row_full_5_cycles[23] = "SEI-GERAL-01"
        row_full_5_cycles[24] = "Inventário AQUA"

        cycle_samples = [
            ("08/06/2026", "08/07/2026", "Concluído", "0030200001.004996/2026-38", "1º relatório"),
            ("07/07/2026", "17/07/2026", "Concluído", "00078110022454.000004/2026-52", "2º relatório"),
            ("07/08/2026", "21/08/2026", "Concluído", "00078110022454.000012/2026-07", "3º relatório"),
            ("11/09/2026", "13/10/2026", "Concluído", "00078110022454.000011/2026-54", "4º relatório"),
            ("07/10/2026", "09/12/2026", "Concluído", "0030200001.008590/2026-24", "5º relatório"),
        ]
        for idx, (d_in, d_out, st, sei, res) in enumerate(cycle_samples):
            base = 25 + idx * 5
            row_full_5_cycles[base] = d_in
            row_full_5_cycles[base + 1] = d_out
            row_full_5_cycles[base + 2] = st
            row_full_5_cycles[base + 3] = sei
            row_full_5_cycles[base + 4] = res

        row_partial_dates = [""] * 50
        row_partial_dates[0] = "MRAE - I"
        row_partial_dates[1] = "Contrato de Concessão"
        row_partial_dates[2] = "26.3"
        row_partial_dates[5] = "Avaliar Plano de emergência e contingência"
        row_partial_dates[23] = "00078110022454.000025/2026-78"
        row_partial_dates[25] = "14/12"
        row_partial_dates[26] = "12/02"
        row_partial_dates[27] = "Em andamento"

        parsed = parse_concession_sheet([headers_50, row_full_5_cycles, row_partial_dates])
        self.assertEqual(len(parsed), 2)

        full_item, partial_item = parsed
        self.assertEqual(full_item["start_date"], date(2026, 4, 28))
        self.assertEqual(full_item["deadline"], date(2027, 11, 22))
        self.assertEqual(full_item["sei_number"], "SEI-GERAL-01")
        self.assertEqual(full_item["object_summary"], "Inventário AQUA")
        self.assertEqual(full_item["arpe_entry_date"], date(2026, 6, 8))
        self.assertEqual(full_item["arpe_final_date"], date(2026, 7, 8))
        self.assertEqual(full_item["sei_2"], "0030200001.004996/2026-38")
        self.assertEqual(len(full_item["arpe_ciclos"]), 5)
        self.assertEqual(full_item["arpe_ciclos"][4]["ciclo"], 5)
        self.assertEqual(full_item["arpe_ciclos"][4]["data_final"], "2026-12-09")
        self.assertEqual(full_item["arpe_ciclos"][4]["sei"], "0030200001.008590/2026-24")
        self.assertEqual(full_item["arpe_ciclos"][4]["resumo"], "5º relatório")

        self.assertIsNone(partial_item["arpe_entry_date"])
        self.assertEqual(partial_item["arpe_entry_date_text"], "14/12")
        self.assertIsNone(partial_item["arpe_final_date"])
        self.assertEqual(partial_item["arpe_final_date_text"], "12/02")
        self.assertEqual(len(partial_item["arpe_ciclos"]), 1)
        self.assertEqual(partial_item["arpe_ciclos"][0]["data_entrada_texto"], "14/12")
        self.assertEqual(partial_item["arpe_ciclos"][0]["data_final_texto"], "12/02")
        self.assertEqual(partial_item["arpe_ciclos"][0]["status"], "Em andamento")

    def test_saves_all_prazo_dates_arpe_1_aliases_and_month_year_fallback(self):
        headers = [
            "MRAE",
            "Instrumento",
            "Ação",
            "Prazo inicial Contratual",
            "Mês inicial",
            "Ano inicial",
            "Prazo final Contratual",
            "Mês final",
            "Ano final",
            "Prazo inicial realizado",
            "Prazo final realizado",
            "1 Data inicial da ARPE",
            "1 Data final da ARPE",
            "1 Status",
            "1 SEI",
        ]
        rows = [
            headers,
            [
                "MRAE - I",
                "Contrato de Concessão",
                "Aferir indicadores",
                "02/04/2026",
                "Abril",
                "2026",
                "29/09/2026",
                "Setembro",
                "2026",
                "05/04/2026",
                "22/11/2026",
                "06/05/2026",
                "07/05/2026",
                "Concluído",
                "0030200001.003776/2026-97",
            ],
            [
                "MRAE - II",
                "Contrato de Concessão",
                "Analisar prorrogação",
                "",
                "novembro",
                "2026",
                "",
                "Dezembro",
                "2026",
                "",
                "",
                "",
                "",
                "",
                "",
            ],
        ]

        parsed = parse_concession_sheet(rows)
        self.assertEqual(len(parsed), 2)

        first, second = parsed
        self.assertEqual(first["start_date"], date(2026, 4, 2))
        self.assertEqual(first["deadline"], date(2026, 9, 29))
        self.assertEqual(first["actual_start_date"], date(2026, 4, 5))
        self.assertEqual(first["actual_end_date"], date(2026, 11, 22))
        self.assertIsNone(first["new_date"])
        self.assertEqual(first["arpe_entry_date"], date(2026, 5, 6))
        self.assertEqual(first["arpe_final_date"], date(2026, 5, 7))
        self.assertEqual(first["arpe_ciclos"][0]["data_entrada"], "2026-05-06")
        self.assertEqual(first["arpe_ciclos"][0]["data_final"], "2026-05-07")
        self.assertEqual(first["arpe_ciclos"][0]["sei"], "0030200001.003776/2026-97")

        self.assertIsNone(second["start_date"])
        self.assertEqual(second["initial_deadline_text"], "Novembro/2026")
        self.assertIsNone(second["deadline"])
        self.assertEqual(second["final_deadline_text"], "Dezembro/2026")


if __name__ == "__main__":
    unittest.main()
