# asgipos-python — architecture

Django + DRF rebuild of `asgipos-go` (a Go/Gin/pgx multi-tenant POS & booking
API). Not a literal translation — same database shape and business rules,
re-expressed in Django idioms. Source of truth for every rule mentioned here:
the PRD at `~/Downloads/PRD — Service POS & Booking SaaS (Backend API Go).md`
and the Go implementation at `../asgipos-go` (its README documents several
decisions not in the PRD prose — public-id-only API, module boundaries, etc).

## Module (app) map

Each `internal/<module>` in the Go project became one Django app of the same
name, in the same migration-dependency order (PRD section 11):

| Go module | Django app | Status |
|---|---|---|
| platform/{tenant,access,guard,...} | `apps.core` | done (foundation) |
| business | `apps.business` | done (profile GET/PATCH) |
| outlet | `apps.outlet` | done (CRUD) |
| member | `apps.member` | done (list/invite/update/permissions) |
| customer | `apps.customer` | done (CRUD, subjects, anonymize, export) |
| team | `apps.team` | done (members, time-off, commission rates, availability) |
| catalog | `apps.catalog` | done (items, package components) |
| appointment | `apps.appointment` | done (booking, items, team assignment, EXCLUDE conflict check) |
| checkout | `apps.checkout` | done (draft→pending→completed/void, items, splits, payments, refunds, commission freeze, payment methods) |
| wallet | `apps.wallet` | done (ledger top-up/spend/refund/adjust, deferred packages + redemption) |
| stock | `apps.stock` | done (receive/adjust, auto sale-on-complete, reversal-on-void) |
| records | `apps.records` | done (service records, attachments via signed URLs, sharing) |
| reminder | `apps.reminder` | done (fields-only, due-reminders list) |
| expense | `apps.expense` | done (categories seeded on signup, record/void, receipts, summary) |
| attendance | `apps.attendance` | done (clock in/out, 3-session cap, EXCLUDE no-overlap, 16h auto-close, summary) |
| audit | `apps.audit` | partial — model + writer + `/v1/activity` done; only wired into checkout complete/void, payment refund, customer anonymize so far (extending to every write action is the main remaining gap) |
| report | `apps.report` | done (sales, cash, open deposits, commissions, performance, stock, stock-expiry, packages, wallet, voids/refunds) |

All 17 apps now have models, migrations (with RLS + ledger-immutability
triggers where applicable), serializers, views and URLs, and have been
smoke-tested against a real Postgres database end-to-end (register → login
→ outlet/catalog/team setup → appointment with conflict detection →
checkout → payment → completion with commission + stock side-effects →
refund → void with stock restoration → wallet top-up → attendance → expense
→ reports/activity log).

## Multi-tenancy (PRD section 4 "Isolasi tenant")

Two layers, same as Go:

1. **Application-level**: `apps.core.tenant` holds a `Scope(business_id,
   outlet_ids)` in a contextvar, set by `BusinessScopedJWTAuthentication`.
   `apps.core.managers.TenantManager` (every `TenantModel`'s default
   `objects`) filters every query by it automatically.
2. **Database-level (the real backstop)**: every tenant table has forced Row
   Level Security (`apps.core.rls.enable_rls`, used from each app's
   migrations) keyed on `current_setting('app.business_id')`, set with `SET
   LOCAL` per request (`apps.core.tenant.apply_rls`). The Django app
   connects as a restricted Postgres role (`asgipos_app` — NOSUPERUSER,
   NOBYPASSRLS) for this to mean anything; `manage.py migrate` needs the
   owner role (`DB_ROLE=owner`, see `.env.example`). A superuser role
   silently bypasses RLS entirely — don't run the server as one.

`business_user` has a "tenant_or_self" policy instead (matches Go migration
00023): membership must be resolvable by `user_id` before any business is
known yet (login, register, switch-business).

Cross-tenant access is always a 404, never 403 (PRD section 7) — confirmed
by `apps/customer` returning `{"error":{"code":"not_found",...}}` for
another business's customer id, not a permission error.

## Access control (PRD section 7)

`apps.core.access` is the code-only catalog (modules, permissions, role
templates, plans+limits) — same design rationale as Go's
`internal/platform/access`: this changes rarely, is easier to review in
code, and doesn't need an admin UI. `apps.core.guard.Guarded` is the DRF
permission class that replays the Go Action/Query wrapper's order:
token → entitlement status → module-in-plan → permission (role ∪
`BusinessUserPermission` grants) → limit (`guard.check_limit`) → outlet
scope (`TenantQuerySet.outlet_scoped()`, not yet used by any view — wire it
in once an outlet-scoped module, e.g. `appointment`, exists).

