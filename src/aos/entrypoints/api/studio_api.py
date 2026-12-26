"""Content Studio over HTTP: the catalogue, the video wizard, the made videos and images.

A video is made by the Video Editor (`marketing.make_video`), so the
wizard's job is to turn the owner's choices into a precise brief and put it on the board.
Posting to a public account still goes through the executor's guard; nothing here
publishes by itself. Personal creator material has no place here.
"""

from __future__ import annotations

import json
import logging
import time
import urllib.parse
from pathlib import Path
from typing import TYPE_CHECKING, Any

from fastapi import Depends, FastAPI, HTTPException
from fastapi import Request as HttpRequest
from fastapi.responses import FileResponse, JSONResponse

from aos.adapters.media.ffmpeg_video import NO_MUSIC, music_tracks
from aos.app.marketing.studio import StudioError
from aos.app.marketing.video_style import STYLES, chosen_style, default_style
from aos.app.team.shared import TeamError
from aos.domain.marketing.asset import Asset, AssetKind
from aos.domain.work.project import Division, Project
from aos.entrypoints.api.floor import _asset_action
from aos.entrypoints.api.guard import json_body, local_only, text
from aos.entrypoints.api.overview_pages import ALL, _selection
from aos.entrypoints.service.media_wiring import music_folder
from aos.ports.web import WebError

if TYPE_CHECKING:
    from aos.entrypoints.service.wiring import Runtime

log = logging.getLogger(__name__)

NO_STORE = {"Cache-Control": "no-store"}
SETTLE_EVERY = 60.0  # seconds between read-backs of posts a platform was still processing
ASSET_SCAN = 200
PRODUCTS_SHOWN = 24
MAX_SCENES = 8
MIN_SECONDS, MAX_SECONDS, DEFAULT_SECONDS = 1.0, 15.0, 3.0
MAX_TOTAL_SECONDS = 90.0
"""Reels and Shorts run to 90 seconds."""
VIDEO_EDITOR = "producer"
NO_VOICE = "none"
"""The wizard's voice value for a video without its voiceover."""
AUDIO_TYPES = {
    ".mp3": "audio/mpeg",
    ".wav": "audio/wav",
    ".m4a": "audio/mp4",
    ".mp4": "audio/mp4",
    ".ogg": "audio/ogg",
    ".aac": "audio/aac",
}

BRIEF = (
    "Make one 9:16 video for {brand} with marketing.make_video.\n"
    "brand: {key}\n"
    "product_url: {url}\n"
    "title: {title}\n"
    "style: {style}\n"
    "scenes (pass exactly this JSON as the scenes input): {scenes}\n"
    "voiceover: {voiceover}\n"
    "voice: {voice}\n"
    "music: {music}\n"
    "end_card: {end_card}\n"
    "Concept: {concept}\n\n"
    "When it is made, look at the result and remake it if anything is clipped or off-brand, then "
    "write the caption with marketing.caption. Pass voice and music to marketing.make_video "
    "exactly as given, and leave either out when it says default. Do not publish: it waits for "
    "the owner's approval in the Content Studio."
)


def asset_json(runtime: Runtime, asset: Asset) -> dict[str, Any]:
    brand = runtime.studio.brands.get(asset.brand)
    return {
        "id": asset.id,
        "brand": asset.brand,
        "brand_name": brand.kit.name if brand else asset.brand,
        "kind": asset.kind.value,
        "title": asset.title or asset.product_title or "Untitled",
        "product_title": asset.product_title,
        "product_url": asset.product_url,
        "status": asset.status.value,
        "caption": asset.caption,
        "created_at": asset.created_at.isoformat(),
        "url": f"/media/{asset.path}",
        "published": {p: u.split("|")[0] for p, u in asset.published.items()},
        "errors": dict(asset.errors),
        "notes": list(asset.notes),
        "provider": asset.provider,
        "generator": asset.generator,
    }


def _business_workspaces(runtime: Runtime) -> list[Project]:
    if getattr(runtime, "studio", None) is None:
        return []
    return [
        p
        for p in runtime.projects.all()
        if p.division is Division.BUSINESS and p.brand and p.brand in runtime.studio.brands
    ]


def _empty_studio(selected: str) -> dict[str, Any]:
    return {
        "project": selected,
        "workspaces": [],
        "videos": [],
        "images": [],
        "brands": [],
        "makers": {"animates": False, "higgsfield": "not_set_up"},
    }


