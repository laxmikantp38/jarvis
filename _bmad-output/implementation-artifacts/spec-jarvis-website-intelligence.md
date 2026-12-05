---
title: 'Jarvis: the CTO audits a live store site and recommends improvements with evidence, benefit, risk and effort'
type: 'feature'
created: '2026-12-05'
status: 'done'
baseline_commit: '1a3a235ca5df25e7bda421449ca956cb3e4eb621'
route: 'dispatch'
review_loop_iteration: 0
context:
  - 'D:\projects\jarvis\_bmad-output\planning-artifacts\prds\prd-jarvis-intelligence-platform-2026-12-05.md'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** PRD §11 asks for website intelligence: homepage, navigation, listings, product pages, mobile, performance, SEO, categorisation, search, conversion journey, image quality and technical errors. The CTO should recommend placements, featured products, category and product-page improvements, technical fixes and SEO opportunities, each with evidence, expected benefit, risk and effort. Production changes need the owner's approval.

Today the CTO has only `web.fetch` (readable text of one page) and the repos. There are no checks for SEO tags, speed, broken links, mobile readiness or images, and no recommendation format. The businesses are GHUMR (ghumr.in), GHUMR Bazaar (bazaar.ghumr.in) and Railzy (railzy.in) (PRD §10).

**Approach:** Two read-only tools for the CTO, plus a report format.
1. **`site.audit(url, pages=10)`** crawls politely from the homepage: same host only, up to N pages (homepage, nav links, a few category and product pages), 1 request per second, honouring robots.txt. For each page it records:
   - HTTP status, redirect chain, response time and HTML size;
   - title (length), meta description (length), canonical, robots meta, h1 count, Open Graph and Twitter tags, JSON-LD types (Product, BreadcrumbList, Organization), hreflang;
   - viewport meta;
   - images: count, how many lack alt, how many lack width/height, heavy images over 300 KB by a HEAD request on up to 10 per page, and next-gen formats;
   - links: internal and external counts, and broken internal links (HEAD on up to 30 per audit);
   - mixed content; render-blocking script count in head; obvious console-error signs are skipped (no browser).
   - It also checks sitemap.xml and robots.txt presence.

   The result is a compact JSON summary plus a per-page table, saved under the workspace (`data/live/sites/<workspace>/<date>.json`), so trends can be compared later.
2. **`site.compare(workspace)`** compares the latest two audits of a workspace (what got better or worse).
3. **Recommendation format.** The CTO's report lists findings as rows: area (SEO / speed / mobile / images / links / structure / conversion), page, evidence (the measured value), recommendation, expected benefit, risk, effort (S/M/L), and priority. The top 5 come first.
   - Product placement and featured-product advice uses the catalogue tools the team already has (`marketing.products`), so it rests on real products, not guesses.
   - Any change to production code goes through the CTO → QA → approval flow, as today.

Owner decisions (2026-12-05): continuous run pre-approved; light on resources.

## Boundaries & Constraints

**Always:**
- **Polite and read-only:** GET and HEAD only, a clear User-Agent, 1 request per second, robots.txt honoured, a hard cap of 60 requests per audit and 3 minutes. Same host only (subdomains count as separate sites).
- **No headless browser.** Pure HTTP and HTML parsing with the existing tools (BeautifulSoup is fine if already a dependency, else the stdlib `html.parser`). Light on this PC.
- **Workspace isolation:** an audit is saved under its workspace. The CTO may audit any business workspace he works in (`may_work`), never ETU personal content. The workspace comes from the URL host map (ghumr.in → ghumr, bazaar.ghumr.in → bazaar, railzy.in → railzy) or the job's project.
- **Tool shape:** tools return `status=done|failed` plus facts. "done" only means the audit ran. Findings are measured values, never guesses. Unknown values are reported as unknown.
- **Prompt:** the CTO's brief gets one sentence about the two tools and the recommendation format. The `work` text otherwise stays word for word, keeping the persona tests passing.

**Never:**
- No writes to any site, no form submissions, no logins. No change to approvals.
- No git commits. Never write the assistant's name in source.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Audit | site.audit https://ghumr.in pages=10 | Up to 10 pages measured; summary and table saved under ghumr | — |
| Missing tags | a product page without meta description or Product JSON-LD | Listed in findings with page and evidence | — |
| Broken link | an internal link returns 404 | Listed as broken with the source page | — |
| Heavy images | 3 images over 300 KB | Listed with sizes | — |
| robots disallow | path disallowed | Skipped and noted | — |
| Slow/unreachable | homepage timeout | status=failed with the reason | No partial claims |
| Compare | two audits exist | Better and worse per metric | One audit: "nothing to compare yet" |
| Isolation | Zoya or Meera try site.audit | Not in their tools (CTO only, plus the chief) | — |
| Report | owner asks Dev "how can we improve ghumr.in?" | Dev runs the audit and replies with the top 5 recommendations (evidence, benefit, risk, effort) | — |

</frozen-after-approval>

## Code Map

- New `src/aos/adapters/web/site_audit.py`: the crawler and the measurements (pure parsing functions, testable on saved HTML).
- New `src/aos/app/execution/site_tools.py` (or next to `web_tools.py`): `SiteAudit` and `SiteCompare` tools. Register them in the tool catalogue (`app/execution/catalogue.py`, with descriptions and inputs) and the wiring.
- `src/aos/domain/team/members.py`: add `site.` to the engineer's and chief's tools. Add one sentence to the CTO's brief outside the protected work text if possible. Check `tests/unit/test_team_personas.py` (work strings must stay).
- Storage: JSON files under `data/<env>/sites/<workspace>/`. Use the settings data dir as other stores do.
- Tests: parsing on fixture HTML (tags, images, links, JSON-LD), the robots handling, the request cap, the workspace mapping and isolation, compare, and the tool output shape. Use no real network: a fake fetcher.

## Tasks & Acceptance

**Execution:**
- [ ] site_audit adapter (crawl and measure) and its tests.
- [ ] site tools, catalogue entries, member tools, the brief sentence.
- [ ] compare.
- [ ] tests; full pytest, ruff and mypy.
- [ ] Live: I (the orchestrator) ask Dev to audit ghumr.in. Do not run live audits yourself.

**Acceptance Criteria:**
- Given "Dev, audit ghumr.in and tell me the top fixes", then Dev's reply lists at least 5 findings with measured evidence, benefit, risk and effort, and the audit file is saved under the ghumr workspace.
- Given a second audit later, then `site.compare ghumr` reports what changed.

## Implementation Notes

## Spec Change Log

## Review Triage Log

## Verification

**Commands:**
- `.venv\Scripts\python.exe -m pytest -q`: expected all pass
- `.venv\Scripts\python.exe -m ruff check src tests` and `-m mypy src`: expected clean
- 2026-12-06: live from the 01:05 restart (full gate green). Live audit by Dev still to try.
