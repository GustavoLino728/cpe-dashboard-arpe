import unittest
from datetime import date

from app.domain.notifications.deadline_policy import (
    build_deadline_email_html,
    collect_unique_emails,
    evaluate_deadline_alert,
)


class TestDeadlinePolicy(unittest.TestCase):
    def test_ignores_completed_missing_deadline_and_beyond_90_days(self):
        ref = date(2026, 11, 30)
        self.assertIsNone(
            evaluate_deadline_alert("Ação A", "A Iniciar", None, ref)
        )
        self.assertIsNone(
            evaluate_deadline_alert("Ação B", "Concluído", date(2026, 11, 1), ref)
        )
        self.assertIsNone(
            evaluate_deadline_alert("Ação C", "CONCLUÍDA", date(2026, 12, 10), ref)
        )
        self.assertIsNone(
            evaluate_deadline_alert("Ação D", "A Iniciar", date(2027, 3, 1), ref)
        )

    def test_classifies_90_60_30_and_overdue_milestones(self):
        ref = date(2026, 11, 30)

        spec_90 = evaluate_deadline_alert("Ação 90", "A Iniciar", date(2027, 2, 28), ref)
        self.assertIsNotNone(spec_90)
        self.assertEqual(spec_90.milestone, "90d")
        self.assertEqual(spec_90.msg_type, "info")
        self.assertEqual(spec_90.days_left, 90)

        spec_61 = evaluate_deadline_alert("Ação 61", "A Iniciar", date(2027, 1, 30), ref)
        self.assertEqual(spec_61.milestone, "90d")

        spec_60 = evaluate_deadline_alert("Ação 60", "Em andamento", date(2027, 1, 29), ref)
        self.assertEqual(spec_60.milestone, "60d")
        self.assertEqual(spec_60.msg_type, "info")

        spec_30 = evaluate_deadline_alert("Ação 30", None, date(2026, 12, 30), ref)
        self.assertEqual(spec_30.milestone, "30d")
        self.assertEqual(spec_30.msg_type, "warning")

        spec_today = evaluate_deadline_alert("Ação Hoje", "A Iniciar", date(2026, 11, 30), ref)
        self.assertEqual(spec_today.milestone, "30d")
        self.assertIn("vence hoje", spec_today.content)

        spec_overdue = evaluate_deadline_alert("Ação Atrasada", "A Iniciar", date(2026, 11, 29), ref)
        self.assertEqual(spec_overdue.milestone, "overdue")
        self.assertEqual(spec_overdue.msg_type, "critical")
        self.assertIn("atrasada há 1 dia", spec_overdue.content)

    def test_collect_unique_emails_deduplicates_case_insensitively(self):
        emails = collect_unique_emails(
            ["Ana@arpe.pe.gov.br", None, "  "],
            ["ana@arpe.pe.gov.br", "dsan@arpe.pe.gov.br", "DSAN@ARPE.PE.GOV.BR"],
        )
        self.assertEqual(emails, ["Ana@arpe.pe.gov.br", "dsan@arpe.pe.gov.br"])

    def test_build_deadline_email_html_escapes_content_and_includes_metadata(self):
        html_body = build_deadline_email_html(
            title="Aviso urgente: prazo em até 30 dias",
            content="Teste <script>alert(1)</script>",
            description="Revisar cláusula 8.5",
            status="A Iniciar",
            target_date=date(2026, 12, 20),
            sei_number="0001/2026",
            departments=["DSAN", "CCPE"],
            mrae="MRAE - I",
            instrument="Contrato de Concessão",
            recipient_name="Luiz",
        )
        self.assertNotIn("<script>", html_body)
        self.assertIn("&lt;script&gt;", html_body)
        self.assertIn("MRAE - I", html_body)
        self.assertIn("Contrato de Concessão", html_body)
        self.assertIn("20/12/2026", html_body)
        self.assertIn("DSAN, CCPE", html_body)


if __name__ == "__main__":
    unittest.main()
