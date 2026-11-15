from django.http import Http404
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler

from .apperr import AppError


def error_envelope_exception_handler(exc, context):
    """Uniform error format from PRD section 11:
    {"error": {"code": "validation_failed", "message": "...", "fields": {...}}}
    """
    response = drf_exception_handler(exc, context)
    if response is None:
        return None

    if isinstance(exc, AppError):
        code = exc.code
        fields = exc.fields
        message = str(exc.detail)
    elif isinstance(exc, Http404):
        code = "not_found"
        fields = {}
        message = "resource not found"
    elif isinstance(exc, ValidationError):
        code = "validation_failed"
        fields = response.data if isinstance(response.data, dict) else {}
        message = "validation failed"
    elif isinstance(exc, APIException):
        code = getattr(exc, "default_code", "error")
        fields = {}
        message = str(exc.detail) if hasattr(exc, "detail") else str(exc)
    else:
        code = "error"
        fields = {}
        message = str(exc)

    response.data = {"error": {"code": code, "message": message, "fields": fields}}
    return response
