from io import BytesIO
import json
import unittest
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError
from uuid import uuid4

from fastapi import HTTPException

from app.core import email as email_module
from app.core.email import EmailDeliveryError, EmailDeliveryResult, send_email
from app.domain.notifications.router import send_test_email
from app.domain.notifications.schemas import TestEmailIn
from app.domain.users.models import User


class _FakeHttpResponse:
    def __init__(self, body: dict):
        self._raw = json.dumps(body).encode("utf-8")

    def read(self) -> bytes:
        return self._raw

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


class TestEmailServiceAndAdminRoute(unittest.IsolatedAsyncioTestCase):
    def test_send_email_prefers_brevo_http_api_when_api_key_is_set(self):
        captured = {}

        def fake_urlopen(req, timeout=None):
            captured["url"] = req.full_url
            captured["headers"] = {k.lower(): v for k, v in req.header_items()}
            captured["body"] = json.loads(req.data.decode("utf-8"))
            captured["timeout"] = timeout
            return _FakeHttpResponse({"messageId": "<msg-123@brevo>"})

        with (
            patch.object(email_module.settings, "brevo_api_key", "xkeysib-test-key"),
            patch.object(email_module.settings, "smtp_from", "cpearpe@gmail.com"),
            patch.object(email_module.settings, "email_sender_name", "CPE - ARPE"),
            patch.object(email_module, "urlopen", side_effect=fake_urlopen),
        ):
            result = send_email("dest@arpe.pe.gov.br", "Assunto Teste", "<p>Oi</p>")

        self.assertTrue(result.sent)
        self.assertTrue(bool(result))
        self.assertEqual(result.provider, "brevo")
        self.assertEqual(result.message_id, "<msg-123@brevo>")
        self.assertEqual(captured["url"], email_module.BREVO_API_URL)
        self.assertEqual(captured["headers"]["api-key"], "xkeysib-test-key")
        self.assertEqual(captured["body"]["sender"]["email"], "cpearpe@gmail.com")
        self.assertEqual(captured["body"]["to"], [{"email": "dest@arpe.pe.gov.br"}])
        self.assertEqual(captured["timeout"], email_module.DEFAULT_EMAIL_TIMEOUT_SECONDS)

    def test_send_email_brevo_http_error_respects_raise_on_error(self):
        http_err = HTTPError(
            url=email_module.BREVO_API_URL,
            code=401,
            msg="Unauthorized",
            hdrs=None,
            fp=BytesIO(b'{"message":"Key not found"}'),
        )
        with (
            patch.object(email_module.settings, "brevo_api_key", "bad-key"),
            patch.object(email_module, "urlopen", side_effect=http_err),
        ):
            result = send_email("dest@arpe.pe.gov.br", "Teste", "<p>Oi</p>")
            self.assertFalse(result.sent)
            self.assertFalse(bool(result))
            self.assertIn("Brevo HTTP 401", result.error or "")

        http_err_2 = HTTPError(
            url=email_module.BREVO_API_URL,
            code=401,
            msg="Unauthorized",
            hdrs=None,
            fp=BytesIO(b'{"message":"Key not found"}'),
        )
        with (
            patch.object(email_module.settings, "brevo_api_key", "bad-key"),
            patch.object(email_module, "urlopen", side_effect=http_err_2),
            self.assertRaises(EmailDeliveryError),
        ):
            send_email("dest@arpe.pe.gov.br", "Teste", "<p>Oi</p>", raise_on_error=True)

    def test_send_email_falls_back_to_smtp_when_brevo_not_configured(self):
        fake_server = MagicMock()
        fake_cm = MagicMock()
        fake_cm.__enter__.return_value = fake_server

        with (
            patch.object(email_module.settings, "brevo_api_key", None),
            patch.object(email_module.settings, "smtp_host", "mailpit"),
            patch.object(email_module.settings, "smtp_port", 1025),
            patch.object(email_module.settings, "smtp_tls", False),
            patch.object(email_module.settings, "smtp_user", "mailpit@arpe.local"),
            patch.object(email_module.settings, "smtp_password", ""),
            patch.object(email_module.settings, "smtp_from", "notificacoes@arpe.pe.gov.br"),
            patch.object(email_module.smtplib, "SMTP", return_value=fake_cm) as mock_smtp,
        ):
            result = send_email("admin@arpe.pe.gov.br", "Teste Local", "<p>Local</p>")

        self.assertTrue(result.sent)
        self.assertEqual(result.provider, "smtp")
        mock_smtp.assert_called_once_with(
            "mailpit", 1025, timeout=email_module.DEFAULT_EMAIL_TIMEOUT_SECONDS
        )
        fake_server.sendmail.assert_called_once()

    def test_send_email_returns_none_provider_when_unconfigured(self):
        with (
            patch.object(email_module.settings, "brevo_api_key", None),
            patch.object(email_module.settings, "smtp_host", None),
            patch.object(email_module.settings, "smtp_user", None),
        ):
            result = send_email("dest@arpe.pe.gov.br", "Teste", "<p>Oi</p>")
            self.assertFalse(result.sent)
            self.assertEqual(result.provider, "none")

            with self.assertRaises(EmailDeliveryError):
                send_email("dest@arpe.pe.gov.br", "Teste", "<p>Oi</p>", raise_on_error=True)

    async def test_admin_test_email_route_returns_200_and_maps_delivery_error_to_502(self):
        admin = User(
            id=uuid4(),
            name="Admin ARPE",
            email="admin@arpe.pe.gov.br",
            password_hash="hash",
            role="admin",
            department="CPE",
            is_active=True,
        )

        with patch(
            "app.domain.notifications.router.send_email",
            return_value=EmailDeliveryResult(
                sent=True,
                provider="brevo",
                to_email="luiz@arpe.pe.gov.br",
                message_id="<ok-1@brevo>",
            ),
        ):
            resp = await send_test_email(
                admin_user=admin,
                payload=TestEmailIn(to_email="luiz@arpe.pe.gov.br"),
            )
        self.assertEqual(resp.status, "sent")
        self.assertEqual(resp.provider, "brevo")
        self.assertEqual(resp.to_email, "luiz@arpe.pe.gov.br")
        self.assertEqual(resp.message_id, "<ok-1@brevo>")

        with (
            patch(
                "app.domain.notifications.router.send_email",
                side_effect=EmailDeliveryError("Brevo HTTP 401: Unauthorized"),
            ),
            self.assertRaises(HTTPException) as ctx,
        ):
            await send_test_email(admin_user=admin, payload=None)
        self.assertEqual(ctx.exception.status_code, 502)
        self.assertIn("Brevo HTTP 401", ctx.exception.detail)


if __name__ == "__main__":
    unittest.main()
