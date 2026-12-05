# Impact analysis: multi-workspace addendum (2026-11-28)

Source: the owner's "PRD addendum — multi-workspace management & test changes". This is an extension of
AUDIT-AND-PLAN.md, not a rebuild.

## What already exists and is reused

| Addendum need | Already built | Gap |
|---|---|---|
| Workspaces with own memory | Project workspaces (spec 6): GHUMR + GHUMR Bazaar with site/repo/brand, separate project memory, scope rule, workspace pages/API | Railzy and Explore The Unmapped are plain projects (`railzy`, `content` "Explore The Unmapped") without workspace fields |
| Tasks tied to a workspace | Durable jobs carry `project`; children inherit it; cross-project delegation refused | Intake does not infer the workspace from a command; no "ask when ambiguous" |
| Railzy dev + QA | Repo `railzy` configured (`D:/projects/railzy`, Next.js + Prisma: train-travel decision assistant); developer has repo tools | QA can only run package.json scripts (Railzy has `test`, `typecheck`, `lint`) - usable today |
| Social accounts per brand | Meta (FB + IG) and YouTube adapters keyed by brand; brands `ghumr`, `bazaar` in config; none connected | No account registry per workspace; no Explore The Unmapped brand; no destination check before publishing |
| Workspace selector | New UI top bar has a project selector (workspaces only: GHUMR, Bazaar) | Needs Railzy, Explore The Unmapped and "All Workspaces" |
| Reels / vlog data | Reel calendar, footage reserve, content pipeline tables (content_item/copy/performance) for the personal channel | Not yet in the new UI; not linked to the Explore The Unmapped workspace |
| Calendar | Marketing plans (empty), reel calendar, triggers | No unified calendar yet (Phase 4 section) |
| Telegram workspace labels | Telegram channel, events carry `project` | Messages do not prefix the workspace |
| Four employees | Jarvis + Dev (developer), Ananya (QA), Meera (social media manager), Zoya (UGC video creator) | Addendum's four: Developer, QA, **Business** Social Media Manager, **Personal Creator / Vlogging Manager** |

## Changes, in build order

1. **Workspaces (data):** add `railzy` (https://railzy.in, repo `railzy`) and turn `content` into **Explore The
   Unmapped** (`etu`, personal) as workspaces; add a workspace `division` (`business` | `personal`); add a social
   account registry per workspace (platform, handle/URL, connected yes/no, credential key name) seeded with the
   GHUMR and Explore The Unmapped accounts from the addendum. No data deleted; additive migration.
2. **Isolation:** memory, assets, campaigns, publishing permissions and credentials keyed by workspace; a
   publish is refused unless the destination account belongs to the job's workspace and the employee's
   division; business credentials can never resolve for personal accounts and vice versa; personal workspace
   data hidden from business employees unless the owner authorises it.
3. **Team roles:** Developer (GHUMR, Bazaar, Railzy), QA (all three sites), Business Social Media Manager
   (GHUMR, Bazaar, Railzy marketing; also business UGC videos), Personal Creator / Vlogging Manager (Explore The
   Unmapped only). Roles carry the divisions/workspaces they may work in.
4. **Command understanding:** intake detects the workspace from the text ("GHUMR", "Bazaar", "Railzy",
   "Explore The Unmapped"/"my vlog") and sets it on the job; ambiguous → the assistant asks first. Same for voice
   and Telegram; Telegram and voice replies name the workspace ("GHUMR: ...").
5. **UI:** workspace selector (All Workspaces + four); new nav: Workspace Overview, GHUMR, GHUMR Bazaar,
   Railzy, Explore The Unmapped, Business Social Media, Personal Creator Studio (keeping the 13 sections); each
   workspace page: overview, activity, tasks, files, analytics, settings; unified calendar with workspace
   filters; per-workspace and consolidated reports - real data only.
6. **Test report:** the addendum's 14 checks run against the live service with no real publishing (dry-run /
   sandbox destinations); results recorded as Passed / Failed / Pending.

## Risks

- Publishing needs real tokens (Meta page tokens, YouTube OAuth) per account; until stored, accounts show "not
  connected" and publishing stays off. Tests use a dry-run publisher, never real accounts.
- Channel analytics (views, subscribers) need the same tokens; until then reports say "not connected" rather
  than invent numbers.
- Railzy website health checks are HTTP checks of https://railzy.in plus the repo's own scripts.
