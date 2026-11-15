"""Modules, permissions, role templates and plans — written in code, not
tables (PRD section 7: "katalog modul, permission, template role, dan plan
ditulis sebagai struct dan konstanta", because this is a strategic business
decision that changes rarely and a change should go through code review).

Only apps.member.models.BusinessEntitlement (which plan, until when) and
BusinessUserPermission (per-member extra grants/revokes) live in the
database.
"""

from dataclasses import dataclass

# --- Modules ---

MODULE_CORE = "core"
MODULE_BOOKING = "booking"
MODULE_POS = "pos"
MODULE_WALLET = "wallet"
MODULE_PACKAGE = "package"
MODULE_COMMISSION = "commission"
MODULE_INVENTORY = "inventory"
MODULE_RECORDS = "records"
MODULE_REPORT = "report"
MODULE_EXPENSE = "expense"
MODULE_ATTENDANCE = "attendance"

# --- Permissions ---

PERM_BUSINESS_MANAGE = "business.manage"
PERM_USER_MANAGE = "user.manage"
PERM_OUTLET_MANAGE = "outlet.manage"
PERM_CUSTOMER_READ = "customer.read"
PERM_CUSTOMER_WRITE = "customer.write"
PERM_CUSTOMER_EXPORT = "customer.export"
PERM_CATALOG_READ = "catalog.read"
PERM_CATALOG_WRITE = "catalog.write"
PERM_TEAM_READ = "team.read"
PERM_TEAM_WRITE = "team.write"
PERM_AUDIT_READ = "audit.read"
PERM_IMPORT_RUN = "import.run"
PERM_APPOINTMENT_READ = "appointment.read"
PERM_APPOINTMENT_WRITE = "appointment.write"
PERM_CHECKOUT_READ = "checkout.read"
PERM_CHECKOUT_DRAFT = "checkout.draft"
PERM_CHECKOUT_COMPLETE = "checkout.complete"
PERM_CHECKOUT_VOID = "checkout.void"
PERM_PAYMENT_CREATE = "payment.create"
PERM_PAYMENT_REFUND = "payment.refund"
PERM_WALLET_READ = "wallet.read"
PERM_WALLET_TOPUP = "wallet.topup"
PERM_WALLET_ADJUST = "wallet.adjust"
PERM_PACKAGE_READ = "package.read"
PERM_PACKAGE_REDEEM = "package.redeem"
PERM_COMMISSION_READ = "commission.read"
PERM_COMMISSION_MANAGE = "commission.manage"
PERM_STOCK_READ = "stock.read"
PERM_STOCK_RECEIVE = "stock.receive"
PERM_STOCK_ADJUST = "stock.adjust"
PERM_RECORDS_READ = "records.read"
PERM_RECORDS_WRITE = "records.write"
PERM_RECORDS_SHARE = "records.share"
PERM_REPORT_READ = "report.read"
PERM_EXPENSE_READ = "expense.read"
PERM_EXPENSE_WRITE = "expense.write"
PERM_EXPENSE_VOID = "expense.void"
PERM_ATTENDANCE_READ = "attendance.read"
PERM_ATTENDANCE_CLOCK = "attendance.clock"
PERM_ATTENDANCE_MANAGE = "attendance.manage"

CORE_PERMS = {
    PERM_BUSINESS_MANAGE, PERM_USER_MANAGE, PERM_OUTLET_MANAGE,
    PERM_CUSTOMER_READ, PERM_CUSTOMER_WRITE, PERM_CUSTOMER_EXPORT,
    PERM_CATALOG_READ, PERM_CATALOG_WRITE, PERM_TEAM_READ, PERM_TEAM_WRITE,
    PERM_AUDIT_READ, PERM_IMPORT_RUN,
}

