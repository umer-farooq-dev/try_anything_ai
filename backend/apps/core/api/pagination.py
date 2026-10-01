from urllib.parse import parse_qs, urlparse

from rest_framework.pagination import CursorPagination as DRFCursorPagination
from rest_framework.response import Response


class CursorPagination(DRFCursorPagination):
    """`?cursor=&limit=` (max 60) → `{results, next_cursor, has_more}` (docs/05 §1.4)."""

    page_size = 24
    max_page_size = 60
    page_size_query_param = "limit"
    ordering = "-id"

    def get_ordering(self, request, queryset, view):
        """A view may set `cursor_ordering` per request (e.g. by `?sort=`)."""
        return getattr(view, "cursor_ordering", None) or super().get_ordering(request, queryset, view)

    def get_paginated_response(self, data):
        next_link = self.get_next_link()
        next_cursor = parse_qs(urlparse(next_link).query).get(self.cursor_query_param, [None])[0] if next_link else None
        return Response({"results": data, "next_cursor": next_cursor, "has_more": bool(self.has_next)})

    def get_paginated_response_schema(self, schema):
        return {
            "type": "object",
            "required": ["results", "next_cursor", "has_more"],
            "properties": {
                "results": schema,
                "next_cursor": {"type": "string", "nullable": True},
                "has_more": {"type": "boolean"},
            },
        }
