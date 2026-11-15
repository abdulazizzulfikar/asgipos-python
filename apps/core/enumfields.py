"""API enums as names, DB columns as SMALLINT — PRD section 6 "Enum sebagai
integer": "JSON di API memakai nama ... bukan angka." Every module's
IntegerChoices enum gets this instead of a hand-rolled label<->value mapper.
"""

from rest_framework import serializers


class EnumField(serializers.ChoiceField):
    """`choices_cls` is a django.db.models.IntegerChoices. Input/output are
    the lower-case names (`"pending_payment"`); the model field stores the
    SMALLINT value.
    """

    def __init__(self, choices_cls, **kwargs):
        self.choices_cls = choices_cls
        kwargs["choices"] = [name for _, name in choices_cls.choices]
        super().__init__(**kwargs)

    def to_internal_value(self, data):
        name = super().to_internal_value(data)
        for value, label in self.choices_cls.choices:
            if label == name:
                return value
        self.fail("invalid_choice", input=data)

    def to_representation(self, value):
        if value in ("", None):
            return None
        for v, label in self.choices_cls.choices:
            if v == int(value):
                return label
        return value
