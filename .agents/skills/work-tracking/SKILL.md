---
name: work-tracking
description: Use for Wout commerce-agent work tracking or visibility involving Jira tickets and commit links, Timi time entries, or Outlook calendar meetings. Create/update Jira tickets, inspect ticket and commit status, log or review Timi time, or read relevant meeting details. Prefer available source MCP integrations or use bundled authenticated CLI scripts.
---

# Work Tracking Skill

Use this whenever the task involves work visibility or tracking across the AI Platform's Jira, Timi, or Outlook sources. This includes Jira issue lookup and creation/update, checking Jira status against repository commit footers, logging or reviewing Timi entries, reading relevant calendar meetings, and WBSO documentation. Do not restrict use to WBSO-related work.

This skill is agent-agnostic - it doesn't depend on MCP, slash commands, or any vendor-specific mechanism. Any coding agent can be pointed at this file and follow it directly.

<!-- Add rules below as they're given. Keep them deduplicated and organized by topic. -->

## Start Here

Before doing anything else, **run the validator**:

```
python3 .agents/skills/work-tracking/validate.py
```

This confirms every integration you're about to rely on (GitHub, Timi, Jira, Outlook) has its files in place, credentials filled in, and actually authenticates — with a specific fix-it hint for whatever's broken. Don't skip this and discover a bad token three tool calls in. Use `--offline` only for a quick structural check when you don't want to make live calls yet.

If something's missing, tell the user exactly which `.env` file needs which variable (the validator says so) rather than guessing or proceeding halfway.

Then, for each integration: **if an MCP tool is available for it, prefer that** (Atlassian Rovo for Jira, Microsoft 365 for Outlook). **If not — e.g. an agent without MCP support — use the matching `.agents/skills/work-tracking/{jira,timi,outlook}/` CLI script instead.** Both paths implement the exact same rules below (hierarchy, framing, IDs); the CLI scripts exist so those rules don't depend on MCP being available.

## Why This Exists

This documents an individual's AI Platform R&D work for a **WBSO** claim (Dutch R&D tax credit scheme, "Wet Bevordering Speur- en Ontwikkelingswerk"). WBSO requires documented evidence that time was spent on qualifying R&D work, with a clear paper trail and framing around innovative/technical value (not just "what was done").

There is no fixed pipeline order. WBSO work must be documented via **either (not mutually exclusive) of two paths, both landing in Timi**:

