"""REST API views for DealerCopilot (/api/v1/copilot/)."""

from rest_framework import generics, serializers, status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsSalesManagerOrAbove, scope_queryset_to_user_dealership
from analytics.copilot_service import run_copilot_query
from analytics.models import CopilotQueryLog
from config.tenancy import resolve_dealership_for_write


class CopilotQueryInputSerializer(serializers.Serializer):
    question = serializers.CharField(required=True, allow_blank=False, max_length=1000)
    constrained_sql = serializers.CharField(required=False, allow_blank=True, default=None)
    dealership_id = serializers.UUIDField(required=False, write_only=True)


class CopilotQueryLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = CopilotQueryLog
        fields = (
            "id",
            "dealership",
            "user",
            "question",
            "path_used",
            "tool_or_query_name",
            "answer",
            "data_used",
            "date_range",
            "query_metadata",
            "limitations",
            "chart_data",
            "created_at",
        )
        read_only_fields = fields


class CopilotQueryView(APIView):
    """POST /api/v1/copilot/query/ — ask natural-language dealership BI questions."""

    permission_classes = [IsSalesManagerOrAbove]
    serializer_class = CopilotQueryInputSerializer

    def post(self, request: Request) -> Response:
        serializer = CopilotQueryInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        dealership = resolve_dealership_for_write(
            request.user,  # type: ignore[arg-type]
            data.get("dealership_id"),
        )
        log = run_copilot_query(
            dealership=dealership,
            user=request.user,  # type: ignore[arg-type]
            question=data["question"],
            constrained_sql=data.get("constrained_sql") or None,
        )
        return Response(CopilotQueryLogSerializer(log).data, status=status.HTTP_200_OK)


class CopilotHistoryView(generics.ListAPIView):
    """GET /api/v1/copilot/history/ — tenant-scoped DealerCopilot query history."""

    permission_classes = [IsSalesManagerOrAbove]
    serializer_class = CopilotQueryLogSerializer

    def get_queryset(self):  # type: ignore[no-untyped-def]
        return scope_queryset_to_user_dealership(
            CopilotQueryLog.objects.order_by("-created_at"),
            self.request.user,  # type: ignore[arg-type]
        )
