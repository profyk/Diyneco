# ruff: noqa: E501  (inline-styled HTML reads better unwrapped)
"""Branded HTML for every email (D107).

Each message keeps its plain-text body (the source of truth, readable everywhere and used for
the text part); this module wraps it in a responsive, table-based layout with inline styles,
which is what email clients render reliably. Text is escaped, links become buttons or links,
and paragraphs follow the blank lines of the text. A message about a stay carries the
property's name (and logo when it has a public one) above Diyneco's mark, so the guest sees
who supplies the stay.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass

NAVY = "#0b2350"
TEAL = "#1fa9a1"
INK = "#0b1f3f"
MUTED = "#5a6a82"
BG = "#f3f6fa"
URL = re.compile(r"https?://[^\s<>\"']+")
CODE = re.compile(r"\b(\d{6})\b")


@dataclass(frozen=True)
class Brand:
    name: str = "Diyneco"
    logo_url: str | None = None
    tagline: str = "Discover. Book. Stay. Experience."


DIYNECO = Brand()


def _linkify(escaped: str) -> str:
    def link(m: re.Match[str]) -> str:
        url = m.group(0)
        return f'<a href="{url}" style="color:{TEAL};word-break:break-all">{url}</a>'

    return URL.sub(link, escaped)


def _paragraphs(body: str) -> str:
    out = []
    for block in re.split(r"\n\s*\n", body.strip()):
        lines = [html.escape(line) for line in block.split("\n")]
        text = "<br>".join(lines)
        code = CODE.fullmatch(block.strip().split()[-1]) if block.strip() else None
        if code and len(block.strip()) < 40 and "code" in block.lower():
            # "Your code is 123456": show the code large and easy to copy.
            label = html.escape(block.strip()[: -len(code.group(1))].strip())
            out.append(
                f'<p style="margin:0 0 6px;color:{MUTED};font-size:14px">{label}</p>'
                f'<p style="margin:0 0 18px;font-size:30px;letter-spacing:6px;font-weight:700;color:{NAVY};'
                f'font-family:Consolas,Menlo,monospace">{code.group(1)}</p>'
            )
            continue
        out.append(f'<p style="margin:0 0 16px;line-height:1.55">{_linkify(text)}</p>')
    return "\n".join(out)


def render_email(
    subject: str,
    body: str,
    *,
    brand: Brand = DIYNECO,
    action: tuple[str, str] | None = None,
    footer_note: str | None = None,
) -> str:
    """The HTML part for a message whose plain text is `body`."""
    title = html.escape(subject)
    if brand.logo_url:
        header = (
            f'<img src="{html.escape(brand.logo_url)}" alt="{html.escape(brand.name)}" height="40" '
            'style="display:block;height:40px;max-width:200px;border:0">'
        )
    else:
        header = (
            f'<span style="font-family:Segoe UI,Arial,sans-serif;font-size:22px;font-weight:700;color:#ffffff">'
            f"{html.escape(brand.name)}</span>"
        )
    supplier = (
        ""
        if brand.name == DIYNECO.name
        else '<p style="margin:6px 0 0;color:#c9d6ea;font-size:12px">Booked through Diyneco</p>'
    )
    button = ""
    if action:
        label, url = action
        button = (
            '<table role="presentation" cellpadding="0" cellspacing="0" style="margin:8px 0 20px"><tr>'
            f'<td style="background:{TEAL};border-radius:8px"><a href="{html.escape(url)}" '
            'style="display:inline-block;padding:12px 22px;color:#ffffff;text-decoration:none;font-weight:600">'
            f"{html.escape(label)}</a></td></tr></table>"
        )
    note = f'<p style="margin:0 0 8px">{html.escape(footer_note)}</p>' if footer_note else ""
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light"><title>{title}</title></head>
<body style="margin:0;padding:0;background:{BG};color:{INK};font-family:Segoe UI,Helvetica,Arial,sans-serif;font-size:15px">
<span style="display:none;max-height:0;overflow:hidden">{title}</span>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:{BG}"><tr><td align="center" style="padding:24px 12px">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:600px;background:#ffffff;border-radius:14px;overflow:hidden">
<tr><td style="background:{NAVY};padding:22px 28px;border-bottom:3px solid {TEAL}">{header}{supplier}</td></tr>
<tr><td style="padding:28px">
<h1 style="margin:0 0 18px;font-size:20px;line-height:1.3;color:{NAVY}">{title}</h1>
{_paragraphs(body)}
{button}
</td></tr>
<tr><td style="padding:18px 28px;background:#f7f9fc;color:{MUTED};font-size:12px;line-height:1.5">
{note}<p style="margin:0">Diyneco &middot; {html.escape(DIYNECO.tagline)}</p>
<p style="margin:4px 0 0">This is a service email about your account or booking. Diyneco will never ask for your
password, PIN or a code by email or phone.</p>
</td></tr></table></td></tr></table></body></html>"""
