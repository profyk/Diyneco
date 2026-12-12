"""Branded email HTML and the Resend provider (D107)."""

from __future__ import annotations

import json

import httpx
import pytest

from app.notifications.branding import Brand, render_email
from app.notifications.email import EmailMessage, ResendEmailProvider, build_email_provider


def test_html_escapes_text_links_urls_and_shows_codes_large():
    html = render_email(
        "123456 is your Diyneco code",
        "Hello <script>alert(1)</script>\n\nYour code is 123456\n\nSee https://diyneco.com/x?a=1",
        brand=Brand(name="Seaview Lodge"),
        action=("Open booking", "https://diyneco.com/b/1"),
    )
    assert "<script>" not in html and "&lt;script&gt;" in html
    assert 'href="https://diyneco.com/x?a=1"' in html
    assert "letter-spacing:6px" in html and ">123456<" in html
    assert "Seaview Lodge" in html and "Booked through Diyneco" in html
    assert "Open booking" in html


async def test_resend_sends_text_html_attachments_and_an_idempotency_key():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["auth"] = request.headers["authorization"]
        seen["key"] = request.headers.get("idempotency-key")
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"id": "re_123"})

    provider = ResendEmailProvider(
        api_key="re_test", client=httpx.AsyncClient(transport=httpx.MockTransport(handler))
    )
    msg = EmailMessage(
        to="a@example.com",
        subject="Hi",
        body="Plain",
        template="t",
        sender="Diyneco <no-reply@diyneco.com>",
        attachments=(("bill.pdf", b"%PDF-1", "application/pdf"),),
        html="<p>Hi</p>",
        idempotency_key="n-1",
    )
    assert await provider.send(msg) == "re_123"
    assert seen["auth"] == "Bearer re_test" and seen["key"] == "n-1"
    assert seen["body"]["to"] == ["a@example.com"] and seen["body"]["html"] == "<p>Hi</p>"
    assert seen["body"]["attachments"][0]["filename"] == "bill.pdf"


async def test_resend_failures_raise_without_the_key():
    provider = ResendEmailProvider(
        api_key="re_secret",
        client=httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(422))),
    )
    with pytest.raises(RuntimeError) as err:
        await provider.send(EmailMessage(to="a@b.co", subject="s", body="b", template="t", sender="x@y.z"))
    assert "re_secret" not in str(err.value)


def test_resend_needs_its_key():
    assert isinstance(build_email_provider("resend", smtp_url=None, key="k", echo=False), ResendEmailProvider)
    with pytest.raises(RuntimeError):
        build_email_provider("resend", smtp_url=None, key=None, echo=False)
