# Subunit adaptor API reference

This is the contract an adaptor must implement for the SLLID portal to treat
it as a subunit. The portal never talks to a subunit's real PMS directly -
only to that subunit's own adaptor, over this API, using a shared secret
(`api_key`) configured per subunit in `portal/subunits_config.json`.

Three example adaptors live in this repo (`adaptor/`, `custom-adaptor/`,
`xlsx-adaptor/`) - see [Implementations in this repo](#implementations-in-this-repo)
for how they differ. This document describes the contract itself, which a
real subunit's adaptor would also need to implement.

## Authentication

Every endpoint except `GET /health` requires an `X-API-Key` header matching
the `api_key` the portal has on file for that subunit:

```
X-API-Key: <subunit's api key>
```

Missing or wrong key → `401 Unauthorized`.

## Endpoints

### `GET /health`

No authentication required. Used for container healthchecks and to confirm
an adaptor is up and can read its own backing store.

**Response `200`**

```json
{
  "status": "ok",
  "subunit": "ngi",
  "known_projects": 2
}
```

| Field            | Type   | Notes                                                        |
|------------------|--------|---------------------------------------------------------------|
| `status`         | string | always `"ok"` if this responds at all                         |
| `subunit`        | string | identifies which subunit this adaptor instance is serving    |
| `known_projects` | int    | how many local project ids this adaptor currently knows about |

If the adaptor's backing store is itself broken (e.g. the xlsx adaptor's
spreadsheet is malformed), `/health` returns `500` instead, so container
orchestration can flag it as unhealthy.

### `GET /projects/{local_id}`

Returns the normalized record for one of this subunit's local project ids.
This is the endpoint the portal calls to fetch (and, for the priority
merge, compare across subunits) the one view of a project it understands.

**Response `200`** - a `ProjectRecord`:

```json
{
  "local_id": "P12345",
  "title": "Whole genome sequencing of Nordic spruce populations",
  "description": null,
  "pi": "Dr. Lena Svensson",
  "assignees": ["Lena Svensson", "Erik Johansson"],
  "status": "sequencing_in_progress",
  "updated_at": "2026-11-10T09:15:00Z",
  "analyses": null
}
```

| Field         | Type                      | Required | Notes                                                                 |
|---------------|---------------------------|----------|------------------------------------------------------------------------|
| `local_id`    | string                    | yes      | echoes the id requested in the path                                   |
| `title`       | string \| null            | yes      | `null` if this subunit has no title on file - the portal falls back  |
| `description` | string \| null            | yes      | same fallback behaviour as `title`                                   |
| `pi`          | string \| null            | yes      |                                                                        |
| `assignees`   | string[]                  | yes      | empty list if none - `null`/missing is also treated as "no value"    |
| `status`      | string \| null            | yes      | free text; the portal doesn't interpret it, just displays it         |
| `updated_at`  | string \| null            | yes      | ISO-8601 if known, otherwise `null` - purely informational           |
| `analyses`    | `Analysis[]` \| null      | no       | lab-work data; omit entirely (or return `null`/`[]`) if not applicable |

Any field besides `local_id` may be `null`. The portal's merge logic walks a
project's linked subunits in priority order and, for each field, uses the
first subunit whose value for that field isn't `null`/empty - so returning
`null` for something you don't track is the correct way to say "no opinion
here", not an error.

**`analyses` - optional lab-data block**

For subunits that do lab work and track sample-level results across
multiple runs of possibly multiple analysis types:

```json
"analyses": [
  {
    "analysis_type": "Whole genome sequencing",
    "runs": [
      {
        "run_name": "Run A (NovaSeq, 2026-10-12)",
        "samples": [
          {"sample_id": "S1", "reads_million": 412.3, "percent_q30": 92.1, "status": "pass"},
          {"sample_id": "S2", "reads_million": 389.7, "percent_q30": 91.8, "status": "pass"}
        ]
      }
    ]
  }
]
```

| Level      | Field           | Type                 | Notes                                                                 |
|------------|-----------------|----------------------|------------------------------------------------------------------------|
| Analysis   | `analysis_type` | string               | a label, e.g. `"Whole genome sequencing"`                             |
| Analysis   | `runs`          | `Run[]`              |                                                                        |
| Run        | `run_name`      | string               | a label, e.g. `"Run A (NovaSeq, 2026-10-12)"`                        |
| Run        | `samples`       | object[]             | **any keys at all** - there is no fixed sample schema                 |
| Sample     | *(any key)*     | string/number/bool   | the portal renders whatever keys actually show up, per run            |

