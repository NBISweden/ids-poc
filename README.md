# SLLID Project Portal (proof of concept)

An umbrella portal for SciLifeLab: a **SLLID** (SciLifeLab ID) links together
the local project identifiers that each subunit already keeps in its own
project management system (PMS). The portal itself stores almost nothing
about a project beyond the SLLID and the `subunit -> local_id` mapping -
everything else (title, description, PI, assignees, status) is fetched live
from each subunit's own adaptor API and merged into one view.

## Architecture

```
                        ┌───────────────────────┐
  browser  ──────────▶  │   portal (FastAPI)     │
 (employees/customers)  │   - SQLite: SLLIDs,    │
                        │     subunit/local_id   │
                        │     links, users        │
                        └──────────┬─────────────┘
                                   │  GET/PUT /projects/{local_id}
                                   │  header: X-API-Key
            ┌──────────────┬──────────────┬──────────────┬──────────────┐
            ▼              ▼              ▼              ▼              ▼
     ┌───────────┐  ┌───────────┐  ┌───────────────┐ ┌──────────┐ ┌───────────┐
     │ adaptor   │  │ adaptor   │  │ adaptor       │ │ adaptor  │ │ adaptor   │
     │ (NGI)     │  │ (NBIS)    │  │ (Clin. Gen.)  │ │ (custom) │ │ (xlsx)    │
     │ static    │  │ static    │  │ static demo   │ │ writable │ │ reads a   │
     │ demo data │  │ demo data │  │ data          │ │ sqlite   │ │ .xlsx file│
     └───────────┘  └───────────┘  └───────────────┘ └──────────┘ └───────────┘
```

- **`portal/`** - the FastAPI web app. Server-rendered Jinja templates
  styled with Tailwind (via CDN - no node build step needed for this PoC),
  htmx for small interactive bits, session-cookie auth, SQLite via
  SQLAlchemy.
- **`adaptor/`** - a single generic adaptor image implementing the contract
  every subunit must expose:
  - `GET /health`
  - `GET /projects/{local_id}` (requires header `X-API-Key: <subunit's key>`)
    returning `{local_id, title, description, pi, assignees, status, updated_at}`,
    any of which may be `null`, plus an optional `analyses` block for
    subunits that do lab work (see "Lab data" below).

  `docker-compose.yml` runs three containers off this same image
  (`adaptor-ngi`, `adaptor-nbis`, `adaptor-cg`), each selecting its own
  static dataset via the `SUBUNIT_NAME` env var. A real subunit would
  replace `adaptor/app/data.py`'s lookup with real calls into its PMS,
  keeping its PMS API key local to its own container - the portal never
  sees it.