def studio_of(runtime: Runtime, asked: str = ALL) -> dict[str, Any]:
    studio = getattr(runtime, "studio", None)
    selected = _selection(runtime, asked)
    if studio is None:
        return _empty_studio(selected)
    business = _business_workspaces(runtime)
    # Only business workspaces own creative: a personal or repo-only project has none to show.
    if selected == ALL:
        brands = {p.brand for p in business}
    else:
        chosen = next((p for p in business if p.key == selected), None)
        brands = {chosen.brand} if chosen else set()
    _settle_posts(studio)
    made = [a for a in studio.assets.recent(ASSET_SCAN) if a.brand in brands]
    return {
        "project": selected,
        "workspaces": [{"key": p.key, "name": p.name, "brand": p.brand} for p in business],
        "videos": [asset_json(runtime, a) for a in made if a.kind is AssetKind.VIDEO],
        "images": [asset_json(runtime, a) for a in made if a.kind is AssetKind.IMAGE],
        "brands": [
            {
                "key": key,
                "name": brand.kit.name,
                "site": brand.kit.site,
                "tagline": brand.kit.tagline,
                "voice": brand.voice,
                "audience": brand.audience,
                "hashtags": list(brand.hashtags),
                "colours": {
                    "primary": brand.kit.primary,
                    "secondary": brand.kit.secondary,
                    "background": brand.kit.background,
                    "ink": brand.kit.ink,
                },
                "has_logo": bool(brand.kit.logo and brand.kit.logo.is_file()),
                "has_end_card": bool(brand.kit.end_card and brand.kit.end_card.is_file()),
                "platforms": studio.platforms_for(key),
            }
            for key, brand in studio.brands.items()
        ],
        "makers": {
            "animates": bool(studio.makers.animator and studio.makers.animator.available),
            "higgsfield": _paid(runtime).status() if _paid(runtime) else "not_set_up",
        },
    }


_last_settle = [0.0]


def _settle_posts(studio: Any) -> None:
    """Read back posts a platform was still processing, at most once a minute."""
    now = time.monotonic()
    if now - _last_settle[0] < SETTLE_EVERY:
        return
    _last_settle[0] = now
    try:
        studio.publishing.reconcile()
    except Exception:  # the page still shows; the daily run settles it too
        log.warning("could not read back in-flight posts", exc_info=True)


def _paid(runtime: Runtime) -> Any:
    """The paid-video service, when the post flow is wired (it is not in some test runtimes)."""
    return getattr(getattr(runtime, "posts", None), "videos", None)


def engine_of(runtime: Runtime, brand: str, url: str, style: str) -> dict[str, Any]:
    """Which engine the wizard's video would use, its cost, and the style it would have."""
    look = chosen_style(style, runtime.studio.product(url), brand)
    paid = _paid(runtime)
    if paid is None:
        return {"engine": "free", "label": "Free edit · ₹0", "usd": 0.0, "style": look}
    found: dict[str, Any] = paid.engine(brand, url, look)
    return found | {"style": look}


def _title_of(url: str) -> str:
    slug = urllib.parse.urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1]
    return " ".join(w.capitalize() for w in slug.replace("_", "-").split("-") if w)


def products_of(runtime: Runtime, brand: str, words: str, offset: int) -> dict[str, Any]:
    kit = runtime.studio.brand(brand).kit  # StudioError for an unknown brand
    urls = runtime.studio.catalogue.product_urls(kit.site)
    wanted = [w for w in words.lower().split() if w]
    found = [u for u in urls if all(w in u.lower() for w in wanted)]
    page = found[max(offset, 0) : max(offset, 0) + PRODUCTS_SHOWN]
    images = _images(runtime, kit.site)
    return {
        "brand": brand,
        "total": len(found),
        "products": [{"url": u, "title": _title_of(u), "image": images.get(u, "")} for u in page],
    }


def _images(runtime: Runtime, site: str) -> dict[str, str]:
    """Product pictures from the sitemap; none when the store lists none or cannot be read."""
    read = getattr(runtime.studio.catalogue, "product_images", None)
    try:
        return dict(read(site)) if read else {}
    except WebError:
        return {}


def _host(name: str | None) -> str:
    lowered = (name or "").lower()
    return lowered.removeprefix("www.")


