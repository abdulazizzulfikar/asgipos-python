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

## Checkout flow ownership (PRD section 8)

`business.checkout_flow` switches a `team_member`'s *role-template*
permissions (`apps.core.access.role_permissions`): none at all under
`cashier`, `checkout.read`/`checkout.draft` (never `checkout.complete` or
`payment.create`) under `provider_draft`. That's a static permission
check — PRD section 8 also has a second, *data-dependent* layer that the
PRD deliberately keeps out of `Guarded` ("Aturan kepemilikan dan alur
adalah aturan domain di dalam Action, karena bergantung pada data"),
implemented in `apps.checkout.services`/`apps.checkout.views` instead:

- A draft is "theirs" (`services.is_owned_by_team_member`) if they created
  it, or they're assigned via `appointment_item_team_member` to the
  appointment it's linked to. `CheckoutListCreateView`/`CheckoutDetailView`
  apply the same test as a queryset filter (`services.scope_to_own_drafts`)
  for `GET`, and every item/transition/payment endpoint shares one lookup
  (`_get_checkout`) that applies it too — a team member reaching for
  someone else's draft gets the same 404 as a checkout outside their
  outlet, not a 403, so existence isn't leaked either way.
- Deleting an item is stricter still: a team member may only delete an
  item *they personally added* (`item.created_by`), even on a draft
  that's otherwise theirs.
- Commission splits (`PUT .../team-members`) stay cashier/manager-only in
  both `checkout_flow` values — a team member gets `403 PermissionDenied`
  regardless of ownership.
- An item a team member adds themselves auto-creates its own
  `checkout_item_team_member` row at `share_percent=100`
  (`services.auto_assign_team_member`); the cashier can still change the
  split before completion, same as any other item.
- Every item add/delete by a team member is recorded to `activity_log`
  (`checkout_item.create_by_team_member` / `checkout_item.
  delete_by_team_member`) — the PRD calls this out specifically for
  team-member actions; other roles' item writes aren't logged (no PRD
  requirement to).

One related piece the public API still can't do: there's no way to link
a `Checkout` to an `Appointment` at creation time (`CheckoutSerializer`
has no `appointment_id` field), so the "assigned via appointment" half of
the ownership test above is implemented correctly but currently
unreachable through the API — only the "they created it" half ever
fires today.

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

## What's done in the third pass

- **Rate limiting** (PRD 9: "Berlapis: IP untuk endpoint publik, lalu per
  user dan bisnis menurut limit plan") — `apps.core.throttling`: per-IP on
  `/v1/auth/register` and `/v1/auth/login` (`AuthRateThrottle`, 20/min),
  per-business and per-user everywhere else (`BusinessRateThrottle`,
  `UserPlanRateThrottle`), both reading the limit from the business's plan
  or `limits_override` rather than a fixed setting. DRF's built-in 429 +
  `Retry-After` comes for free. Verified live: 21st login attempt in a
  minute gets 429 with `Retry-After` set.
- **Idempotency "still processing" 409** — the PRD's third case is now
  real: `BusinessIdempotencyRecord.status_code` is nullable, and
  `apps.core.idempotency.claim()` atomically inserts a `status_code=NULL`
  placeholder (unique on business+key) before the view runs. A concurrent
  request with the same key sees that placeholder and gets 409; `finish()`
  fills in the real response on success, `abandon()` deletes the
  placeholder on a non-2xx or an exception so a retry isn't stuck forever.
  Verified live for all three outcomes (replay, 422 mismatch, 409 still-
  processing).
- **Service-record retention** (PRD 15.6) —
  `python manage.py retention_sweep` (needs `DB_ROLE=owner`, cross-tenant):
  60 months since the subject's last visit (latest appointment item or
  completed checkout referencing that subject; falls back to the record's
  own `created_at` if it has no subject or visit). Hard-deletes attachments
  first (file, then row — a storage failure skips that record so the next
  run retries it), then anonymises the record (title `Redacted`, body and
  attributes wiped, soft-deleted) and writes an `actor_type=system` activity
  log entry. `--dry-run` reports without writing. Verified live by
  backdating a record's computed last-visit date and running the sweep.
- **Attendance auto-close as a periodic job** —
  `python manage.py auto_close_attendance` (needs `DB_ROLE=owner`) is the
  "every 5 minutes" cron entry the PRD asks for, on top of the inline
  opportunistic call at clock-in/clock-out/summary that was already there.

Suggested cron (adjust the Python/manage.py paths):
```
*/5 * * * * cd /path/to/asgipos-python && DB_ROLE=owner .venv/bin/python manage.py auto_close_attendance
0 3 * * *   cd /path/to/asgipos-python && DB_ROLE=owner .venv/bin/python manage.py retention_sweep
```

## What's done in the fourth pass: a test suite, and two real bugs it found

Added `pytest` + `pytest-django` (`DB_ROLE=owner pytest` — see `conftest.py`
for why) and ~40 tests under `tests/`: auth, tenant isolation (app-level
and a raw-connection RLS test), the full checkout lifecycle, appointment
scheduling conflicts, wallet, idempotency, and attendance. Writing them
surfaced two genuine bugs, now fixed:

1. **Unfiltered querysets from `queryset = Model.objects.all()` class
   attributes.** That expression runs exactly once, at import time, before
   any request (and therefore before `apps.core.tenant`'s contextvar scope)
   exists — `TenantManager.get_queryset()` only adds the `business_id`
   filter if a scope is already active at the moment `.all()` runs, so a
   class-attribute queryset is permanently unfiltered. This was silently
   broken in **13 views across 6 apps** (outlet, customer, catalog, expense,
   member, team, reminder) — the fix is a `get_queryset(self)` *method*
   instead, built fresh every request. Confirmed with a failing test
   (business B could fetch business A's customer by id) before the fix.
   **This never leaked data in the running dev/prod server**, because RLS —
   the database-level second line of defense — was still catching every
   case (confirmed live, same scenario, 404 as expected); it only leaked
   when tests ran as the `DB_ROLE=owner` role, which bypasses RLS like a
   production role with `BYPASSRLS` would. That's the entire point of
   defense-in-depth, demonstrated by accident. `tests/
   test_arch_no_stale_querysets.py` now statically scans every
   `apps/*/views.py` for this exact pattern so it can't come back silently.
2. **Refresh-token reuse detection didn't survive the request that detected
   it.** `rotate_refresh_token`'s family-wide revoke ran inside the same
   DB transaction as the view that was about to raise an error — and
   `ATOMIC_REQUESTS` rolls back a request's entire transaction when the
   view raises, undoing the revoke along with it. So presenting the
   *second* token in an already-detected-reused family would still work.
   Fixed in `apps.core.auth_service._revoke_family_immediately`: the revoke
   now runs on its own, separate, autocommitting connection, so it survives
   regardless of how the ambient request's transaction ends. (`refresh_
   token` has no `business_id`/RLS, so no tenant-scoping dance is needed
   for that connection.) Verified live with `transaction=True,
   serialized_rollback=True` (needed so the test's requests are genuinely
   separate commits, matching production — the default rollback-per-test
   fixture would have hidden this bug too, the same way `DB_ROLE=owner`
   hid bug 1).

## Activity-log retention (PRD 5.9)

`python manage.py activity_log_retention` (needs `DB_ROLE=owner`): deletes
`activity_log` rows past the 12-month retention window. asgipos-go
partitions the table monthly and drops old partitions (a DDL op that never
touches the `ledger_immutable` trigger); without partitioning here, the
command instead briefly `ALTER TABLE ... DISABLE/ENABLE TRIGGER`s around a
single `DELETE` statement — the one deliberate, narrow exception to
"ledger rows are never deleted." `--dry-run` to preview, `--months` to
override the window. Add to the cron table in README.md alongside the
other two jobs.

## Observability

`apps.core.observability` + `RequestIDMiddleware` (mirrors the Go README's
"Observability" section):

- `GET /metrics` — Prometheus text exposition (`http_requests_total` /
  `http_request_duration_seconds` by method + **route template** (never a
  raw path or id — an unbounded id as a label cardinality-bombs
  Prometheus and leaks which resources exist) + status class,
  `http_requests_in_flight`, plus the usual Python/process collectors).
  Protected the same way as the Go server: a `METRICS_TOKEN` bearer token
  if set, otherwise loopback/private-peer-only — and any request carrying
  a proxy header (`X-Forwarded-For`/`X-Real-IP`) is refused with 404
  rather than trusted, since an unset token means no proxy has been
  configured to own/strip those headers yet.
- Every request gets an `X-Request-ID` (echoed back if the caller sent
  one), and one structured JSON log line (`apps.core.observability.
  JSONFormatter` — real `json.dumps`, not `%`-string interpolation into a
  JSON-shaped template, so a quote or newline in a message can't produce
  invalid JSON) carrying it plus `business_id` (the tenant contextvar, not
  `request.business_user` — DRF's `APIView` wraps the Django
  `HttpRequest` in its own `rest_framework.Request` and sets
  `business_user` on *that*, invisible to a plain Django middleware
  holding the original request).
- No Sentry/error-tracking integration (the Go server's exists and scrubs
  PII before sending) — not built here.

## Storage drivers

`apps.core.storage` is a small driver interface (`save`, `sign_url`,
`delete`, plus `new_storage_key`) behind module-level functions, so
switching drivers is a `STORAGE_DRIVER` setting, not a code change:

- `local` (default): file on disk under `STORAGE_DIR`; `sign_url()`
  returns this project's own HMAC-signed `/v1/files/{key}` link, checked
  by `apps.core.views.serve_file`.
- `s3`: any S3-compatible store (`STORAGE_S3_*` settings, `boto3`).
  `sign_url()` returns a real presigned S3 GET, checked by the object
  store itself — `serve_file` always 404s under this driver, matching the
  Go server's README exactly ("answers 404 in this mode").

Both drivers run the same `_prepare_bytes()` EXIF-stripping step before
the bytes ever reach disk or the object store (`tests/test_storage.py`
confirms this against a mocked S3 bucket via `moto`, same assertion as the
local-driver test in `tests/test_records.py`). `apps.records.management.
commands.retention_sweep` deletes attachments through `storage.delete()`
rather than touching the filesystem directly, so it works under either
driver unchanged.

## What's still not built

- **A real job queue** — the three management commands above are meant to be
  cron-invoked, not a River/Celery-style queue with retry and failure
  tracking; that's still a gap if this needs to run somewhere without cron
  (e.g. a container platform without a sidecar scheduler).
- **Field encryption** (`apps.core.crypt`) exists but `DATA_ENCRYPTION_KEY`
  is unset by default — storing `nric` is refused (422) until it's
  configured, same behaviour as the Go server.
- **Test coverage is still partial** — now 112 tests (tenth pass: PRD
  15.1's `affected_appointments` warning on `POST /v1/team/time-off` — was
  a stale TODO stub ("wired once apps.appointment exists") even though
  `apps.appointment` has existed since early in the project; now queries
  `AppointmentItemTeamMember` for a real overlap, excluding cancelled
  appointments, without blocking the time off itself. Also PRD 9/15.6's
  customer `anonymize`/`export` endpoints, previously untested. Still a
  known, undone TODO of the same shape: `AnonymizeCustomerView`'s
  `retained` list is hardcoded to empty — it's meant to report bills,
  ledgers, or service records still inside their mandatory retention
  window (PRD 15.6: 60 months since a subject's last visit) that
  anonymizing a customer doesn't touch, but nothing queries
  `apps.checkout`/`apps.wallet`/`apps.records` for those yet; eighth pass: PRD
  section 8's `checkout_flow` flag — `team_member` gets no checkout access
  at all under `cashier`, but `checkout.read`/`checkout.draft` without
  `checkout.complete`/`payment.create` under `provider_draft`; and PRD
  section 7's per-member extra permission grants via `PUT /v1/members/
  {id}/permissions`, including that granting bumps `perm_version` and
  immediately revokes any token already issued for that membership; ninth
  pass: PRD section 8's ownership rules, which the eighth pass had found
  entirely unimplemented and are now built — see below).
  Earlier passes — fourth pass: tenant
  isolation, checkout, appointment conflicts, wallet, idempotency,
  attendance, activity-log retention, observability; fifth pass: records +
  EXIF-stripped attachments, reminders, expense (void/immutability/summary
  split), CSV import (dry-run, errors, re-import skip, subject linking),
  catalog (package component type-guards), team/member management,
  S3-compatible storage driver against a mocked bucket; sixth pass: every
  remaining `apps.report` query — sales, cash (PRD 10's DP worked example),
  open-deposits, commissions (void-exclusion), performance, voids-refunds,
  and deferred-package purchase/redeem/remaining-allowance; seventh pass:
  `apps.business` profile GET/PATCH (view-vs-manage permission split,
  checkout_flow/commission_base persistence) and the `apps.stock`/
  commission-rate interaction — a line_type-default commission computed
  correctly alongside a tracked-product stock decrement in the same
  `complete_checkout()` transaction, plus `business.commission_base`'s
  `allocated_value` vs `list_price` behaviour on a package-redemption
  line). Found two more issues while writing the sixth pass, both fixed:
  1. There was no HTTP endpoint to purchase a `deferred` package — only
     `apps.wallet.services.purchase_deferred_package()` existed, never
     wired to a view, so `/v1/customers/{id}/packages` and package
     redemption were unreachable through the real API. Added `POST
     /v1/customers/{id}/packages` (merged into the existing
     `CustomerPackageListCreateView`); its components come from the
     package's own `PackageComponent` rows, the same catalog definition
     `immediate` packages are expanded from at checkout.
  2. `PerformanceReportView`'s `sales_amount` came out as e.g.
     `"200000.000000"` instead of `"200000.00"` — the `share_percent /
     Decimal("100")` division left extra precision that every other
     report's DB-level `NUMERIC(12,2)` aggregation doesn't have. Fixed by
     quantizing to 2 decimal places before serializing.
  Also found one more pre-existing inconsistency: `apps.catalog.
  serializers`' `validate()` methods raise DRF's own `serializers.
  ValidationError` (400) instead of the `apps.core.apperr.ValidationFailed`
  (422) convention used for domain checks elsewhere — noted in
  `tests/test_catalog.py`, not yet reconciled project-wide.
  Found one real bug while writing the seventh pass, fixed: `business.
  commission_base` (`list_price` default / `allocated_value`) was modeled
  on the `Business` model and exposed through the profile API, but nothing
  in `apps.checkout.services.complete_checkout()` ever read it — every
  line's commission was based on `unit_price` regardless of the setting,
  so `allocated_value` businesses got zero commission on every
  package-redemption line (its `unit_price` is 0; the customer already
  paid when they bought the package). Added `_commission_unit_price()`,
  which looks up the redeemed package item's `allocated_unit_value`
  (PRD 5.4) when `commission_base=allocated_value`, falling back to
  `unit_price` for every non-redemption line and for the `list_price`
  default — see `tests/test_commission_base.py`.
