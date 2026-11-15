from rest_framework.pagination import CursorPagination as DRFCursorPagination


class CursorPagination(DRFCursorPagination):
    """Cursor pagination on `-id` (PRD: "Paginasi kursor, bukan offset").

    Query params are `limit` and `cursor`, matching api/openapi.yaml.
    """

    page_size_query_param = "limit"
    max_page_size = 200
    ordering = "-id"
    cursor_query_param = "cursor"
