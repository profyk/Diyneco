"""QR codes as images a web page can show."""

from __future__ import annotations

import base64
import io

import segno


def qr_svg(url: str) -> str:
    """A data URI for an <img>, dark on white so every phone camera reads it in any theme."""
    out = io.BytesIO()
    segno.make(url, error="m").save(out, kind="svg", scale=6, border=2, dark="#0B2350", light="#FFFFFF")
    return "data:image/svg+xml;base64," + base64.b64encode(out.getvalue()).decode()
