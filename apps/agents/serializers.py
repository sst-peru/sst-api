from rest_framework import serializers

from apps.accounts.permissions import validar_de_la_empresa

from .models import Measurement, MonitoringProgram


class MonitoringProgramSerializer(serializers.ModelSerializer):
    area_name = serializers.CharField(source="area.name", read_only=True)
    agent_type_display = serializers.CharField(source="get_agent_type_display", read_only=True)
    is_overdue = serializers.BooleanField(read_only=True)

    class Meta:
        model = MonitoringProgram
        fields = (
            "id", "area", "area_name", "agent_type", "agent_type_display", "agent", "frequency",
            "next_due", "responsible", "is_active", "is_overdue",
        )

    def validate(self, attrs):
        empresa = self.context["request"].user.company_id
        validar_de_la_empresa(attrs.get("area"), empresa, "area", "El área")
        validar_de_la_empresa(attrs.get("responsible"), empresa, "responsible", "El responsable")
        return attrs


class MeasurementSerializer(serializers.ModelSerializer):
    area_name = serializers.CharField(source="area.name", read_only=True)
    agent_type_display = serializers.CharField(source="get_agent_type_display", read_only=True)
    exceeds_limit = serializers.BooleanField(read_only=True)
    suggestion = serializers.SerializerMethodField()

    class Meta:
        model = Measurement
        fields = (
            "id", "program", "area", "area_name", "agent_type", "agent_type_display", "agent",
            "measured_value", "permissible_limit", "unit", "measured_on", "method", "notes",
            "exceeds_limit", "iperc_entry", "suggestion", "recorded_by", "created_at",
        )
        read_only_fields = ("iperc_entry", "recorded_by", "created_at")

    def get_suggestion(self, obj) -> str | None:
        """US94: la medición fuera de límite sugiere registrar el riesgo en la matriz IPERC."""
        if obj.exceeds_limit and obj.iperc_entry_id is None:
            return "Supera el límite permisible: registra el riesgo en la matriz IPERC."
        return None

    def validate(self, attrs):
        empresa = self.context["request"].user.company_id
        validar_de_la_empresa(attrs.get("area"), empresa, "area", "El área")
        programa = attrs.get("program")
        if programa is not None and programa.company_id != empresa:
            raise serializers.ValidationError({"program": "El programa no pertenece a tu empresa."})
        if attrs.get("permissible_limit") is not None and attrs["permissible_limit"] <= 0:
            raise serializers.ValidationError(
                {"permissible_limit": "El límite permisible debe ser mayor que cero."}
            )
        return attrs