- **`custom-adaptor/`** - a fourth, genuinely writable adaptor registered
  as the `custom` subunit ("Custom notes"), backed by its own small SQLite
  database instead of an external PMS. It implements the same
  `GET /projects/{local_id}` contract as any other subunit, plus
  `PUT /projects/{local_id}` to save employee-authored text. Because it's
  a normal subunit as far as the portal is concerned, it participates in
  the priority list and per-field pinning exactly like NGI/NBIS/CG - you
  can set the title from Custom notes while everything else still comes
  from NGI, for example. The portal's "Custom text" panel on each project
  page is the only way to link/edit it (its `local_id` is always just the
  project's own SLLID), and any employee can edit or unlink it - it isn't
  "owned" by one subunit's employees the way a real PMS link is.
- **`xlsx-adaptor/`** - a fifth adaptor for a subunit that doesn't run a
  PMS at all and just keeps its project list in a spreadsheet
  (`xlsx-adaptor/seed_data/projects.xlsx`, columns `local_id`, `title`,
  `description`, `pi`, `assignees` (comma-separated), `status`). The
  workbook is parsed into memory once; on every request it cheap-checks
  the file's mtime and only re-parses it if the file actually changed, so
  editing the spreadsheet (in Excel, LibreOffice, or by hand) and saving
  is picked up on the next request with no restart. In `docker-compose.yml`
  this is a bind mount (`./xlsx-adaptor/seed_data:/data`), not a named
  volume, specifically so editing that file on the host is what triggers
  the reload - that's the whole point of this adaptor. Registered as the
  `xlsx` subunit ("Demo Facility"), it's otherwise a completely normal,
  read-only subunit in the priority list and per-field pinning.

The portal never talks to a subunit's real PMS - only to that subunit's
adaptor, using a shared secret (`api_key`) configured per subunit in
`portal/subunits_config.json`.

**Full adaptor API reference (endpoints, request/response shapes, error
codes, how to build a new one): [`docs/ADAPTOR_API.md`](docs/ADAPTOR_API.md).**
Each running adaptor also serves its own interactive docs at `/docs`
(Swagger UI) and `/openapi.json`.

### Merge / priority logic

Each `ProjectLink` (one per subunit on a given SLLID) has a `priority`
(lower = higher priority). When rendering a project, the portal fetches
every linked subunit's data concurrently, then for each displayed field
walks links in priority order and takes the first non-null value it finds.
Employees can reorder a project's subunit priorities with the ↑ / ↓
buttons on the project page - this recomputes every field.

On top of that, each individual field (title, description, PI, assignees,
status) can be **pinned** to one specific linked subunit via the small
selector next to it, overriding the priority order for that field alone
(e.g. always take the title from NBIS even though NGI is top priority
overall). Pinning is per-project, per-field, stored in
`project_field_sources`. Rearranging priority clears all pins on that
project, since reordering is meant to recompute everything from scratch;
removing a subunit's link also clears any pin that pointed at it.

### Caching / adaptor outages

Every page load still tries each linked subunit's adaptor live first, but
the portal also keeps the last successful `GET /projects/{local_id}`
response per subunit/local_id in its own `subunit_data_cache` table. If an
adaptor is unreachable, times out, or errors, the portal falls back to
that cached copy instead of showing the subunit as blank - the merge
logic, priority order, and field pinning all treat cached data exactly
like live data. The UI marks it clearly though: a page banner and an
amber "cached (timestamp)" badge (instead of green "reachable") wherever
stale data is being shown, so nobody mistakes it for current. If an
adaptor has never been reached successfully for a given local_id, there's
nothing to fall back to and it still shows as "unavailable", same as
before. The cache isn't cleaned up when a link is removed (same rough
edge as the custom-notes adaptor's own unlink behaviour) - it's just
unused until/unless that subunit/local_id is linked again.

### Custom notes

Need to write something that doesn't exist in any subunit's PMS? The
"Custom text" panel on a project page saves straight into the `custom`
subunit's own database via its adaptor, auto-linking it to the project the
first time you save. From then on it behaves exactly like NGI/NBIS/CG in
the priority list and the per-field pinning selectors - it's just backed
by a tiny writable store instead of a real PMS.

### Lab data (analyses / runs / samples)

Some subunits do lab work and track sample-level results across multiple
runs of possibly multiple kinds of analysis - and no two subunits' sample
sheets look alike. Rather than modeling that rigidly, an adaptor can
optionally include an `"analyses"` block in its `GET /projects/{local_id}`
response:

```json
"analyses": [
  {
    "analysis_type": "Whole genome sequencing",
    "runs": [
      {
        "run_name": "Run A (NovaSeq, 2026-10-12)",
        "samples": [
          {"sample_id": "S1", "reads_million": 412.3, "percent_q30": 92.1, "status": "pass"}
        ]
      }
    ]
  }
]
```

Sample objects can have *any* keys - the portal renders whatever columns
actually show up (see `portal/app/labdata.py`), with a recognizable id
column (`sample_id`/`id`/`name`) pinned first. The "Lab data" section on a
project page only appears if at least one linked subunit actually
provided some; subunits that don't do lab work just omit the key (or an
adaptor can return an empty list) and nothing renders for them. Unlike
title/description/etc, analyses are **not** merged across subunits by
priority - there's no general way to reconcile two subunits' sample
lists, so each lab subunit's data is shown under its own name. The demo
data gives NGI and Clinical Genomics completely different sample schemas
on purpose, to prove the portal doesn't assume any particular shape.

### Spreadsheet-tracked subunits

Some subunits don't run a PMS at all - they keep their project list in a
shared xlsx file. The `xlsx` adaptor models that directly: open
`xlsx-adaptor/seed_data/projects.xlsx`, edit a row, save, and the change
shows up the next time anyone loads a project linked to it - no restart,
no re-deploy. It's a completely ordinary, read-only subunit otherwise:
same contract, same priority list, same pinning.

### Creating & linking projects

- A new SLLID can be created with **zero** subunit links - it's just an
  empty umbrella project until someone links a subunit's local id to it.
- Creating a project and linking subunits to an existing one both use the
  same form: one row per known subunit with an optional local-id field, so
  you can link several subunits (any of them, not just your own) in a
  single submission, or none at all.
- SLL projects can also be deleted outright (with a confirmation prompt),
  which cascades to all of that project's links, customer grants, and
  field pins.

### Roles

- **Employee**: belongs to exactly one subunit. Can create and delete SLL
  projects, link *any* subunit (not just their own) to a project, pin
  individual fields to a specific subunit, reorder priorities, grant
  customers access to a SLLID, and sees a raw per-subunit data panel plus
  local ids. Removing a subunit's link is still restricted to that
  subunit's own employees, even though adding one isn't.
- **Customer**: sees only SLLIDs they've been granted access to, and only
  the merged view (no raw local ids, no write access).

