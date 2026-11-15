from rest_framework.generics import RetrieveUpdateAPIView

from apps.core import access

from .serializers import BusinessSerializer


class BusinessView(RetrieveUpdateAPIView):
    """GET/PATCH /v1/business — needs `business.manage` to PATCH."""

    serializer_class = BusinessSerializer
    permission_code = access.PERM_BUSINESS_MANAGE
    write = False  # overridden per-method below

    def get_object(self):
        return self.request.business_user.business

    def get_permissions(self):
        self.write = self.request.method not in ("GET", "HEAD", "OPTIONS")
        if self.request.method in ("GET", "HEAD", "OPTIONS"):
            # Any authenticated member can view their own business profile.
            self.permission_code = None
        else:
            self.permission_code = access.PERM_BUSINESS_MANAGE
        return super().get_permissions()
