"""The providers Diyneco knows. To add one, write its module and list its PLUGIN here."""

from __future__ import annotations

from app.core.config import Settings
from app.core.errors import AppError
from app.payments import sandbox, stitch
from app.payments.base import Plugin

PLUGINS: dict[str, Plugin] = {p.name: p for p in (stitch.PLUGIN, sandbox.PLUGIN)}


def get(name: str) -> Plugin:
    plugin = PLUGINS.get(name)
    if plugin is None:
        raise AppError("NOT_FOUND", "Diyneco does not know this payment provider.")
    return plugin


def allowed(settings: Settings) -> list[Plugin]:
    return [p for p in PLUGINS.values() if not (p.sandbox and settings.app_env == "production")]