def _own_product(runtime: Runtime, brand: str, url: str) -> str:
    """The product URL, accepted only when it is a product page on that brand's own site."""
    site = urllib.parse.urlsplit(runtime.studio.brand(brand).kit.site)
    parts = urllib.parse.urlsplit(url.strip())
    # The same shop whatever the case, a leading www. or an explicit port.
    if _host(parts.hostname) != _host(site.hostname) or "/product/" not in parts.path:
        msg = f"That is not a product page on {site.hostname}."
        raise ValueError(msg)
    return url.strip()


def _scenes(body: dict[str, Any]) -> list[dict[str, Any]]:
    raw = body.get("scenes")
    if not isinstance(raw, list) or not raw:
        msg = "Add at least one scene."
        raise ValueError(msg)
    if len(raw) > MAX_SCENES:
        msg = f"Keep it to {MAX_SCENES} scenes or fewer."
        raise ValueError(msg)
    scenes = []
    seconds_of: list[float] = []
    for number, item in enumerate(raw, 1):
        scene = item if isinstance(item, dict) else {}
        caption = str(scene.get("caption") or "").strip()
        if not caption:
            msg = f"Scene {number} needs a caption."
            raise ValueError(msg)
        given = scene.get("seconds")
        try:
            seconds = DEFAULT_SECONDS if given is None or given == "" else float(given)
        except (TypeError, ValueError) as bad:
            msg = f"Scene {number}: seconds must be a number."
            raise ValueError(msg) from bad
        if not MIN_SECONDS <= seconds <= MAX_SECONDS:
            msg = f"Scene {number}: between {MIN_SECONDS:g} and {MAX_SECONDS:g} seconds."
            raise ValueError(msg)
        seconds_of.append(seconds)
        scenes.append(
            {
                "caption": caption[:120],
                "seconds": seconds,
                "prompt": str(scene.get("prompt") or "").strip()[:300],
            }
        )
    total = sum(seconds_of)
    if total > MAX_TOTAL_SECONDS:
        msg = f"The scenes add up to {total:g} seconds; keep it to {MAX_TOTAL_SECONDS:g} or less."
        raise ValueError(msg)
    return scenes


def _workspace_for(runtime: Runtime, body: dict[str, Any]) -> Project:
    key = text(body, "project").strip().lower()
    found = runtime.projects.get(key) if key else None
    if found is None:
        msg = "Choose the workspace this video is for."
        raise ValueError(msg)
    if found.division is not Division.BUSINESS or found.brand not in runtime.studio.brands:
        msg = (
            f"{found.name} is not a business workspace with a brand. "
            "Personal channel material is handled by the Chief of Staff in the Personal Creator Studio."
        )
        raise ValueError(msg)
    asked = text(body, "brand").strip().lower()
    if asked and asked != found.brand:
        msg = f"{asked} does not belong to {found.name}."
        raise ValueError(msg)
    return found


def create_video(runtime: Runtime, body: dict[str, Any]) -> tuple[dict[str, Any], int]:
    team = getattr(runtime, "team", None)
    if team is None or getattr(runtime, "studio", None) is None:
        return {"ok": False, "message": "The studio and the team are not running."}, 503
    try:
        workspace = _workspace_for(runtime, body)
        url = _own_product(runtime, workspace.brand, text(body, "product_url"))
        scenes = _scenes(body)
    except (ValueError, StudioError) as refusal:
        return {"ok": False, "message": str(refusal)}, 400
    title = text(body, "title").strip()[:120] or _title_of(url)
    style = text(body, "style").strip().lower()
    voice = text(body, "voice").strip()[:120]
    voiceover = "" if voice == NO_VOICE else text(body, "voiceover").strip()[:1500]
    music = text(body, "music").strip()[:200]
    music = NO_MUSIC if music.lower() == NO_MUSIC else music or "default"
    brief = BRIEF.format(
        brand=workspace.name,
        key=workspace.brand,
        url=url,
        title=title,
        style=style if style in STYLES else "chosen from the product",
        scenes=json.dumps(scenes, ensure_ascii=False),
        voiceover=voiceover or "none (silent)",
        voice=voice if voiceover and voice else "default",
        music=music,
        end_card=text(body, "end_card").strip()[:120] or "none",
        concept=text(body, "concept").strip()[:1000] or "none given",
    )
    try:
        job = team.assign(
            VIDEO_EDITOR, brief, title=f"Video: {title}", origin="local-ui", project=workspace.key
        )
    except TeamError as refusal:
        return {"ok": False, "message": str(refusal)}, 400
    return {
        "ok": True,
        "job": job.id,
        "message": f"Video brief sent to the Video Editor: {title}",
    }, 200


