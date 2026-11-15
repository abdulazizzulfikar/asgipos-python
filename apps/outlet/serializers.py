from apps.core.serializers import UUIDModelSerializer

from .models import Outlet


class OutletSerializer(UUIDModelSerializer):
    class Meta:
        model = Outlet
        fields = ["id", "name", "address_line_1", "address_line_2", "address_line_3", "timezone"]
