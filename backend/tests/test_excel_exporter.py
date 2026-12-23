import unittest
from datetime import date
from io import BytesIO
from types import SimpleNamespace

from openpyxl import load_workbook

from app.domain.projects.excel_exporter import (
    EXPORT_COLUMNS,
    build_export_filename,
    export_activities_to_excel_bytes,
    sanitize_spreadsheet_text,
)


def _make_activity(**overrides):
    defaults = {
        "mrae": "MRAE - II",
        "instrument": "Contrato de Concessão",
        "contract": "Contrato de Concessão",
        "clause": "9.6",
        "phase": "Transição + Operação",
        "thematic_group": "Bens Reversíveis",
        "group_item": "Bens Reversíveis",
        "description": "Receber mensalmente relatório de inventário",
        "nature": "Determinada",
        "prior_step": "Não se aplica",
        "prior_step_deadline": None,
        "prior_step_deadline_text": "Não se aplica",
        "primary_responsible": "Concessionária",
        "department": ["DSAN", "DEF"],
        "contractual_deadline_text": "208 dias",
        "periodicity": "Mensal",
        "start_date": date(2026, 4, 28),
        "initial_deadline_text": None,
        "deadline": date(2026, 11, 22),
        "final_deadline_text": None,
        "new_date": None,
        "actual_start_date": date(2026, 4, 28),
        "actual_end_date": None,
        "status": "Em andamento",
        "observations": "=CMD|' /C calc'!A0",
        "sei_number": "SEI-GERAL-99",
        "object_summary": "Acompanhamento inventário AQUA",
        "arpe_entry_date": date(2026, 6, 8),
        "arpe_entry_date_text": None,
        "arpe_final_date": date(2026, 7, 8),
        "arpe_final_date_text": None,
        "arpe_status": "Concluído",
        "sei_2": "0030200001.004996/2026-38",
        "summary": "1º relatório",
        "arpe_ciclos": [
            {
                "ciclo": 1,
                "data_entrada": "2026-06-08",
                "data_entrada_texto": None,
                "data_final": "2026-07-08",
                "data_final_texto": None,
                "status": "Concluído",
                "sei": "0030200001.004996/2026-38",
                "resumo": "1º relatório",
            },
            {
                "ciclo": 5,
                "data_entrada": None,
                "data_entrada_texto": "14/12",
                "data_final": "2026-12-09",
                "data_final_texto": None,
                "status": "Concluído",
                "sei": "0030200001.008590/2026-24",
                "resumo": "5º relatório consolidado",
            },
        ],
    }
    defaults.update(overrides)
    return SimpleNamespace(**defaults)


class TestExcelExporter(unittest.TestCase):
    def test_sanitize_spreadsheet_text_neutralizes_formula_injection(self):
        self.assertIsNone(sanitize_spreadsheet_text(None))
        self.assertEqual(sanitize_spreadsheet_text("Texto normal"), "Texto normal")
        self.assertEqual(sanitize_spreadsheet_text("=SUM(A1:A2)"), "'=SUM(A1:A2)")
        self.assertEqual(sanitize_spreadsheet_text(" +1+1"), "' +1+1")
        self.assertEqual(sanitize_spreadsheet_text("-2+3"), "'-2+3")
        self.assertEqual(sanitize_spreadsheet_text("@HYPERLINK()"), "'@HYPERLINK()")

    def test_build_export_filename_normalizes_project_slug(self):
        ref = date(2026, 12, 18)
        self.assertEqual(
            build_export_filename(None, ref),
            "atividades_arpe_2026-12-18.xlsx",
        )
        self.assertEqual(
            build_export_filename("todos", ref),
            "atividades_arpe_2026-12-18.xlsx",
        )
        self.assertEqual(
            build_export_filename("Água", ref),
            "atividades_arpe_agua_2026-12-18.xlsx",
        )
        self.assertEqual(
            build_export_filename("Concessão", ref),
            "atividades_arpe_concessao_2026-12-18.xlsx",
        )

    def test_export_activities_to_excel_bytes_includes_all_52_columns_dates_and_cycles(self):
        # Mesmo se houver new_date legado, a exportação obedece exclusivamente ao deadline contratual
        act = _make_activity(new_date=date(2030, 1, 15))
        raw_xlsx = export_activities_to_excel_bytes(
            [(act, "Concessão")],
            reference_date=date(2026, 12, 18),
        )
        self.assertGreater(len(raw_xlsx), 2000)

        wb = load_workbook(BytesIO(raw_xlsx))
        ws = wb["Atividades Filtradas"]
        self.assertEqual(ws.freeze_panes, "A2")
        self.assertEqual(ws.max_column, len(EXPORT_COLUMNS))
        self.assertEqual(len(EXPORT_COLUMNS), 52)
        self.assertEqual(ws.max_row, 2)

        headers = [ws.cell(row=1, column=i).value for i in range(1, ws.max_column + 1)]
        col_index = {h: idx + 1 for idx, h in enumerate(headers)}

        self.assertEqual(ws.cell(2, col_index["Tabela / Aba"]).value, "Concessão")
        self.assertEqual(ws.cell(2, col_index["MRAE"]).value, "MRAE - II")
        self.assertEqual(ws.cell(2, col_index["Executor (áreas da ARPE)"]).value, "DSAN / DEF")
        self.assertEqual(ws.cell(2, col_index["Prazo da etapa prévia"]).value, "Não se aplica")
        self.assertEqual(
            ws.cell(2, col_index["Prazo inicial Contratual"]).value.date()
            if hasattr(ws.cell(2, col_index["Prazo inicial Contratual"]).value, "date")
            else ws.cell(2, col_index["Prazo inicial Contratual"]).value,
            date(2026, 4, 28),
        )
        self.assertEqual(ws.cell(2, col_index["Mês inicial"]).value, "Abril")
        self.assertEqual(ws.cell(2, col_index["Ano inicial"]).value, 2026)
        self.assertEqual(ws.cell(2, col_index["Mês final"]).value, "Novembro")
        self.assertEqual(ws.cell(2, col_index["Ano final"]).value, 2026)

        # Status é manual na planilha: mesmo com prazo final < ref, não converte para Atrasado
        self.assertEqual(ws.cell(2, col_index["Status da ação"]).value, "Em andamento")
        self.assertEqual(ws.cell(2, col_index["Status calculado (Painel)"]).value, "Em andamento")

        # Formula injection neutralizada na coluna Observações
        self.assertEqual(ws.cell(2, col_index["Observações"]).value, "'=CMD|' /C calc'!A0")

        # Ciclos 1 e 5 preenchidos (incluindo data parcial '14/12' no Ciclo 5), Ciclo 2 vazio
        self.assertEqual(
            ws.cell(2, col_index["1SEI"]).value,
            "0030200001.004996/2026-38",
        )
        self.assertIsNone(ws.cell(2, col_index["2SEI"]).value)
        self.assertEqual(ws.cell(2, col_index["5Data de entrada da ARPE"]).value, "14/12")
        c5_final = ws.cell(2, col_index["5Data de final da ARPE"]).value
        self.assertEqual(
            c5_final.date() if hasattr(c5_final, "date") else c5_final,
            date(2026, 12, 9),
        )
        self.assertEqual(
            ws.cell(2, col_index["5SEI"]).value,
            "0030200001.008590/2026-24",
        )
        self.assertEqual(
            ws.cell(2, col_index["5Resumo"]).value,
            "5º relatório consolidado",
        )


if __name__ == "__main__":
    unittest.main()