## Public API contract

Every id in the HTTP API is the row's `uuid` (v7, `apps.core.uuid7`); the
internal `BigAutoField` id never leaves the database (matches the Go
README's "Public ids" section exactly). `apps.core.serializers.
UUIDModelSerializer` and `PublicUUIDRelatedField` are the two building
blocks every module's serializers should use for this.

Errors are a uniform envelope (`apps.core.exceptions.
error_envelope_exception_handler`): `{"error": {"code", "message",
"fields"}}`. Enums are DB `SmallIntegerField` + `IntegerChoices`, but the API
always speaks names (`apps.core.enumfields.EnumField`), never the integer —
PRD section 6 "Enum sebagai integer".

## What's done since the first pass

- **Idempotency-Key** (PRD 15.5) on tenant write endpoints:
  `apps.core.middleware.IdempotencyMiddleware` + `BusinessIdempotencyRecord`.
  Same key + same body replays the stored response; same key + different
  body is a 422. Fixed in the process: Postgres resets a custom session GUC
  to `''` (not NULL) once any transaction sets it and ends — every RLS
  policy now reads it through `NULLIF(current_setting(...), '')` instead of
  a bare cast (`apps.core.rls`), which was a latent bug independent of this
  feature (would have surfaced under any connection pooling).
- **CSV import** (PRD 15.4) — `apps.customer.imports` /
  `POST /v1/imports/customers` and `/v1/imports/subjects`, `dry_run=true`,
  5,000-row cap, safe to re-run (existing `external_ref` rows are skipped
  and reported), one activity_log entry per import, `GET
  /v1/imports/{customers|subjects}/template`.
- **EXIF/GPS stripping on image upload** (PRD 9) — `apps.core.storage.save`
  re-encodes JPEG/PNG/WEBP/TIFF uploads through Pillow before writing to
  disk, dropping all metadata; verified end-to-end (uploaded a JPEG with
  GPS EXIF, downloaded it back, confirmed empty EXIF).
- **Wider activity-log coverage** — `apps.audit.helpers.log_write` is now
  called from outlet/customer/customer_subject/catalog_item/team_member/
  commission_rate/team_member_time_off CRUD, member invite/update/set-
  permissions, appointment create/status-change/item add-delete, wallet
  adjust/refund, expense create/update/void, and attendance adjust — on top
  of the original checkout complete/void, payment refund, and customer
  anonymize. Deliberately NOT logged: stock receive/adjust, wallet top-up,
  and attendance clock-in/out — these write their own ledger/attendance row
  already, so the ledger itself is the audit trail; logging them again
  would just be noise.

## API contract

`api/openapi.yaml` is the hand-written OpenAPI 3.0 spec for the full HTTP
contract (94 paths, matching asgipos-go's spec-first convention — see its
README "Spec-first"). Validated with `openapi-spec-validator`. Covers
every route built so far: auth, me, business, outlets, members, customers
+ CSV import, catalog, team + time-off + commission rates, appointments,
checkouts + payments, wallet + packages, stock, records, reminders,
expenses, attendance, activity log, reports, and the private-file signed-URL
endpoint. Update this file first when adding or changing an endpoint, same
discipline as the Go project.

## What's still not built

- **Activity-log partitioning** — asgipos-go partitions `activity_log`
  monthly for its 12-month retention job (PRD 5.9); here it's a single
  table, so retention would need a periodic `DELETE WHERE created_at <
  cutoff` job instead of `DROP PARTITION`.
- **OpenAPI spec**, **rate limiting**, **observability/metrics**, and
  **background jobs** (attendance auto-close is run inline opportunistically
  instead of a periodic worker — see `apps.attendance.services.
  auto_close_stale_sessions` — which satisfies the PRD's correctness
  requirement but not its "every 5 minutes" cadence; same for service-record
  retention, which has no implementation at all yet).
- **Field encryption** (`apps.core.crypt`) exists but `DATA_ENCRYPTION_KEY`
  is unset by default — storing `nric` is refused (422) until it's
  configured, same behaviour as the Go server.
- **S3-compatible storage driver** — only the `local` driver (signed URLs via
  HMAC, file on disk under `STORAGE_DIR`) exists.
- **Idempotency "still processing" 409** — the PRD's third case (same key,
  request still in flight) isn't implemented; only replay-on-match and
  422-on-mismatch are.
