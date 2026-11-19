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
  browser  ───────────▶  │   portal (FastAPI)     │
  (employees/customers)  │   - SQLite: SLLIDs,    │
                         │     subunit/local_id   │
                         │     links, users        │
                         └──────────┬─────────────┘
                                    │  GET /projects/{local_id}
                                    │  header: X-API-Key
                     ┌──────────────┼──────────────┐
                     ▼              ▼              ▼
             ┌───────────┐  ┌───────────┐  ┌───────────────┐
             │ adaptor   │  │ adaptor   │  │ adaptor       │
             │ (NGI)     │  │ (NBIS)    │  │ (Clin. Gen.)  │
             │ static    │  │ static    │  │ static demo   │
             │ demo data │  │ demo data │  │ data          │
             └───────────┘  └───────────┘  └───────────────┘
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
    any of which may be `null`.

  `docker-compose.yml` runs three containers off this same image
  (`adaptor-ngi`, `adaptor-nbis`, `adaptor-cg`), each selecting its own
  static dataset via the `SUBUNIT_NAME` env var. A real subunit would
  replace `adaptor/app/data.py`'s lookup with real calls into its PMS,
  keeping its PMS API key local to its own container - the portal never
  sees it.

The portal never talks to a subunit's real PMS - only to that subunit's
adaptor, using a shared secret (`api_key`) configured per subunit in
`portal/subunits_config.json`.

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

Then open <http://localhost:8000> and log in with one of the demo accounts
(password `demo123` for all of them):

| Username | Role     | Subunit            |
|----------|----------|---------------------|
| alice    | employee | NGI                 |
| bob      | employee | NBIS                |
| carol    | employee | Clinical Genomics   |
| dave     | customer | -                   |
| erin     | customer | -                   |

A demo project `SLL-0001` is seeded at startup, already linked across all
three subunits (NGI's description is deliberately left blank in the demo
data, so the merged view falls back to NBIS's description - that's the
priority logic in action). `dave` has been granted access to it as a
customer.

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
- **Adaptor data is 100% static** (`adaptor/app/data.py`). The next real
  step per subunit is swapping the body of `get_project()` for real calls
  into that subunit's PMS, using API credentials that stay local to that
  subunit's own adaptor container.
- **Tailwind/htmx load from a CDN** in the browser, rather than being
  bundled - fine for a PoC, worth pinning/self-hosting before going further.
- No automated test suite yet.

## Local dev without Docker

This was verified end-to-end without Docker (auth, merge/priority logic,
link CRUD, access control, and graceful handling of an unreachable
adaptor) by running each service directly:

```bash
pip install -r adaptor/requirements.txt -r portal/requirements.txt

SUBUNIT_NAME=ngi  ADAPTOR_API_KEY=devkey-ngi  uvicorn app.main:app --app-dir adaptor --port 9001 &
SUBUNIT_NAME=nbis ADAPTOR_API_KEY=devkey-nbis uvicorn app.main:app --app-dir adaptor --port 9002 &
SUBUNIT_NAME=cg   ADAPTOR_API_KEY=devkey-cg   uvicorn app.main:app --app-dir adaptor --port 9003 &

# portal/subunits_config.local.json already points at 127.0.0.1:9001-9003
cd portal
DATABASE_URL=sqlite:////tmp/portal.db \
SUBUNITS_CONFIG_PATH="$PWD/subunits_config.local.json" \
  uvicorn app.main:app --port 8000
```
