"""HTML for the local interface.

Server-rendered from plain functions: no build step, no node toolchain, nothing
to keep alive. For a single-user page that mostly shows state, a template
engine would be a dependency that earns nothing.

The palette and typography come from the UX direction: an instrument panel
rather than a consumer dashboard, with semantic colour held separate from the
accent so an alert never looks like a button.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from html import escape

STYLE = """
:root{
  --ground:#06090E; --surface:#0E141C; --surface-2:#131C27; --raised:#18232F;
  --rule:#1D2A38; --rule-soft:#152029;
  --ink:#E6EEF6; --dim:#8399AC; --faint:#536676;
  --accent:#4FD8E8; --accent-deep:#1B7C8A; --accent-glow:rgba(79,216,232,.16);
  --ok:#57C486; --warn:#E8AC57; --crit:#EC6A67;
  --mono:ui-monospace,"Cascadia Mono","SF Mono",Menlo,Consolas,monospace;
  --sans:ui-sans-serif,system-ui,"Segoe UI",Inter,Roboto,Helvetica,Arial,sans-serif;
  --radius:10px;
}
*{box-sizing:border-box}
body{margin:0;color:var(--ink);font-family:var(--sans);
  font-size:15px;line-height:1.55;-webkit-font-smoothing:antialiased;
  background:
    radial-gradient(900px 520px at 16% -8%, rgba(79,216,232,.10), transparent 62%),
    radial-gradient(760px 460px at 96% 4%, rgba(120,110,255,.08), transparent 60%),
    var(--ground);
  background-attachment:fixed}
a{color:var(--accent);text-decoration:none}
a:hover{text-decoration:underline}
.layout{display:grid;grid-template-columns:216px 1fr;min-height:100vh}
@media (max-width:760px){.layout{grid-template-columns:1fr}}

nav{border-right:1px solid var(--rule);padding:18px 0;
  background:linear-gradient(180deg,rgba(18,26,36,.92),rgba(8,12,17,.92));
  backdrop-filter:blur(8px)}
