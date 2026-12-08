"""Standard API pagination classes."""

from rest_framework.pagination import PageNumberPagination


class StandardResultsSetPagination(PageNumberPagination):
    """Consistent page-number pagination for all list endpoints."""

    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 100
