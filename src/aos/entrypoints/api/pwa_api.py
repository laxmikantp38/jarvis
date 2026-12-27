"""The installable-app manifest, so the interface opens as its own desktop window.

Served by the API rather than as a file because the app's name is configuration
(assistant-names.toml).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from aos.common.company import company

if TYPE_CHECKING:
    from aos.entrypoints.service.wiring import Runtime

ICONS = "/assets/studio/app"


def manifest(name: str, company_name: str = "") -> dict[str, object]:
    return {
        "name": name,
        "short_name": name,
        "description": f"{company_name or 'Your AI company'}, at work for you.",
        "start_url": "/",
        "scope": "/",
        "display": "standalone",
        "background_color": "#050e1c",
        "theme_color": "#0b1a2e",
        "icons": [
            {"src": f"{ICONS}-192.png", "sizes": "192x192", "type": "image/png"},
            {"src": f"{ICONS}-512.png", "sizes": "512x512", "type": "image/png"},
            {
                "src": f"{ICONS}-512.png",
                "sizes": "512x512",
                "type": "image/png",
                "purpose": "maskable",
            },
        ],
    }


def register_pwa(app: FastAPI, runtime: Runtime) -> None:
    @app.get("/manifest.webmanifest")
    def app_manifest() -> JSONResponse:
        return JSONResponse(
            manifest(runtime.settings.agent_name.upper(), company().name),
            media_type="application/manifest+json",
            headers={"Cache-Control": "no-cache"},
        )