## Running it

```bash
docker compose up --build
```

Then open <http://localhost:8000> and log in with one of the demo accounts.
All of them share one password, set via the `DEMO_PASSWORD` environment
variable on the `portal` service in `docker-compose.yml` (defaults to
`demo123`) - deliberately **not** shown on the login page itself, since in
a shared deployment that'd defeat the point of having a password at all.
Changing `DEMO_PASSWORD` and restarting updates existing demo accounts too,
even against a persisted `portal_data` volume.

| Username | Role     | Subunit            |
|----------|----------|---------------------|
| alice    | employee | NGI                 |
| bob      | employee | NBIS                |
| carol    | employee | Clinical Genomics   |
| dana     | employee | Demo Facility (xlsx)|
| dave     | customer | -                   |
| erin     | customer | -                   |

A demo project `SLL-0001` is seeded at startup, already linked across NGI,
NBIS, Clinical Genomics, and the xlsx-backed Demo Facility (NGI's
description is deliberately left blank in the demo data, so the merged
view falls back to NBIS's description - that's the priority logic in
action). The `custom` notes subunit is left unlinked by default - try
saving something in its panel on the project page. `dave` has been
granted access to SLL-0001 as a customer.

## Known simplifications (this is a PoC)

- **SQLite + sync SQLAlchemy.** Nothing outside `app/database.py` assumes
  SQLite - swapping `DATABASE_URL` to a Postgres DSN (and adding a driver
  to `requirements.txt`) is the only change needed to move backends.
- **Auth** is plain username/password with server-side session cookies, no
  SSO/OAuth, no password reset, no rate limiting.
- **Priority reordering, linking any subunit, and deleting projects** are
  all open to any employee (not just employees of the subunits involved) -
  fine for a small demo, would want tightening (approval workflow, or
  scoping to involved subunits) for production.
- **NGI/NBIS/CG adaptor data is 100% static** (`adaptor/app/data.py`). The
  next real step per subunit is swapping the body of `get_project()` for
  real calls into that subunit's PMS, using API credentials that stay
  local to that subunit's own adaptor container. The `custom` adaptor is
  the one exception - it's genuinely backed by its own SQLite database.
- **Tailwind/htmx load from a CDN** in the browser, rather than being
  bundled - fine for a PoC, worth pinning/self-hosting before going further.
- **The xlsx adaptor reloads on a cheap mtime check per request**, not a
  filesystem watcher (inotify/watchdog) - simple and reliable across
  however the file gets replaced (in place, or atomic rename-over, which
  some editors do), but it means a reload only happens on the *next*
  request, not the instant the file changes. Fine for this PoC's traffic
  pattern; a busy real deployment might want a background watcher instead.
- **Unlinking the custom-notes subunit doesn't delete its stored text** -
  the entry still lives in the custom adaptor's own database under that
  SLLID. Re-linking (by saving the edit form again) starts from a blank
  form and overwrites it, since the write is a full replace - a minor PoC
  rough edge; worth adding an explicit "load existing text" step before
  overwriting if this goes further.
- No automated test suite yet.

## Local dev without Docker

This was verified end-to-end without Docker (auth, merge/priority logic,
link CRUD, access control, per-field pinning, live xlsx reload, and
graceful fallback to cached data - including recovery - when a subunit
adaptor goes down) by running each service directly:

```bash
pip install -r adaptor/requirements.txt -r portal/requirements.txt \
            -r custom-adaptor/requirements.txt -r xlsx-adaptor/requirements.txt

SUBUNIT_NAME=ngi  ADAPTOR_API_KEY=devkey-ngi    uvicorn app.main:app --app-dir adaptor --port 9001 &
SUBUNIT_NAME=nbis ADAPTOR_API_KEY=devkey-nbis   uvicorn app.main:app --app-dir adaptor --port 9002 &
SUBUNIT_NAME=cg   ADAPTOR_API_KEY=devkey-cg     uvicorn app.main:app --app-dir adaptor --port 9003 &
                  ADAPTOR_API_KEY=devkey-custom CUSTOM_DB_PATH=/tmp/custom.db \
  uvicorn app.main:app --app-dir custom-adaptor --port 9004 &
                  ADAPTOR_API_KEY=devkey-xlsx XLSX_PATH="$PWD/xlsx-adaptor/seed_data/projects.xlsx" \
  uvicorn app.main:app --app-dir xlsx-adaptor --port 9005 &

# portal/subunits_config.local.json already points at 127.0.0.1:9001-9005
cd portal
DATABASE_URL=sqlite:////tmp/portal.db \
SUBUNITS_CONFIG_PATH="$PWD/subunits_config.local.json" \
  uvicorn app.main:app --port 8000
```
