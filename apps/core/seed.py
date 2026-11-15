"""Reference data (country/business_category/payment_method) — the same
rows `apps.core.migrations.0003_seed_reference_data` inserts via Django's
historical-model RunPython API. This version uses the real models, for
callers outside a migration (currently: `conftest.py`'s autouse fixture,
which re-seeds after a `transaction=True` test truncates these tables).
"""


def seed() -> None:
    from .models import BusinessCategory, Country, PaymentMethod

    for name, currency, code2, code3, phone_code, tz in [
        ("Indonesia", "IDR", "ID", "IDN", "62", "Asia/Jakarta"),
        ("Singapore", "SGD", "SG", "SGP", "65", "Asia/Singapore"),
        ("Malaysia", "MYR", "MY", "MYS", "60", "Asia/Kuala_Lumpur"),
    ]:
        Country.objects.get_or_create(
            code2=code2,
            defaults={"name": name, "currency": currency, "code3": code3,
                      "phone_code": phone_code, "timezone": tz},
        )

    for name in ("salon", "vet", "carwash", "workshop", "skincare"):
        BusinessCategory.objects.get_or_create(name=name)

    for code, name, kind in [
        ("cash", "Cash", 1),
        ("transfer", "Bank transfer", 2),
        ("qris", "QRIS", 2),
        ("card", "Card", 2),
        ("wallet", "Customer wallet", 4),
        ("package", "Package redemption", 5),
    ]:
        PaymentMethod.objects.get_or_create(code=code, defaults={"name": name, "kind": kind})
