from django.http import HttpResponse
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core import access
from apps.core.apperr import NotFound, ValidationFailed
from apps.outlet.models import Outlet

from . import imports


class ImportCustomersView(APIView):
    permission_code = access.PERM_IMPORT_RUN
    write = True

    def post(self, request):
        file = request.FILES.get("file")
        if file is None:
            raise ValidationFailed("file is required", fields={"file": "required"})
        outlet_id = request.query_params.get("outlet_id")
        if not outlet_id:
            raise ValidationFailed("outlet_id query param is required", fields={"outlet_id": "required"})
        try:
            outlet = Outlet.objects.get(uuid=outlet_id)
        except Outlet.DoesNotExist as exc:
            raise NotFound("outlet not found") from exc

        dry_run = request.query_params.get("dry_run", "false").lower() == "true"
        result = imports.import_customers(
            request.business_user.business, outlet, file, dry_run=dry_run
        )
        return Response(result, status=status.HTTP_200_OK)


class ImportSubjectsView(APIView):
    permission_code = access.PERM_IMPORT_RUN
    write = True

    def post(self, request):
        file = request.FILES.get("file")
        if file is None:
            raise ValidationFailed("file is required", fields={"file": "required"})
        dry_run = request.query_params.get("dry_run", "false").lower() == "true"
        result = imports.import_subjects(request.business_user.business, file, dry_run=dry_run)
        return Response(result, status=status.HTTP_200_OK)


class CustomersImportTemplateView(APIView):
    permission_code = None
    write = False

    def get(self, request):
        return HttpResponse(imports.CUSTOMERS_TEMPLATE, content_type="text/csv")


class SubjectsImportTemplateView(APIView):
    permission_code = None
    write = False

    def get(self, request):
        return HttpResponse(imports.SUBJECTS_TEMPLATE, content_type="text/csv")
