# Service POS & Booking API (Django)

Multi-tenant backend for POS and booking (vet clinic pilot first; salon,
carwash, workshop later). Django + DRF + PostgreSQL. This is a from-scratch
rebuild of [`asgipos-go`](../asgipos-go) (Go/Gin/pgx) on the same database
shape and business rules, re-expressed in Django idioms — see
[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) for the module map and the
list of deliberate deviations. The HTTP contract is
[`api/openapi.yaml`](api/openapi.yaml), hand-written and kept in sync with
the views by hand (spec-first, same convention as the Go project): change it
first when adding or changing an endpoint.

## Quick start

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env            # fill DB_*, SECRET_KEY

# Two Postgres roles, same database: an owner role for migrations, a
# restricted role (NOSUPERUSER, NOBYPASSRLS) for the running server, so
# Row-Level Security is actually enforced. See "Tenancy" below.
createdb asgipos_python
psql -d asgipos_python -c "CREATE ROLE asgipos_app LOGIN PASSWORD 'apppass' NOSUPERUSER NOBYPASSRLS;"
psql -d asgipos_python -c "GRANT CONNECT ON DATABASE asgipos_python TO asgipos_app;"
psql -d asgipos_python -c "GRANT USAGE ON SCHEMA public TO asgipos_app;"
psql -d asgipos_python -c "ALTER DEFAULT PRIVILEGES FOR ROLE <owner> IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO asgipos_app;"
psql -d asgipos_python -c "ALTER DEFAULT PRIVILEGES FOR ROLE <owner> IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO asgipos_app;"

DB_ROLE=owner python manage.py migrate
psql -d asgipos_python -c "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO asgipos_app; GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO asgipos_app;"

python manage.py runserver     # http://localhost:8000/health
```

First business: `POST /v1/auth/register` (see `api/openapi.yaml`) creates a
business, its first outlet, a trial entitlement, default expense categories,
and the caller as `owner` — no separate seed command needed.

## Field encryption (`nric`)

Set `DATA_ENCRYPTION_KEY` (`openssl rand -base64 32`) to allow storing
`nric` on a customer. It's encrypted with AES-256-GCM
(`v1:<keyid>:<ciphertext>`, `apps.core.crypt`), never returned by the API
(only `nric_masked`, last 3 characters), never written to the activity log.
Without a key, sending `nric` is a 422. Back the key up separately: without
it, stored values can't be recovered.

## Private file storage

Attachments (service-record photos, expense receipts) are private; clients
only ever get a short-lived signed URL. Images are re-encoded through
Pillow on upload to strip EXIF (including GPS) before the bytes touch disk
or the object store — for either driver. `apps.core.storage.STORAGE_DRIVER`
picks between:

- `local` (default): files under `STORAGE_DIR`, URLs signed with
  `SECRET_KEY` and served by `GET /v1/files/{key}?expires=...&sig=...`.
- `s3`: any S3-compatible store — set `STORAGE_DRIVER=s3` plus
  `STORAGE_S3_ENDPOINT` (blank for real AWS), `STORAGE_S3_REGION`,
  `STORAGE_S3_BUCKET`, `STORAGE_S3_ACCESS_KEY`, `STORAGE_S3_SECRET_KEY`,
  and `STORAGE_S3_PATH_STYLE=true` for MinIO/R2-style endpoints. URLs are
  presigned GETs checked by the object store itself, so `/v1/files/{key}`
  always 404s in this mode. See `.env.example`.

## Layout

```
config/            settings, root urls, wsgi/asgi
apps/
  core/            platform: tenant scope + RLS, JWT auth, access/guard
                   (modules, permissions, role templates, plans), enum
                   fields, public-uuid serializer base, error envelope,
                   idempotency middleware, storage, field encryption
  business/        the tenant root (checkout_flow, commission_base)
  outlet/          outlets
  member/          business_user: membership, role, permissions, outlets
  customer/        customers, subjects (pets/vehicles/...), CSV import
  catalog/         services, products, packages + package components
  team/            team members, commission rate overrides, time off
  appointment/     booking, items, team assignment, schedule-conflict
                   detection (Postgres EXCLUDE constraint)
  checkout/        draft -> pending_payment -> completed | void, items,
                   commission splits, payments/refunds, payment methods
  wallet/          customer wallet ledger, deferred packages + redemption
  stock/           outlet stock balances, movement ledger
  records/         service records + attachments (signed URLs, EXIF strip)
  reminder/        due-date reminders (fields only, no sending)
  expense/         non-routine expenses, categories, void/correct
  attendance/      clock in/out, session caps, auto-close, summaries
  audit/           activity log + its DRF-view writer helper
  report/          read-only cross-module reports