nav .brand{padding:0 16px 14px;border-bottom:1px solid var(--rule-soft);margin-bottom:10px}
nav .brand b{font-family:var(--mono);font-size:13px;letter-spacing:.22em;
  background:linear-gradient(90deg,var(--accent),#9ad9ff);
  -webkit-background-clip:text;background-clip:text;color:transparent}
nav .brand span{display:block;font-family:var(--mono);font-size:10px;color:var(--faint);
  letter-spacing:.14em;margin-top:3px}
nav a{display:flex;justify-content:space-between;align-items:center;
  padding:7px 16px;font-size:13px;color:var(--dim);
  border-left:2px solid transparent;transition:color .12s,background .12s}
nav a.on{color:var(--ink);border-left-color:var(--accent);
  background:linear-gradient(90deg,var(--accent-glow),transparent 78%)}
nav a:hover{text-decoration:none;color:var(--ink);background:rgba(255,255,255,.03)}
nav .count{font-family:var(--mono);font-size:10px;color:var(--faint);
  background:rgba(255,255,255,.05);border-radius:999px;padding:1px 6px}
nav .group{font-family:var(--mono);font-size:9px;letter-spacing:.18em;
  text-transform:uppercase;color:var(--faint);margin:16px 0 5px;padding:0 16px}
.live{display:inline-block;width:6px;height:6px;border-radius:50%;
  background:var(--ok);margin-right:6px;vertical-align:middle;
  box-shadow:0 0 0 3px rgba(87,196,134,.16)}

main{padding:26px 28px 64px;max-width:1060px}
header{display:flex;align-items:flex-start;justify-content:space-between;
  gap:20px;margin:0 0 22px;padding-bottom:16px;
  border-bottom:1px solid var(--rule-soft)}
h1{font-size:25px;margin:0 0 5px;font-weight:600;letter-spacing:-.02em}
.sub{color:var(--dim);font-size:13px;margin:0;max-width:62ch}
header .pill{flex:none;margin-top:6px}
.legend{font-family:var(--mono);font-size:10px;letter-spacing:.16em;
  text-transform:uppercase;color:var(--faint);margin:0}
.grid{display:grid;gap:14px;grid-template-columns:repeat(auto-fit,minmax(272px,1fr))}

.inst{border:1px solid var(--rule);border-radius:var(--radius);position:relative;
  overflow:hidden;background:linear-gradient(160deg,var(--surface-2),var(--surface));
  box-shadow:0 1px 0 rgba(255,255,255,.03) inset, 0 12px 28px rgba(0,0,0,.34)}
.inst>.bar{display:flex;justify-content:space-between;align-items:center;
  padding:9px 13px;border-bottom:1px solid var(--rule-soft);
  background:rgba(255,255,255,.015)}
.inst>.body{padding:13px}
.stripe{position:absolute;left:0;top:0;bottom:0;width:2px}
.stripe.ok{background:var(--ok);box-shadow:0 0 14px rgba(87,196,134,.5)}
.stripe.warn{background:var(--warn);box-shadow:0 0 14px rgba(232,172,87,.5)}
.stripe.crit{background:var(--crit);box-shadow:0 0 14px rgba(236,106,103,.55)}
.stripe.idle{background:var(--rule)}

.pill{display:inline-block;font-family:var(--mono);font-size:9.5px;letter-spacing:.1em;
  text-transform:uppercase;padding:3px 7px;border-radius:999px;
  border:1px solid var(--rule);color:var(--dim);background:rgba(255,255,255,.02)}
.pill.ok{color:var(--ok);border-color:#2c5f43;background:rgba(87,196,134,.08)}
.pill.warn{color:var(--warn);border-color:#6b5227;background:rgba(232,172,87,.08)}
.pill.crit{color:var(--crit);border-color:#6b3130;background:rgba(236,106,103,.09)}
.big{font-family:var(--mono);font-variant-numeric:tabular-nums;font-size:27px;
  line-height:1.1;letter-spacing:-.02em}
.kv{display:flex;justify-content:space-between;gap:12px;padding:3px 0;font-size:13px}
.kv .k{color:var(--dim)}
.kv .v{font-family:var(--mono);font-variant-numeric:tabular-nums}

table{width:100%;border-collapse:collapse;font-size:13px}
th{text-align:left;font-family:var(--mono);font-size:10px;letter-spacing:.12em;
  text-transform:uppercase;color:var(--faint);font-weight:400;padding:7px 10px;
  border-bottom:1px solid var(--rule)}
td{padding:8px 10px;border-bottom:1px solid var(--rule-soft)}
tr:last-child td{border-bottom:none}
tbody tr:hover td{background:rgba(255,255,255,.022)}
td.num{font-family:var(--mono);font-variant-numeric:tabular-nums;color:var(--dim);
  white-space:nowrap}

.empty{border:1px dashed var(--rule);border-radius:var(--radius);padding:24px;
  text-align:center;color:var(--dim);font-size:13px}
.empty b{display:block;color:var(--ink);font-size:14px;margin-bottom:4px;font-weight:600}
.empty code{font-family:var(--mono);font-size:12px;color:var(--accent)}

button,input[type=submit]{font-family:var(--sans);font-size:13px;cursor:pointer;
  padding:7px 14px;border-radius:7px;color:var(--ink);
  border:1px solid var(--rule);background:linear-gradient(180deg,var(--raised),var(--surface-2));
  transition:border-color .12s,box-shadow .12s}
button:hover{border-color:var(--accent-deep);box-shadow:0 0 0 3px var(--accent-glow)}

.ask{display:flex;gap:9px;margin:0 0 16px}
.ask input{flex:1;font-family:var(--sans);font-size:14px;padding:11px 14px;
  border-radius:9px;color:var(--ink);border:1px solid var(--rule);
  background:rgba(8,12,18,.7);transition:border-color .12s,box-shadow .12s}
.ask input:focus{outline:none;border-color:var(--accent-deep);
  box-shadow:0 0 0 3px var(--accent-glow)}
.ask input::placeholder{color:var(--faint)}

.turn{border:1px solid var(--rule);border-radius:var(--radius);padding:13px 15px;
  margin:0 0 11px;background:linear-gradient(160deg,var(--surface-2),var(--surface))}
.turn.you{border-color:var(--rule-soft);background:rgba(255,255,255,.022)}
.turn .who{font-family:var(--mono);font-size:9.5px;letter-spacing:.16em;
  text-transform:uppercase;color:var(--faint);margin:0 0 6px}
.turn.it .who{color:var(--accent)}
.turn pre{margin:0;white-space:pre-wrap;word-break:break-word;
  font-family:var(--sans);font-size:14px;line-height:1.55}

footer{margin-top:30px;padding-top:12px;border-top:1px solid var(--rule-soft);
  font-family:var(--mono);font-size:10.5px;color:var(--faint)}
@media (prefers-reduced-motion:reduce){*{transition:none!important}}
"""

# Grouped, because twenty flat links is a database admin panel rather than a
# product. The order is the order of a day: ask it something, see today, then
# the things that only matter weekly.
GROUPS: list[tuple[str, list[tuple[str, str]]]] = [
    (
        "",
        [
            ("/", "Dashboard"),
            ("/ask", "Ask"),
        ],
    ),
    (
        "Today",
        [
            ("/today", "Today"),
            ("/tasks", "Tasks"),
            ("/ranking", "Ranking"),
            ("/schedule", "Schedule"),
        ],
    ),
    (
        "The agent",
        [
            ("/agent", "Approvals"),
            ("/office", "Office"),
            ("/audit", "Audit"),
        ],
    ),
    (
        "The ventures",
        [
            ("/projects", "Projects"),
            ("/content", "Content"),
            ("/revenue", "Revenue"),
            ("/goals", "Goals"),
        ],
    ),
    (
        "Judgement",
        [
            ("/review", "Review"),
            ("/decisions", "Decisions"),
            ("/experiments", "Experiments"),
            ("/memory", "Memory"),
        ],
    ),
    (
        "System",
        [
            ("/notifications", "Notifications"),
            ("/integrations", "Integrations"),
            ("/settings", "Settings"),
        ],
    ),
]

# Flat, for anything that needs to walk every page.
SECTIONS: list[tuple[str, str]] = [item for _, items in GROUPS for item in items]


@dataclass(frozen=True)
class Chrome:
    agent_name: str
    environment: str
    counts: dict[str, int]


def page(chrome: Chrome, path: str, title: str, subtitle: str, body: str) -> str:
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>{escape(title)} &middot; {escape(chrome.agent_name)}</title>"
        f'<style>{STYLE}</style></head><body><div class="layout">'
        f"{_nav(chrome, path)}"
        f"<main><header><div><h1>{escape(title)}</h1>"
        f'<p class="sub">{escape(subtitle)}</p></div>{_status(chrome)}</header>'
        f"{body}"
        f"<footer>{escape(chrome.agent_name)} &middot; {escape(chrome.environment)} "
        "&middot; local only, not reachable from another machine</footer>"
        "</main></div></body></html>"
    )


def _nav(chrome: Chrome, current: str) -> str:
    blocks = []
    for heading, items in GROUPS:
        if heading:
            blocks.append(f'<p class="group">{escape(heading)}</p>')
        for path, label in items:
            count = chrome.counts.get(label.lower())
            badge = f'<span class="count">{count}</span>' if count else ""
            on = " on" if path == current else ""
            blocks.append(f'<a class="item{on}" href="{path}">{escape(label)}{badge}</a>')

    return (
        f'<nav><div class="brand"><b>{escape(chrome.agent_name.upper())}</b>'
        f'<span><i class="live"></i>{escape(chrome.environment)}</span></div>'
        f"{''.join(blocks)}</nav>"
    )


def _status(chrome: Chrome) -> str:
    """Top right, so the state of the thing is visible on every page."""
    pending = chrome.counts.get("approvals", 0)
    if pending:
        return f'<span class="pill warn">{pending} waiting on you</span>'
    return '<span class="pill ok">running</span>'


def instrument(label: str, body: str, *, stripe: str = "idle", pill: str = "") -> str:
    badge = f'<span class="pill {stripe}">{escape(pill)}</span>' if pill else ""
    return (
        f'<div class="inst"><span class="stripe {stripe}"></span>'
        f'<div class="bar"><span class="legend">{escape(label)}</span>{badge}</div>'
        f'<div class="body">{body}</div></div>'
    )


def kv(key: str, value: str) -> str:
    return (
        f'<div class="kv"><span class="k">{escape(key)}</span>'
        f'<span class="v">{escape(value)}</span></div>'
    )


def table(headers: list[str], rows: Iterable[list[str]]) -> str:
    head = "".join(f"<th>{escape(h)}</th>" for h in headers)
    body = "".join(
        "<tr>"
        + "".join(
            f'<td class="num">{escape(cell)}</td>'
            if index and cell and cell[0].isdigit()
            else f"<td>{escape(cell)}</td>"
            for index, cell in enumerate(row)
        )
        + "</tr>"
        for row in rows
    )
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def empty(headline: str, explanation: str, how: str = "") -> str:
    """What a section looks like before it has anything to show.

    Never a zero and never a flat chart: saying nothing is here yet is honest,
    and a fabricated value is not.
    """
    hint = f"<div><code>{escape(how)}</code></div>" if how else ""
    return f'<div class="empty"><b>{escape(headline)}</b>{escape(explanation)}{hint}</div>'
