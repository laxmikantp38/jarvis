# Workspaces

A workspace is a project with a **division** (`business` or `personal`). Workspaces keep each venture's
work, memory, files and social accounts apart. They are seeded once at start from
`src/aos/app/work/projects.py` (`default_projects()`) and never overwritten, so edits stay. The rules live in
`src/aos/domain/team/members.py` (`may_work_in`), `src/aos/app/team/file_scope.py`,
`src/aos/app/marketing/destinations.py` (`PublishGuard`) and the memory tools.

## The five workspaces

| Key | Name | Division | Site | Repo key | Brand key |
|---|---|---|---|---|---|
| `ghumr` | GHUMR | business | https://ghumr.in | `ghumr` | `ghumr` |
| `bazaar` | GHUMR Bazaar | business | https://bazaar.ghumr.in | `bazaar` | `bazaar` |
| `railzy` | Railzy | business | https://railzy.in | `railzy` | none |
| `etu` | Explore The Unmapped | personal | — | — | — |
| `personal` | Personal | personal | — | — | — |

Repo keys map to folders in `[access.repos]` in `config.toml`; brand keys map to `[[marketing.brands]]`
(name, site, voice, audience, colours, logo, end card, hashtags, social ids).

### What each holds

- **`ghumr`:** the GHUMR store (ghumr.in), "a separate business from GHUMR Bazaar". Its repository, the
  GHUMR brand (voice: warm, proud of Indian craft; never prices or discounts on creative), marketing assets
  and plans for brand `ghumr`, its own project memory, and three social accounts: YouTube @Ghumr, Facebook
  ghumr.in and Instagram ghumr.in (all **not connected**).
- **`bazaar`:** GHUMR Bazaar (bazaar.ghumr.in), "own catalogue, brand and data". Its repository, the Bazaar
  brand (value-first; "deal" is allowed), its marketing assets and plans, its own memory. No social accounts
  are seeded; the brand's Facebook and Instagram ids are empty.
- **`railzy`:** Railzy, "a decision assistant for Indian train travel". Its repository and memory. There is
  no Railzy marketing brand in `config.toml`, so no branded creative or social accounts yet.
- **`etu`:** Explore The Unmapped, the owner's personal vlogging channel, "kept apart from every
  business". Its memory, its content, reel and footage records (the old `content` project was renamed to
  `etu` in migration 0015; `content` still resolves as an alias), the folders listed in
  `[workspaces.etu] folders` (empty by default, so none), and three social accounts: YouTube
  @ExploreTheUnmapped, Facebook and Instagram explore_the_unmapped (all **not connected**). The Chief of Staff handles
  it; no business member does.
- **`personal`:** the owner's personal day: his routine (alarms and reminders), what he asks to be
  remembered and his preferences. It is Mona's workspace (added in migration 0028). The intake never routes
  words to it; only talking to Mona reaches it.

Two more projects exist that are not workspaces (no division): `freelance` (the evening client work) and
`naxova` (the parent company, not yet formed). Work for them counts as business work.

## Who may work where

| Member | Workspaces |
|---|---|
| Chief of Staff (`chief`) | all |
| Mona (`assistant`) | `personal` |
| CTO, QA Manager, Social Media & Content Manager, Video Editor | `ghumr`, `bazaar`, `railzy` |

A job for a workspace the member may not work in is refused with the reason, when it is assigned and again
when the queue picks it up (and after a restart). Work with no workspace, or for a non-workspace project, is
taken only by the Chief of Staff and business members, never by Mona.

## Isolation rules

1. **Jobs and delegation.** Every job carries one workspace. A job Mona hands to the Chief of Staff does not inherit
   `personal`. Delegation uses the receiver's own workspaces and tools.
2. **Memory.** `memory.remember` and `memory.recall` are scoped to the job's workspace, and business members
   cannot read personal-workspace memory. (An owner authorisation flow to allow it for one job is not built.)
3. **Files.** On top of the folder allow-list (`[access] roots`), file tools check the member's division:
   - a personal-division member may read only the personal folders (`[workspaces.etu] folders`), never a
     business repository or the marketing data folder;
   - a business member may not read the personal folders;
   - the Chief of Staff is not restricted.
   Each refusal says why and is written to the action log.
4. **Publishing.** Every `marketing.publish` goes through the publish guard. The destination is always the
   workspace that owns the asset's brand, never a free choice. It is refused unless the account belongs to
   the job's workspace, the workspace's division matches the publishing member's division, and the account
   is connected. Cross-workspace and cross-division posts are refused and logged; nothing cross-posts
   automatically. Tests use a dry-run publisher and never post.
5. **Credentials.** A social account stores only a keyring entry name, specific to workspace and platform
   (`meta_token_<workspace>`, `youtube_refresh_token_<workspace>`), so a business key can never be looked up
   for a personal account.
6. **Labels.** Replies and Telegram notifications for a workspace job start with its name, for example
   "GHUMR Bazaar: ...".

## Workspace inference

Chat, voice and Telegram text that names a workspace ("GHUMR", "Bazaar", "Railzy", "Explore The Unmapped",
"my vlog", "my channel") sets the job's workspace. Text that fits more than one, or a workspace-specific
action with none named, gets one clarifying question instead of a job, for example "Create an Instagram
campaign" → "Which workspace - GHUMR, GHUMR Bazaar or Railzy?". "All" or "overall" requests run read-only
across workspaces. `@member` with a member who has a single workspace uses it.

## Where to see and change them

- Interface: the workspace selector, `/workspaces`, `/w/<key>` (seven tabs), `/social` (business accounts:
  GHUMR, Bazaar, Railzy), `/creator` (Explore The Unmapped), `/calendar` and `/projects`.
- Telegram: `/ghumr`, `/bazaar`, `/railzy`, `/etu` for a summary, `/projects` for the list.
- API: `GET /api/projects`, `/api/projects/{key}`, `/api/workspaces`, `/api/workspaces/{key}`,
  `/api/workspaces/{key}/analytics`, `/api/social`, `/api/creator`.
- Workspace fields (site, repo, brand, summary) and memory text cannot be edited from the interface yet.
