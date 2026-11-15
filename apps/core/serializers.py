"""Public-id serialization — README "Public ids (API contract)":
"Every id the HTTP API accepts or returns is a UUIDv7; internal integer ids
never leave the database." This is the Django equivalent of asgipos-go's
`ref.UUIDs` batch translation and DTOs that expose `uuid`, never `id`.
"""

from rest_framework import serializers


class UUIDModelSerializer(serializers.ModelSerializer):
    """Base for every tenant-model serializer: exposes `uuid` as `id`,
    never the internal BigAutoField.
    """

    id = serializers.UUIDField(source="uuid", read_only=True)


class PublicUUIDRelatedField(serializers.SlugRelatedField):
    """A FK rendered/accepted as the related row's `uuid`, not its internal id."""

    def __init__(self, **kwargs):
        kwargs.setdefault("slug_field", "uuid")
        super().__init__(**kwargs)