def _music(runtime: Runtime) -> list[Path]:
    settings = getattr(runtime, "settings", None)
    return music_tracks(music_folder(settings)) if settings is not None else []


def register_studio_api(app: FastAPI, runtime: Runtime) -> None:
    guard = [Depends(local_only(runtime))]

    @app.get("/api/studio")
    def studio(project: str = ALL) -> JSONResponse:
        return JSONResponse(studio_of(runtime, project), headers=NO_STORE)

    def running() -> None:
        if getattr(runtime, "studio", None) is None:
            raise HTTPException(503, "the studio is not running")

    @app.get("/api/studio/products")
    def products(brand: str, q: str = "", offset: int = 0) -> JSONResponse:
        running()
        try:
            return JSONResponse(products_of(runtime, brand, q, offset), headers=NO_STORE)
        except StudioError as refusal:
            raise HTTPException(404, str(refusal)) from refusal
        except WebError as down:
            return JSONResponse(
                {"ok": False, "message": f"The store could not be read: {down}"}, status_code=502
            )

    @app.get("/api/studio/product")
    def product(brand: str, url: str) -> JSONResponse:
        running()
        try:
            found = runtime.studio.product(_own_product(runtime, brand, url))
        except (ValueError, StudioError) as refusal:
            return JSONResponse({"ok": False, "message": str(refusal)}, status_code=400)
        except WebError as down:
            return JSONResponse(
                {"ok": False, "message": f"The product could not be read: {down}"}, status_code=502
            )
        return JSONResponse(
            {
                "url": found.url,
                "title": found.title,
                "price": found.price,
                "category": found.category,
                "description": found.description[:400],
                "images": list(found.images[:4]),
                "style": default_style(found, brand),
            },
            headers=NO_STORE,
        )

    @app.get("/api/studio/engine")
    def engine(brand: str, url: str, style: str = "") -> JSONResponse:
        running()
        try:
            found = engine_of(runtime, brand, _own_product(runtime, brand, url), style)
        except (ValueError, StudioError) as refusal:
            return JSONResponse({"ok": False, "message": str(refusal)}, status_code=400)
        except WebError as down:
            return JSONResponse({"ok": False, "message": f"{down}"}, status_code=502)
        return JSONResponse(found, headers=NO_STORE)

    @app.post("/api/studio/higgsfield/topped-up", dependencies=guard)
    def topped_up() -> JSONResponse:
        paid = _paid(runtime)
        if paid is None:
            return JSONResponse(
                {"ok": False, "message": "Paid video is not wired."}, status_code=503
            )
        return JSONResponse(
            {"ok": True, "message": paid.handle("higgsfield topped up", "local-ui")}
        )

    @app.get("/api/studio/music")
    def music() -> JSONResponse:
        """The tracks in the music library, by file name."""
        return JSONResponse({"tracks": [t.name for t in _music(runtime)]}, headers=NO_STORE)

    @app.get("/api/studio/music/{name}")
    def track(name: str) -> FileResponse:
        """One track from the library: only a file directly inside the folder, by its exact name."""
        found = [t for t in _music(runtime) if t.name == name]
        if not found:
            raise HTTPException(404, "no such track in the music library")
        kind = AUDIO_TYPES.get(found[0].suffix.lower(), "application/octet-stream")
        return FileResponse(found[0], media_type=kind, headers=NO_STORE)

    @app.post("/api/studio/videos", dependencies=guard)
    async def videos(http: HttpRequest) -> JSONResponse:
        body, status = create_video(runtime, await json_body(http))
        return JSONResponse(body, status_code=status)

    @app.post("/api/studio/assets/{asset_id}/{verb}", dependencies=guard)
    def act(asset_id: str, verb: str) -> JSONResponse:
        if verb not in {"reject", "publish", "delete"}:
            raise HTTPException(404)
        running()
        try:
            if verb == "delete":
                gone = runtime.studio.delete(asset_id)
                said = f'Deleted "{gone.title or gone.id}".'
                return JSONResponse({"ok": True, "message": said})
            return JSONResponse(_asset_action(runtime, asset_id, verb))
        except StudioError as refusal:
            return JSONResponse({"ok": False, "message": str(refusal)}, status_code=404)