The portal does not merge `analyses` across subunits by priority (there's
no general way to reconcile two subunits' sample lists) - it shows each lab
subunit's analyses separately, under that subunit's own name, and only if
at least one linked subunit actually provided some. Sample objects are
free-form on purpose: two different subunits can (and in the demo data,
do) use completely different fields. The one convention the portal looks
for is an id-like key - `sample_id`, `id`, or `name` (checked in that
order) - which it pins as the first displayed column if present; everything
else is just whatever keys showed up, in first-seen order.

**Response `404`** - no record for that `local_id`:

```json
{"detail": "no project 'P99999' at subunit 'ngi'"}
```

The portal treats `404` (and any other non-`200`, and connection
failures/timeouts) the same way: "this subunit's data is unavailable right
now" - it degrades gracefully rather than failing the whole page, and shows
an "unavailable" badge for that subunit.

### `PUT /projects/{local_id}` (optional - write-capable adaptors only)

Not part of the base contract - only adaptors that are genuinely backed by
a writable store implement this (in this repo, only `custom-adaptor/`). A
read-only adaptor simply doesn't expose this route at all; the portal never
calls it for a subunit that hasn't advertised write support by... [there is
no capability flag in this PoC - the portal only calls `PUT` for the one
hardcoded `custom` subunit it knows is writable; see `portal/app/routers/projects.py`'s
`edit_custom_text`]. A production version of this contract would want an
explicit way for an adaptor to advertise whether it supports writes.

**Request body** - any subset of writable fields:

```json
{
  "title": "Spruce WGS umbrella project",
  "description": "Internal summary spanning all subunits.",
  "pi": "Dr. Lena Svensson",
  "assignees": ["Alice Nilsson", "Bob Karlsson"],
  "status": "on_track"
}
```

**Response `200`** - the stored `ProjectRecord` (full replace semantics in
this repo's implementation - the body you send becomes the new record,
it isn't merged field-by-field with whatever was stored before).

## Error responses

| Status | Meaning                                                   |
|--------|-------------------------------------------------------------|
| `401`  | missing or wrong `X-API-Key`                                |
| `404`  | no record for the requested `local_id`                      |
| `500`  | the adaptor's own backing store is broken (e.g. bad xlsx)    |
| `502`  | (portal-side) the adaptor was unreachable or errored         |

`401`/`404`/`500` are what an adaptor itself returns. `502` is what the
portal's own `PUT` proxy returns to the browser when the target adaptor
didn't respond with `200` - it's not something an adaptor returns itself.

## Interactive docs

Every adaptor in this repo is a FastAPI app, so each one also serves
interactive API docs at runtime - useful for poking at a running adaptor
by hand:

- `GET /docs` - Swagger UI
- `GET /redoc` - ReDoc
- `GET /openapi.json` - the raw OpenAPI schema

e.g. with the stack running via `docker compose up`, NGI's adaptor docs are
reachable from inside the Docker network at `http://adaptor-ngi:8000/docs`
(or `http://localhost:9001/docs` if you're running it standalone per the
README's "Local dev without Docker" section).

## Implementations in this repo

| Adaptor            | Backing store                     | Endpoints                          | Subunit key(s) |
|--------------------|------------------------------------|-------------------------------------|----------------|
| `adaptor/`         | static Python dict (`data.py`)     | `GET /health`, `GET /projects/...`  | `ngi`, `nbis`, `cg` (one image, `SUBUNIT_NAME` env picks the dataset) |
| `custom-adaptor/`  | its own small SQLite database      | `GET /health`, `GET /projects/...`, `PUT /projects/...` | `custom` |
| `xlsx-adaptor/`    | an xlsx file, reloaded on change   | `GET /health`, `GET /projects/...`  | `xlsx` |

## Building a new adaptor for your subunit

1. Implement `GET /health` and `GET /projects/{local_id}` returning a
   `ProjectRecord` as described above. Keep your real PMS's API key inside
   your own adaptor - the portal never needs it.
2. Return `null` for any field you don't track; don't omit required fields.
3. If you do lab work, add the `analyses` block - any sample schema is
   fine, there's nothing to coordinate with other subunits.
4. If you want employees to be able to write back through the portal (like
   `custom-adaptor/` does), add `PUT /projects/{local_id}` - but this is
   the exception, not the expectation; most real subunits will be
   read-only from the portal's point of view.
5. Register your subunit in `portal/subunits_config.json`
   (`display_name`, `base_url`, `api_key`) and wire your adaptor's
   container into `docker-compose.yml`.