docs/ARCHITECTURE.md   module map, design rationale, what's still missing
api/openapi.yaml       hand-written OpenAPI 3.0 contract (94 paths)
```

Each app follows, loosely: `models.py` (schema, enums as `IntegerChoices`),
`serializers.py` (public-uuid DTOs), `views.py` (thin — parses the request,
calls a service function or the serializer, maps the response),
`services.py` where the business logic is non-trivial enough to want its
own file (checkout, wallet, stock, attendance), and a `migrations/0002_*`
that turns on Row-Level Security (and, for ledger tables, the
append-only trigger) for that app's tables.

## Rules worth knowing

- **Tenancy**: every business table has `business_id`, and forced RLS keyed
  on `current_setting('app.business_id')`, set with `SET LOCAL` once per
  request (`apps.core.tenant.apply_rls`, called from
  `BusinessScopedJWTAuthentication`). The app connects as a role without
  `BYPASSRLS` so this is a real second line of defense, not just app-level
  filtering (`apps.core.managers.TenantManager`). Every policy reads the
  session variable through `NULLIF(current_setting(...), '')` rather than a
  bare cast — Postgres resets a custom GUC to `''` (not NULL) once any
  transaction sets it and ends, which would otherwise break the next
  transaction on a pooled connection. Another tenant's resource is always a
  **404**, never 403.
- **Money** is `Decimal` / decimal strings, never float. Ledgers (wallet
  entries, stock movements, package redemptions, payments, the activity
  log) are append-only, enforced by a Postgres trigger
  (`apps.core.ledger`) — corrections are reversal rows, never edits.
- **Access** is code: `apps.core.access` (modules, permissions, role
  templates, plans+limits) — same rationale as the Go project: this
  changes rarely, is easier to review in a diff, and doesn't need an admin
  UI. Per-member extra grants live in `BusinessUserPermission`.
  `apps.core.guard.Guarded` replays the Action/Query wrapper's order: token
  → entitlement status → module-in-plan → permission → limit
  (`guard.check_limit`) → outlet scope (`TenantQuerySet.outlet_scoped()`).
- **Checkout**: `draft -> pending_payment -> completed | void`. Completion
  needs payments to equal the total; `number` is gapless per outlet/month,
  assigned only at completion. **Void requires refunds first** — all
  payments must already net to zero before a checkout can be voided.
- **Idempotency**: send `Idempotency-Key` on a write; a retry with the
  identical body replays the stored response, a different body is a 422,
  and a retry while the original is still being processed is a 409
  (`apps.core.middleware.IdempotencyMiddleware`). This is in addition to
  the ledger-level `idempotency_key` on wallet entries.
- **Rate limiting**: per-IP on `/v1/auth/login` and `/v1/auth/register`
  (20/min), per-business and per-user everywhere else, both reading the
  limit from the business's plan (`apps.core.throttling`). 429 responses
  carry `Retry-After`.
- **Public ids**: every id the HTTP API accepts or returns is a UUIDv7
  (`apps.core.uuid7`); internal `BigAutoField` primary keys never leave the
  database (`apps.core.serializers.UUIDModelSerializer` /
  `PublicUUIDRelatedField`).
- **Enums** are `SmallIntegerField` + `IntegerChoices` in the database, but
  the API always speaks the lower-case name, never the integer
  (`apps.core.enumfields.EnumField`).

## Testing

```bash
DB_ROLE=owner pytest        # owner role can create/migrate the test DB; see conftest.py
```

`tests/` (112 tests) covers auth (register/login/refresh rotation + reuse
detection), tenant isolation (an app-level check plus a raw-connection test
that proves Postgres RLS itself — not just application code — rejects
cross-tenant reads), the full checkout lifecycle (items → split → payment
→ complete → commission freeze → stock decrement → void-requires-refund →
stock restore), appointment schedule-conflict detection, wallet balance
rules, all three `Idempotency-Key` outcomes, attendance session caps,
activity-log retention, observability (`/metrics`, `X-Request-ID`), CSV
import, service records + EXIF-stripped attachments + signed URLs,
reminders, expense immutability/void/summary, catalog package-component
type-guards, team/member management (invite, permissions, owner
protection), the S3 storage driver, every `apps.report` query (including
the PRD's deposit worked example and a full deferred-package purchase →
redeem → remaining-allowance flow), the `apps.business` profile endpoint
(view-vs-manage permission split), and the `apps.stock`/commission-rate
interaction — a line_type-default commission alongside a tracked-product
stock decrement in the same checkout completion, plus `commission_base`'s
`allocated_value` vs `list_price` behaviour on package redemption,
section 8's `checkout_flow` permission switch (a `team_member` gets no
checkout access under `cashier`, draft-only access without
complete/payment under `provider_draft`), section 7's per-member extra
permission grants (and that granting one revokes any token already
issued for that member), and section 8's ownership rules (a
`provider_draft` team member only reaches drafts they created or are
assigned to, can only delete items they personally added, never gets to
set commission splits, and gets their own item auto-split at
`share_percent=100` — see "Checkout flow ownership" in
`docs/ARCHITECTURE.md`), PRD 15.1's `affected_appointments` warning when
filing team member time off, and PRD 9/15.6's customer `anonymize`/
`export` endpoints. `tests/
test_arch_no_stale_querysets.py` is a static regression guard (see below).
Coverage is deliberately not exhaustive yet — see `docs/ARCHITECTURE.md`
for what's still missing.

Writing this suite caught two real bugs on its first run, both now fixed
(full writeup in `docs/ARCHITECTURE.md`):

- **13 views across 6 apps leaked data across tenants at the application
  level** — each had a `queryset = Model.objects.all()` *class attribute*,
  which runs once at import time, before any tenant scope exists, so
  `TenantManager` never got a chance to filter it. This never actually
  leaked in the running server, because Postgres RLS — the database-level
  second line of defense — was still catching every case; it only leaked
  when a test ran as a role that bypasses RLS (the same way a misconfigured
  `BYPASSRLS` production role would). Fixed by moving each into a
  `get_queryset(self)` method, and guarded against regressing with a test
  that statically scans every view for the pattern.
- **Refresh-token reuse detection didn't survive the request that detected
  it** — the family-wide revoke ran inside the same transaction as the view
  that was about to raise an error, and Django's `ATOMIC_REQUESTS` rolled
  that transaction back, undoing the revoke. Fixed by committing the revoke
  on its own, independent connection in `apps.core.auth_service.
  _revoke_family_immediately`.

## Observability

- `GET /health` liveness, `GET /ready` readiness (DB reachable).
- `GET /metrics` (Prometheus): `http_requests_total` /
  `http_request_duration_seconds` by method, **route template** (never a
  raw path or id), and status class, plus `http_requests_in_flight` and
  the standard Python/process collectors. Set `METRICS_TOKEN` in
  production; without it, only loopback/private-peer requests are served,
  and any request carrying a proxy header (`X-Forwarded-For`/`X-Real-IP`)
  gets 404 rather than being trusted.
- Every request gets an `X-Request-ID` (yours, if you sent one) and one
  structured JSON log line carrying it plus `business_id`
  (`apps.core.observability`).

## Background jobs

There's no job queue (no River/Celery equivalent yet) — two Django
management commands are meant to be invoked by cron instead. Both need
`DB_ROLE=owner` since they operate across every tenant and RLS would
otherwise hide every row:

```bash
# every 5 minutes: close any attendance session open 16+ hours (PRD 15.10)
DB_ROLE=owner python manage.py auto_close_attendance

# daily: anonymise service records past their 60-month retention (PRD 15.6)
DB_ROLE=owner python manage.py retention_sweep             # --dry-run to preview

# daily: delete activity_log rows past the 12-month retention (PRD 5.9)
DB_ROLE=owner python manage.py activity_log_retention      # --dry-run to preview
```

Attendance auto-close also runs inline at clock-in, clock-out, and when the
summary is opened, so the numbers are correct even if the cron entry above
is late or not configured — the periodic job is a backstop, not the only
path.

## What's not built yet

See [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) — kept up to date there
rather than duplicated here. Headline items: fuller test coverage,
observability/metrics, a real job queue (vs. the cron commands above),
activity-log partitioning/retention, and an S3-compatible storage driver.