1. **Calendar → Timi**: a meeting is logged as a Timi entry. The link to the calendar event is **implicit** — described in the body (the meeting's goal/R&D value), not an explicit reference.
2. **Jira → Timi**: a ticket's work is logged as a Timi entry. The link to Jira is **explicit** — the ticket key in brackets in the body, e.g. `[AIP-1234]` (see "Timi: Body / Ticket Linking").

Everything else — GitHub commits, Confluence docs, etc. — is supporting context, not a path of its own. It attaches to whichever of the two paths it belongs to (e.g. commit history informs a Jira ticket's description; a doc might be discussed in a meeting). This is also why the Jira hierarchy is strictly enforced and why Timi entry bodies must be framed around R&D value rather than read like a changelog (see "Timi: WBSO Framing" below).

## Required Integrations & Identity Resolution

This file intentionally does not hard-code who "the person" is (so it stays safe to push/share). Their identity must be derived at runtime from the integrations below, not written here.

| Integration | Purpose | MCP (preferred if connected) | CLI fallback (`.env`-based, no OAuth) | How identity is derived |
|---|---|---|---|---|
| Jira | Reading/creating AIP tickets (Jira → Timi path) | Atlassian Rovo MCP | `.agents/skills/work-tracking/jira/*.py` | `atlassianUserInfo` (MCP) / `whoami.py` (CLI) returns the authenticated user's name/email directly — no need to ask |
| Outlook Calendar | Reading calendar for meeting entries (Calendar → Timi path) | Microsoft 365 MCP | `.agents/skills/work-tracking/outlook/fetch_calendar.py` (published ICS feed — read-only, no attendee data) | `get_me` (MCP) returns the signed-in user's `displayName`/`mail` directly — no need to ask |
| Timi | Time entries (destination of both paths) | *(no MCP exists for Timi)* | `.agents/skills/work-tracking/timi/*.py` | Identity comes from `TIMI_EMAIL` in `.env`; also echoed back in the `user` field of any time entry response |
| GitHub | Supporting context only — commit history informs Jira ticket descriptions, not a documentation path itself | — | `gh` CLI / `git` already work everywhere via `GH_TOKEN`/`GITHUB_TOKEN`; no MCP or replacement needed | **No reliable email match** — the person's git author email may differ from their Jumbo email (personal email, GitHub noreply, etc.) |

For GitHub specifically: if the git author identity for this person isn't already confirmed in this conversation, either **ask them explicitly** which git author name/email is theirs, or **search git history by author name** (matching the display name already known from Jira/Outlook) rather than by email, and confirm before relying on it.

## Jira: Board / Project

- Board: [AIP backlog](https://jumbo-supermarkten.atlassian.net/jira/software/c/projects/AIP/boards/9062/backlog) (board ID `9062`)
- Project key: `AIP` (project ID `19200`, name "AI Platform")
- Cloud ID / site: `jumbo-supermarkten.atlassian.net` (resolves to cloud UUID `f448556d-13f7-4c21-81d3-24908f0a8924`)
- Project category: JTC Digital

## Jira: Issue Types (project AIP)

| Name | ID | Subtask? | Notes |
|---|---|---|---|
| Story | 10001 | no | |
| Task | 3 | no | |
| Sub-task | 5 | yes | |
| Bug | 1 | no | |
| Bug Task | 11122 | yes | |
| Epic | 10000 | no | hierarchy level 1 |
| Impediment | 10916 | no | |
| CAP Change | 14090 | no | for the CAP change process |

## Jira: Creating Tickets

- Required fields for Task/Story/Bug creation: `project` (AIP), `issuetype`, `summary`. `reporter` is required by the schema but defaults to the calling user, so it can be omitted.
- MCP: use `createJiraIssue` (Atlassian MCP) with `cloudId=jumbo-supermarkten.atlassian.net`, `projectKey=AIP`, `issueTypeName` set to one of the names above. Anything beyond the base fields (priority, labels, components, custom fields, parent epic link, etc.) goes through `additional_fields`.
- CLI: `.agents/skills/work-tracking/jira/create_issue.py` (see "Jira: Script Usage" below).
- **Default assignee**: unless told otherwise, assign new tickets to the currently authenticated Jira user (`accountId` from `atlassianUserInfo`/`whoami.py`).
- **Default Story Points**: always set to `1` (`customfield_10014`), unless a different value is given.

## Jira: Authoring Self-Contained Issues

Every Jira issue must be understandable and actionable from Jira itself. Do not make the issue depend on a separate plan, chat, design file, or another ticket for its purpose, scope, acceptance criteria, or Definition of Done. A Jira issue may list related issue keys as dependencies, but include the context and requirements needed to complete that issue. Do not link to git-ignored, generated, untracked, local-only, or machine-specific assets. Do not put essential requirements only in an attachment or repository document.

### Story and Epic content

Write a concise, self-contained Story that makes clear **what** work or outcome is needed and **why** it matters. Include **when** it is needed or where it fits in a sequence/release when timing materially affects scope or priority; do not invent dates or urgency. Derive these details from the user's request and available project context when reliable. Before creating a Story, check that its purpose, intended outcome, and relevant timing/dependencies are clear. If a material detail cannot be inferred and would change the Story's scope, priority, or acceptance criteria, ask the user focused clarification questions and wait for answers before creating it. Do not block on timing when it is genuinely not applicable; omit it rather than guessing.

A Story description should contain:

1. **User story / outcome**: actor, capability, and value.
2. **Context**: the problem, relevant constraints, and why the work matters.
3. **Scope**: the outcome this issue owns. Keep implementation choices open unless they are agreed constraints.
4. **When / sequence**: the needed timing, milestone, prerequisite, or ordering when relevant and known. Do not invent dates or priority.
5. **Acceptance criteria**: observable, verifiable outcomes, one criterion per bullet where practical. Include this section for every Story.
6. **Definition of Done**: issue-specific test, integration, documentation, or operational evidence. Include this section for every Story.
7. **Dependencies**: related Jira keys when known and what they provide. Dependencies do not replace this issue's own requirements.

An Epic should state its outcome, user/value context, scope boundaries, Epic-level acceptance criteria, and Epic DoD. Child Stories must still be individually understandable; the Epic is not a substitute for their context or acceptance criteria. Avoid copying unrelated Epic material into every Story.

### Jira rich-text formatting

Do not submit a Jira description as one long unformatted sentence. Use a readable visual hierarchy: headings for sections, paragraphs for context, and bullet lists for acceptance criteria and DoD. Keep items concise and separate. Avoid semicolon-separated walls of text.

Jira REST API v3 descriptions use Atlassian Document Format (ADF). Build a `doc` with `heading`, `paragraph`, and `bulletList`/`listItem` nodes; use inline marks such as `strong` only where they aid scanning. Prefer the tracked helper `.agents/skills/work-tracking/jira/adf.py` (`story_description`, `epic_description`, and node constructors) for new or edited Jira descriptions. If using an MCP/helper that accepts Markdown, confirm it converts the content to rendered rich text. Never assume Markdown sent as a plain string will render as formatted Jira content. Read an issue back after create/update and verify Jira stored headings, paragraphs, and lists.

For the REST v2 CLI `create_issue.py` and `edit_issue.py`, pass real newline characters in `--description`; do not pass literal `\\n` or `\\r` sequences. These commands reject escaped newline sequences with a corrective error. For multi-section descriptions, prefer REST v3 with the ADF helper instead of passing multiline text through shell quoting.

### Referencing repository code and artifacts

- The Jira item itself remains the source of truth for its requirements. Prefer no repository reference when it adds no value.
- If a reference helps implementation, use a stable, general repository area (for example `src/<package>/` or `src/<package>/infrastructure/`) or a tracked repository-relative source/documentation path.
- Before citing a specific path, confirm it is tracked and not ignored (for example, `git ls-files --error-unmatch <path>` and `git check-ignore <path>`). Never require a git-ignored, generated, untracked, local-only, absolute, or machine-specific path.
- Avoid referencing a plan as the source of truth. A plan can be supplemental context only; the issue must remain complete and useful if that plan is unavailable.
- Do not tell implementers to infer acceptance criteria by reading code. Summarize the relevant behavior in the issue.

### Reusable description outline

Use `.agents/skills/work-tracking/jira/adf.py` to produce this structure as ADF:

```text
User story
As a <user>, I want <capability>, so that <value>.

Context
<Problem, user need, and constraints required to understand this issue.>

Scope
<The result owned by this issue. Avoid unnecessary implementation prescription.>

When / sequence (when relevant)
<Timing, milestone, or ordering, if known and material. Do not invent.>

Acceptance criteria
- <Observable outcome>
- <Observable outcome>

Definition of Done
- <Tests, integration evidence, documentation, or operational checks>

Dependencies
- <Issue key and what it provides, or None>
```

## Jira: Hierarchy (required for WBSO tracking)

All commerce-agent work must live on the AIP board and follow the fixed hierarchy below. **A Story without the required parent is invalid — never create one.**

```
PK-5824 (Parent Epic, project PK, "AI Platform")
  └── AIP-7 (Epic, "AI shopping agent")
        └── AIP Stories
```

- **PK-5824**: issue type `Parent Epic` (id `10600`, hierarchy level 2) in project `PK` ("Portfolio"). This is fixed — do not create new Parent Epics, always link into this existing one. Reference: https://jumbo-supermarkten.atlassian.net/browse/PK-5824
- **AIP-7** ("AI shopping agent") is the required Epic parent for every Story in this repository: https://jumbo-supermarkten.atlassian.net/browse/AIP-7. Do not create a replacement Epic and do not silently select another Epic.
- **Linking field, both levels: the standard `parent` field** (`additional_fields: {"parent": {"key": "..."}}` on the MCP tool, or `--parent` on the CLI scripts). Do not rely on the legacy "Epic Link"/"Parent Link" custom fields; Jira keeps them in sync from `parent` automatically.
- **AIP-7 → PK-5824**: the Epic is already parented to `PK-5824` — verify this, do not change it.
- **New Story → AIP-7**: always create the Story with `--parent AIP-7` (CLI) or `additional_fields: {"parent": {"key": "AIP-7"}}` (MCP).
- **Existing candidate Story**: must have `parent` = `AIP-7` before it can be used as this repository's commit reference. If it does not, ask the user before reparenting it or creating an appropriate new Story — never migrate or reparent automatically.
- Stories must **never** be parented directly to `PK-5824` — they always go through AIP-7.
- Before creating or selecting a Story, verify AIP-7 is still an Epic under PK-5824 (e.g. the JQL `project = AIP AND issuetype = Epic AND parent = PK-5824` must still include AIP-7). If the hierarchy does not match or is inaccessible, stop and ask the user — do not fall back to another Epic.

## Jira: Finding Existing Stories

Before creating a new Story, query current Stories under AIP-7 fresh each time to check whether an existing one already covers the work:

```
project = AIP AND issuetype = Story AND parent = AIP-7
```

Match the work to a Story by topic and scope. If none fits, create a new Story with `--parent AIP-7`. Do not select or create Epics dynamically — AIP-7 is the fixed Epic parent for all Stories in this repository.

## Timi: Project

- All Timi entries for this work go under the **AI Platform** project — `project_id = 40141`.

## Timi: Body / Ticket Linking

- Timi has no native ticket-linking field, so the Jira ticket key must be mentioned in the entry `body`, in square brackets, e.g. `[AIP-1234]`.
- Example body: `[AIP-339] Migrate application secrets & config to GitHub Actions`

## Timi: WBSO Framing

These entries feed WBSO (Dutch R&D tax credit) documentation, so the `body` text should read as R&D justification, not a changelog line or a literal meeting recap.

- For work items (ticket-linked entries): describe the innovative/technical value delivered — what R&D problem it addressed, not just what was done mechanically.
- For meetings: **don't** restate the literal meeting title or agenda items. Instead, describe the meeting's contribution in terms of its innovative/R&D value (e.g. what technical direction was shaped, what uncertainty was resolved, what design/architecture decision it fed into).

## Timi: Known Service (Type of Work) IDs

The `/services.json` list has duplicate names — same name, different IDs. Resolved/observed so far:

| Name | ID | Status |
|---|---|---|
| Development | **10286** | Confirmed — use this one, not `10124` (unused duplicate) |
| Meeting | 10287 | In use |
| Technical design / Architecture | 10285 | In use |
| General (e.g. Ops) | 10294 | In use (pre-existing entry) |
| Holiday | 10289 or 10160 | **Unresolved duplicate** — ask before using either |

## MCP-Free Toolchain

For agents without MCP support, `.agents/skills/work-tracking/` has plain-`.env`-authenticated CLI replacements, one subdirectory per integration: `timi/`, `jira/`, `outlook/` (published-calendar ICS feed; no OAuth). GitHub needs no replacement — `gh` CLI already works via `GH_TOKEN`/`GITHUB_TOKEN`. Validate first (see "Start Here"), then use the script-usage sections below for each.

Known API quirk: Atlassian deprecated `/rest/api/2/search` and `/rest/api/3/search` (`410 Gone`) — `.agents/skills/work-tracking/jira/search_issues.py` uses the replacement `/rest/api/3/search/jql`, which paginates via `nextPageToken` rather than `startAt`/total count.

## Jira: Script Usage (MCP-free)

Scripts live in `.agents/skills/work-tracking/jira/` and share `jira_client.py`, which reads `JIRA_EMAIL`/`JIRA_API_TOKEN`/`JIRA_SITE_URL` from `.agents/skills/work-tracking/jira/.env` (copy `.env.example`, create a token at https://id.atlassian.com/manage-profile/security/api-tokens). The existing query/create/edit scripts use REST API **v2**; they support the established query and issue operations, and v2 accepts plain-text descriptions. For readable rich-text issue descriptions, use Jira REST API **v3** with ADF via `.agents/skills/work-tracking/jira/adf.py` and `jira_client.request(...)`/`put(...)` to the `/rest/api/3/...` path. Do not pass ADF objects through the v2 scripts or plain Markdown strings through either API. Invoke scripts by absolute path.

- **`whoami.py`** *(read-only)* — confirms auth and prints the account ID used for default-assignee resolution.
- **`search_issues.py`** *(read-only)* — JQL search, e.g. finding commerce-agent Stories under AIP-7:
  ```
  python3 /path/to/repo/.agents/skills/work-tracking/jira/search_issues.py "project = AIP AND issuetype = Story AND parent = AIP-7" --fields summary
  ```
- **`get_issue.py`** *(read-only)* — single issue by key, e.g. `get_issue.py AIP-339 --fields summary,parent,customfield_10014`.
- **`create_issue.py`** *(mutating)* — defaults `--project AIP`, assigns to self, and sets Story Points to `1` for Stories. It does not enforce the fixed Epic parent automatically: always pass `--parent AIP-7` for this repository's Stories, and use `--dry-run` first when unsure:
  ```
  python3 /path/to/repo/.agents/skills/work-tracking/jira/create_issue.py --issue-type Story \
    --summary "..." --description "..." --parent AIP-7
  ```
- **`edit_issue.py`** *(mutating)* — update fields on an existing issue (e.g. `--parent`, `--story-points`, `--additional-fields '{...}'`).
- **`transition_issue.py`** *(mutating)* — `--list` to see transition IDs (e.g. `101` = Done/Released) for an issue, then apply with `--transition-id`.

## Outlook: Script Usage (MCP-free)

`.agents/skills/work-tracking/outlook/fetch_calendar.py` (read-only) fetches and parses your published-calendar ICS feed — no OAuth, just `OUTLOOK_ICS_URL` in `.agents/skills/work-tracking/outlook/.env` (Outlook: Calendar settings → Shared calendars → Publish a calendar → copy the ICS link; treat it as a secret).

```
python3 /path/to/repo/.agents/skills/work-tracking/outlook/fetch_calendar.py --start-date 2026-09-07 --end-date 2026-09-17
```

**Caveat**: the published feed strips organizer/attendee data. The MCP path can filter out 1:1s/standups by attendee count; this path can't — fall back to title-keyword judgment instead, and say so if it's ambiguous rather than guessing silently.

## Timi: Script Usage

All scripts live in `.agents/skills/work-tracking/timi/` and share `timi_client.py`, which reads credentials from `.agents/skills/work-tracking/timi/.env` (`TIMI_EMAIL`, `TIMI_TOKEN` — copy `.env.example` and fill in from the Timi user profile). Invoke by absolute path; no extra dependencies needed, plain `python3`.

- **`fetch_reference_data.py`** *(read-only)* — dumps `/clients.json`, `/projects.json`, `/services.json`. Run this first if project/service IDs are ever in doubt; don't guess or hard-code new ones without checking here.
  ```
  python3 /path/to/repo/.agents/skills/work-tracking/timi/fetch_reference_data.py
  ```
- **`list_time_entries.py`** *(read-only)* — lists existing entries, useful to check what's already logged before adding more (avoid duplicates) and to cross-reference against Jira/Calendar.
  ```
  python3 /path/to/repo/.agents/skills/work-tracking/timi/list_time_entries.py --start-date 2026-09-01 --end-date 2026-09-17
  ```
  Filters: `--date`, `--start-date`, `--end-date`, `--project-id`, `--service-id`, `--client-id`, `--page`.
- **`create_time_entry.py`** *(mutating)* — creates one entry. Always pass `--project-id 40141` (AI Platform) and a `--body` that follows the WBSO framing + linking rules above. Use `--dry-run` first when unsure.
  ```
  python3 /path/to/repo/.agents/skills/work-tracking/timi/create_time_entry.py \
    --body "[AIP-339] <R&D-framed description>" --date 2026-09-11 \
    --duration-minutes 240 --project-id 40141 --service-id 10286
  ```
- **`update_time_entry.py`** *(mutating)* — edits an existing entry by `--id`. Same flags as create, plus `--id` (required). **Do not treat PATCH as preserving omitted fields.** Live verification showed that `duration` is required, while omitted date/project/service can be reset or cleared. Before every update, fetch and save the current entry using `list_time_entries.py`. Always pass the intended body, date, duration, project ID and service ID, preserving the fetched values for fields the user did not approve changing. Convert the API's duration in seconds to minutes for `--duration-minutes` without rounding. If it is not an exact number of minutes, stop rather than silently changing it. Use `--dry-run` to inspect the complete payload, then update and re-list to verify every field against the saved original. Stop on any unexpected change and restore the original non-target fields before proceeding. The values below are illustrative, never substitutes for the fetched values:
  ```
  python3 /path/to/repo/.agents/skills/work-tracking/timi/update_time_entry.py \
    --id 1362265 --body "[AIP-7] <approved description>" --date 2026-10-28 \
    --duration-minutes 300 --project-id 40141 --service-id 10286 --dry-run
  ```

General flow: `fetch_reference_data.py` (confirm IDs) → `list_time_entries.py` (check what's already there) → `create_time_entry.py` per work item/meeting → `list_time_entries.py` again to verify before reporting back.