PERMISSION_MODULE = {
    **{p: MODULE_CORE for p in CORE_PERMS},
    PERM_APPOINTMENT_READ: MODULE_BOOKING, PERM_APPOINTMENT_WRITE: MODULE_BOOKING,
    PERM_CHECKOUT_READ: MODULE_POS, PERM_CHECKOUT_DRAFT: MODULE_POS,
    PERM_CHECKOUT_COMPLETE: MODULE_POS, PERM_CHECKOUT_VOID: MODULE_POS,
    PERM_PAYMENT_CREATE: MODULE_POS, PERM_PAYMENT_REFUND: MODULE_POS,
    PERM_WALLET_READ: MODULE_WALLET, PERM_WALLET_TOPUP: MODULE_WALLET,
    PERM_WALLET_ADJUST: MODULE_WALLET,
    PERM_PACKAGE_READ: MODULE_PACKAGE, PERM_PACKAGE_REDEEM: MODULE_PACKAGE,
    PERM_COMMISSION_READ: MODULE_COMMISSION, PERM_COMMISSION_MANAGE: MODULE_COMMISSION,
    PERM_STOCK_READ: MODULE_INVENTORY, PERM_STOCK_RECEIVE: MODULE_INVENTORY,
    PERM_STOCK_ADJUST: MODULE_INVENTORY,
    PERM_RECORDS_READ: MODULE_RECORDS, PERM_RECORDS_WRITE: MODULE_RECORDS,
    PERM_RECORDS_SHARE: MODULE_RECORDS,
    PERM_REPORT_READ: MODULE_REPORT,
    PERM_EXPENSE_READ: MODULE_EXPENSE, PERM_EXPENSE_WRITE: MODULE_EXPENSE,
    PERM_EXPENSE_VOID: MODULE_EXPENSE,
    PERM_ATTENDANCE_READ: MODULE_ATTENDANCE, PERM_ATTENDANCE_CLOCK: MODULE_ATTENDANCE,
    PERM_ATTENDANCE_MANAGE: MODULE_ATTENDANCE,
}

ALL_PERMISSIONS = frozenset(PERMISSION_MODULE)

# --- Roles (PRD section 7 "Template role") ---

ROLE_OWNER = "owner"
ROLE_MANAGER = "manager"
ROLE_CASHIER = "cashier"
ROLE_TEAM_MEMBER = "team_member"

_CASHIER_PERMS = {
    PERM_CUSTOMER_READ, PERM_CUSTOMER_WRITE, PERM_CATALOG_READ, PERM_TEAM_READ,
    PERM_APPOINTMENT_READ, PERM_APPOINTMENT_WRITE,
    PERM_CHECKOUT_READ, PERM_CHECKOUT_DRAFT, PERM_CHECKOUT_COMPLETE,
    PERM_PAYMENT_CREATE, PERM_WALLET_READ, PERM_WALLET_TOPUP,
    PERM_PACKAGE_READ, PERM_PACKAGE_REDEEM,
}

_TEAM_MEMBER_BASE_PERMS = {
    PERM_CUSTOMER_READ, PERM_CATALOG_READ, PERM_APPOINTMENT_READ,
    PERM_RECORDS_READ, PERM_RECORDS_WRITE, PERM_ATTENDANCE_CLOCK,
}
_TEAM_MEMBER_PROVIDER_DRAFT_EXTRA = {PERM_CHECKOUT_READ, PERM_CHECKOUT_DRAFT}

ROLE_TEMPLATES = {
    ROLE_OWNER: ALL_PERMISSIONS,
    ROLE_MANAGER: ALL_PERMISSIONS - {PERM_BUSINESS_MANAGE, PERM_USER_MANAGE},
    ROLE_CASHIER: _CASHIER_PERMS,
    ROLE_TEAM_MEMBER: _TEAM_MEMBER_BASE_PERMS,
}


def role_permissions(role: str, *, checkout_flow: str = "cashier") -> frozenset[str]:
    """`checkout_flow` ("cashier" | "provider_draft") only changes what
    `team_member` gets, per PRD section 8.
    """
    perms = set(ROLE_TEMPLATES.get(role, frozenset()))
    if role == ROLE_TEAM_MEMBER and checkout_flow == "provider_draft":
        perms |= _TEAM_MEMBER_PROVIDER_DRAFT_EXTRA
    return frozenset(perms)


# --- Plans (PRD section 7; example values — replace per business decision) ---


@dataclass(frozen=True)
class Limits:
    max_outlets: int
    max_team_members: int
    requests_per_minute: int


@dataclass(frozen=True)
class Plan:
    code: str
    modules: frozenset[str]
    limits: Limits
    price_idr_per_month: int = 0


PLANS = {
    "starter": Plan(
        code="starter",
        modules=frozenset({MODULE_CORE, MODULE_POS, MODULE_BOOKING}),
        limits=Limits(max_outlets=1, max_team_members=5, requests_per_minute=120),
        price_idr_per_month=149_000,
    ),
    "clinic": Plan(
        code="clinic",
        modules=frozenset({
            MODULE_CORE, MODULE_POS, MODULE_BOOKING, MODULE_WALLET, MODULE_PACKAGE,
            MODULE_COMMISSION, MODULE_INVENTORY, MODULE_RECORDS, MODULE_REPORT,
            MODULE_EXPENSE, MODULE_ATTENDANCE,
        }),
        limits=Limits(max_outlets=3, max_team_members=30, requests_per_minute=300),
        price_idr_per_month=399_000,
    ),
}
