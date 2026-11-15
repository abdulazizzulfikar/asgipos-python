from django.db import migrations


def seed(apps, schema_editor):
    Country = apps.get_model("core", "Country")
    BusinessCategory = apps.get_model("core", "BusinessCategory")
    PaymentMethod = apps.get_model("core", "PaymentMethod")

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

    # kind: 1=cash, 2=manual, 3=gateway, 4=stored_value, 5=other
    for code, name, kind in [
        ("cash", "Cash", 1),
        ("transfer", "Bank transfer", 2),
        ("qris", "QRIS", 2),
        ("card", "Card", 2),
        ("wallet", "Customer wallet", 4),
        ("package", "Package redemption", 5),
    ]:
        PaymentMethod.objects.get_or_create(code=code, defaults={"name": name, "kind": kind})


def unseed(apps, schema_editor):
    pass  # reference data: leave in place on rollback


class Migration(migrations.Migration):
    dependencies = [("core", "0002_initial")]
    operations = [migrations.RunPython(seed, unseed)]
