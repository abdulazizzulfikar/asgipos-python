from django.utils import timezone
from rest_framework import status
from rest_framework.generics import (
    ListCreateAPIView,
    RetrieveUpdateDestroyAPIView,
)
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core import access
from apps.core.apperr import NotFound

from .models import Customer, CustomerSubject
from .serializers import CustomerSerializer, CustomerSubjectSerializer


class CustomerListCreateView(ListCreateAPIView):
    serializer_class = CustomerSerializer

    def get_queryset(self):
        return Customer.objects.all().order_by("-id")

    def get_permissions(self):
        self.permission_code = access.PERM_CUSTOMER_READ if self.request.method == "GET" else access.PERM_CUSTOMER_WRITE
        self.write = self.request.method != "GET"
        return super().get_permissions()

    def perform_create(self, serializer):
        serializer.save(business=self.request.business_user.business)

        from apps.audit.helpers import log_write

        log_write(self.request, serializer.instance, "customer.create")


class CustomerDetailView(RetrieveUpdateDestroyAPIView):
    serializer_class = CustomerSerializer
    lookup_field = "uuid"
    lookup_url_kwarg = "id"

    def get_queryset(self):
        return Customer.objects.all()

    def get_permissions(self):
        self.permission_code = access.PERM_CUSTOMER_READ if self.request.method == "GET" else access.PERM_CUSTOMER_WRITE
        self.write = self.request.method != "GET"
        return super().get_permissions()

    def perform_update(self, serializer):
        serializer.save()

        from apps.audit.helpers import log_write

        log_write(self.request, serializer.instance, "customer.update")

    def perform_destroy(self, instance):
        instance.deleted_at = timezone.now()
        instance.save(update_fields=["deleted_at"])

        from apps.audit.helpers import log_write

        log_write(self.request, instance, "customer.delete")

    def destroy(self, request, *args, **kwargs):
        super().destroy(request, *args, **kwargs)
        return Response(status=status.HTTP_204_NO_CONTENT)


class SubjectListCreateView(ListCreateAPIView):
    serializer_class = CustomerSubjectSerializer

    def get_permissions(self):
        self.permission_code = access.PERM_CUSTOMER_READ if self.request.method == "GET" else access.PERM_CUSTOMER_WRITE
        self.write = self.request.method != "GET"
        return super().get_permissions()

    def _customer(self):
        try:
            return Customer.objects.get(uuid=self.kwargs["customer_id"])
        except Customer.DoesNotExist as exc:
            raise NotFound("customer not found") from exc

    def get_queryset(self):
        return CustomerSubject.objects.filter(customer=self._customer())

    def perform_create(self, serializer):
        customer = self._customer()
        serializer.save(business=customer.business, customer=customer)

        from apps.audit.helpers import log_write

        log_write(self.request, serializer.instance, "customer_subject.create")


class SubjectDetailView(RetrieveUpdateDestroyAPIView):
    serializer_class = CustomerSubjectSerializer
    lookup_field = "uuid"
    lookup_url_kwarg = "id"

    def get_queryset(self):
        return CustomerSubject.objects.all()

    def get_permissions(self):
        self.permission_code = access.PERM_CUSTOMER_READ if self.request.method == "GET" else access.PERM_CUSTOMER_WRITE
        self.write = self.request.method != "GET"
        return super().get_permissions()

    def perform_update(self, serializer):
        serializer.save()

        from apps.audit.helpers import log_write

        log_write(self.request, serializer.instance, "customer_subject.update")

    def perform_destroy(self, instance):
        instance.deleted_at = timezone.now()
        instance.save(update_fields=["deleted_at"])

        from apps.audit.helpers import log_write

        log_write(self.request, instance, "customer_subject.delete")

    def destroy(self, request, *args, **kwargs):
        super().destroy(request, *args, **kwargs)
        return Response(status=status.HTTP_204_NO_CONTENT)


class AnonymizeCustomerView(APIView):
    """POST /v1/customers/{id}/anonymize — PRD 9/15.6 data-subject deletion.

    Records still under mandatory retention (bills/ledgers; service records
    inside the retention window, once apps.records exists) are kept and
    reported back with a reason, never silently dropped.
    """

    permission_code = access.PERM_CUSTOMER_WRITE
    write = True

    def post(self, request, id):
        try:
            customer = Customer.objects.get(uuid=id)
        except Customer.DoesNotExist as exc:
            raise NotFound("customer not found") from exc

        customer.first_name = "Redacted"
        customer.last_name = ""
        customer.email = None
        customer.phone_number = ""
        customer.nric_encrypted = None
        customer.is_active = False
        customer.save()

        CustomerSubject.objects.filter(customer=customer).update(
            name="Redacted", identifier="", attributes={}
        )

        from apps.audit.services import log

        log(
            business=customer.business, action="customer.anonymize", entity_type="customer",
            entity_id=customer.id, entity_label=str(customer.uuid), actor_business_user=request.business_user,
        )

        return Response({
            "anonymized": True,
            "retained": [
                # Populated once checkout/wallet/records exist: bills, ledgers,
                # and service records still inside their retention window.
            ],
        })


class ExportCustomerView(APIView):
    """GET /v1/customers/{id}/export — data-subject access request."""

    permission_code = access.PERM_CUSTOMER_EXPORT
    write = False

    def get(self, request, id):
        try:
            customer = Customer.objects.get(uuid=id)
        except Customer.DoesNotExist as exc:
            raise NotFound("customer not found") from exc

        return Response({
            "customer": CustomerSerializer(customer).data,
            "subjects": CustomerSubjectSerializer(
                CustomerSubject.objects.filter(customer=customer), many=True
            ).data,
        })
