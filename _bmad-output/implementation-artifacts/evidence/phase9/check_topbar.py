# ruff: noqa: E501, T201 - an evidence script: page scripts are long, the report is printed
"""Screenshot every main page at the three window sizes and report top bar faults.

Usage: python check_topbar.py http://127.0.0.1:PORT OUT_DIR [WIDTH ...]
Point it at a dev service (never the live one). The page is told it is in the app window.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Callable
from pathlib import Path

from playwright.sync_api import Page, Route, sync_playwright

BASE, OUT = sys.argv[1].rstrip("/"), Path(sys.argv[2])
SIZES = tuple(
    s
    for s in ((1600, 960), (1366, 768), (1920, 1080))
    if not sys.argv[3:] or str(s[0]) in sys.argv[3:]
)
PAGES = {
    "command-center": "/",
    "office": "/office",
    "workspaces": "/workspaces",
    "workspace-ghumr": "/w/ghumr",
    "projects": "/projects",
    "team": "/team",
    "tasks": "/tasks",
    "social": "/social",
    "chiku": "/chiku",
    "creator": "/creator",
    "content": "/content",
    "calendar": "/calendar",
    "dev": "/dev",
    "desktop": "/desktop",
    "reports": "/reports",
    "activity": "/activity",
    "ai": "/ai",
    "alarms": "/alarms",
    "automations": "/automations",
    "notifications": "/notifications",
    "approvals": "/approvals",
    "settings": "/settings",
    "settings-general": "/settings?section=general",
    "settings-voice": "/settings?section=voice",
    "settings-mona": "/settings?section=companion",
    "settings-people": "/settings?section=people",
    "settings-devices": "/settings?section=devices",
}
# The widest words every chip can show at once.
WORST = {
    "**/api/system/role": {
        "role": "checking",
        "setting": "auto",
        "computer": "a-rather-long-computer-name",
    },
    "**/api/system/power": {"state": "pausing", "since": None, "running": 12},
    "**/api/voice/live": {
        "state": "error",
        "phase": "idle",
        "muted": False,
        "mic_ok": False,
        "enabled": True,
        "text": "no microphone found",
    },
    "**/api/computer/indicator": {
        "enabled": True,
        "held": "",
        "running": [{"tool": "media.play", "target": "songs", "source": "app", "seconds": 3}],
    },
    "**/api/machine": {"cpu": 100, "memory": 100, "disk": 100},
}

CHECK = """() => {
  const bar = document.querySelector('[data-testid=topbar]');
  if (!bar) return {bar: ['no top bar'], scroll: 0, text: []};
  const seen = (e) => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  const name = (e) => e.dataset.testid || e.getAttribute('aria-label') || (e.textContent || e.tagName).trim().slice(0, 30);
  const faults = [];
  const groups = [[...bar.children], [...(bar.querySelector('[data-testid=status-group]')?.children || [])]];
  for (const items of groups) {
    const shown = items.filter(seen);
    for (let i = 0; i < shown.length; i++) for (let j = i + 1; j < shown.length; j++) {
      const a = shown[i].getBoundingClientRect(), b = shown[j].getBoundingClientRect();
      if (a.right > b.left + 0.5 && b.right > a.left + 0.5 && a.bottom > b.top + 0.5 && b.bottom > a.top + 0.5)
        faults.push(`overlap: ${name(shown[i])} / ${name(shown[j])}`);
    }
  }
  const outer = bar.getBoundingClientRect();
  for (const e of bar.querySelectorAll('*')) {
    if (!seen(e) || e.closest('[role=status],[role=menu],[role=dialog],option') || e.closest('.absolute')) continue;
    const r = e.getBoundingClientRect();
    if (r.right > outer.right + 0.5 || r.bottom > outer.bottom + 0.5 || r.top < outer.top - 0.5) faults.push(`outside the bar: ${name(e)}`);
    // A badge hung on a corner is meant to stick out; text that does not fit is a fault.
    const hung = [...e.children].some((c) => getComputedStyle(c).position === 'absolute');
    if (!(e instanceof SVGElement) && !hung && e.clientWidth && e.scrollWidth > e.clientWidth + 1) faults.push(`clipped: ${name(e)}`);
    if (e.tagName === 'SELECT') {
      const c = document.createElement('canvas').getContext('2d'); c.font = getComputedStyle(e).font;
      const s = getComputedStyle(e);
      // 20px is the arrow the window draws inside the box.
      if (c.measureText(e.options[e.selectedIndex].text).width + parseFloat(s.paddingLeft) + parseFloat(s.paddingRight) + 24 > e.clientWidth) faults.push('clipped: workspace picker text');
    }
  }
  const root = document.documentElement;
  return {bar: faults, scroll: Math.max(0, root.scrollWidth - root.clientWidth), nan: /\\bNaN\\b|\\bundefined\\b/.test(document.body.innerText),
          failed: /Something went wrong|There is nothing at this address|could not be shown/i.test(document.body.innerText)};
}"""


def answering(body: object) -> Callable[[Route], None]:
    return lambda route: route.fulfill(json=body)


def look(page: Page, label: str, path: str, results: dict[str, object]) -> None:
    page.goto(BASE + path)
    page.wait_for_selector("[data-testid=topbar]")
    page.wait_for_timeout(1300)
    found = page.evaluate(CHECK)
    results[label] = found
    page.screenshot(path=str(OUT / f"{label}.png"))


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    results: dict[str, object] = {}
    errors: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome")
        for width, height in SIZES:
            for worst in (False, True):
                context = browser.new_context(viewport={"width": width, "height": height})
                context.add_init_script("window.pywebview = {api: {}};")
                page = context.new_page()
                page.on("pageerror", lambda e: errors.append(str(e)))
                if worst:
                    for url, body in WORST.items():
                        page.route(url, answering(body))
                    for name in ("command-center", "creator", "desktop", "reports", "social"):
                        look(page, f"{width}x{height}-worst-{name}", PAGES[name], results)
                else:
                    for name, path in PAGES.items():
                        look(page, f"{width}x{height}-{name}", path, results)
                    page.goto(BASE + "/desktop")
                    page.wait_for_selector("[data-testid=power-switch]")
                    for popup, testid in (
                        ("mic", "hands-free"),
                        ("system", "power-switch"),
                        ("owner", "owner-menu"),
                    ):
                        page.click(f"[data-testid={testid}]")
                        page.wait_for_timeout(300)
                        page.screenshot(path=str(OUT / f"{width}x{height}-menu-{popup}.png"))
                        page.keyboard.press("Escape")
                        page.mouse.click(width // 2, height // 2)
                context.close()
        browser.close()
    (OUT / "results.json").write_text(json.dumps(results, indent=1), encoding="utf-8")
    for width, height in SIZES:
        mine = {k: v for k, v in results.items() if k.startswith(f"{width}x{height}-")}
        bad = {
            k: v
            for k, v in mine.items()
            if v["bar"] or v["scroll"] or v.get("nan") or v.get("failed")
        }  # type: ignore[index]
        print(f"{width}x{height}: {len(mine)} page states checked, {len(bad)} with faults")
        for key, value in bad.items():
            print("  ", key, value)
    print("page errors:", sorted(set(errors)) or "none")


main()
