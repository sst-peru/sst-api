import django_filters
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, viewsets
from rest_framework.exceptions import PermissionDenied

from .models import AuditLog


class AuditLogSerializer(serializers.ModelSerializer):
    action_display = serializers.CharField(source="get_action_display", read_only=True)

    class Meta:
        model = AuditLog
        fields = (
            "id", "created_at", "user", "user_label", "action", "action_display", "resource",
            "object_id", "object_repr", "changes", "ip",
        )


class AuditLogFilter(django_filters.FilterSet):
    desde = django_filters.DateFilter(field_name="created_at", lookup_expr="date__gte")
    hasta = django_filters.DateFilter(field_name="created_at", lookup_expr="date__lte")

    class Meta:
        model = AuditLog
        fields = ("action", "user", "resource", "desde", "hasta")


@extend_schema(tags=["Auditoría"])
class AuditLogViewSet(viewsets.ReadOnlyModelViewSet):
    """Registro de auditoría de la empresa: solo lectura y solo para quien gestiona el SGSST.

    Incluye las exportaciones de evidencia y las consultas de datos personales (US113).
    """

    serializer_class = AuditLogSerializer
    filterset_class = AuditLogFilter
    search_fields = ("user_label", "object_repr", "resource")

    def get_queryset(self):
        if not self.request.user.can_manage:
            raise PermissionDenied("Solo supervisor, comité o administrador.")
        return AuditLog.objects.filter(company=self.request.user.company_id)
