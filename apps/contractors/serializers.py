from rest_framework import serializers

from apps.accounts.permissions import validar_de_la_empresa

from .models import Contractor, ContractorDocument, WorkPermit


class ContractorDocumentSerializer(serializers.ModelSerializer):
    kind_display = serializers.CharField(source="get_kind_display", read_only=True)
    is_expired = serializers.BooleanField(read_only=True)

    class Meta:
        model = ContractorDocument
        fields = (
            "id", "contractor", "kind", "kind_display", "description", "file", "issued_on",
            "expires_on", "is_expired",
        )

    def validate(self, attrs):
        contratista = attrs.get("contractor") or getattr(self.instance, "contractor", None)
        if contratista and contratista.company_id != self.context["request"].user.company_id:
            raise serializers.ValidationError(
                {"contractor": "La contratista no pertenece a tu empresa."}
            )
        emitido, vence = attrs.get("issued_on"), attrs.get("expires_on")
        if emitido and vence and vence < emitido:
            raise serializers.ValidationError(
                {"expires_on": "El vencimiento no puede ser anterior a la emisión."}
            )
        return attrs


class ContractorSerializer(serializers.ModelSerializer):
    documents = ContractorDocumentSerializer(many=True, read_only=True)
    observations = serializers.ListField(read_only=True, child=serializers.CharField())
    is_observed = serializers.BooleanField(read_only=True)
    worker_count = serializers.SerializerMethodField()

    class Meta:
        model = Contractor
        fields = (
            "id", "name", "ruc", "activity", "contract_start", "contract_end",
            "sst_contact_name", "sst_contact_email", "sst_contact_phone", "is_active",
            "documents", "observations", "is_observed", "worker_count",
        )

    def get_worker_count(self, obj) -> int:
        return obj.workers.count()

    def validate_ruc(self, valor):
        if not (valor.isdigit() and len(valor) == 11):
            raise serializers.ValidationError("El RUC debe tener 11 dígitos.")
        return valor

    def validate(self, attrs):
        inicio = attrs.get("contract_start") or getattr(self.instance, "contract_start", None)
        fin = attrs.get("contract_end") or getattr(self.instance, "contract_end", None)
        if inicio and fin and fin < inicio:
            raise serializers.ValidationError(
                {"contract_end": "El fin del contrato no puede ser anterior a su inicio."}
            )
        return attrs


class WorkPermitSerializer(serializers.ModelSerializer):
    work_type_display = serializers.CharField(source="get_work_type_display", read_only=True)
    area_name = serializers.CharField(source="area.name", read_only=True)
    contractor_name = serializers.CharField(source="contractor.name", read_only=True, default=None)
    required_conditions = serializers.ListField(read_only=True, child=serializers.CharField())
    pending_conditions = serializers.ListField(read_only=True, child=serializers.CharField())
    is_current = serializers.BooleanField(read_only=True)
    authorized_by_name = serializers.CharField(
        source="authorized_by.get_full_name", read_only=True, default=None
    )

    class Meta:
        model = WorkPermit
        fields = (
            "id", "number", "contractor", "contractor_name", "area", "area_name", "work_type",
            "work_type_display", "description", "valid_from", "valid_until", "workers",
            "executor_name", "checklist", "required_conditions", "pending_conditions", "status",
            "requested_by", "authorized_by", "authorized_by_name", "authorized_at", "closed_at",
            "is_current",
        )
        read_only_fields = (
            "number", "status", "requested_by", "authorized_by", "authorized_at", "closed_at",
        )

    def validate(self, attrs):
        empresa = self.context["request"].user.company_id
        validar_de_la_empresa(attrs.get("area"), empresa, "area", "El área")
        contratista = attrs.get("contractor")
        if contratista is not None:
            if contratista.company_id != empresa:
                raise serializers.ValidationError(
                    {"contractor": "La contratista no pertenece a tu empresa."}
                )
            if contratista.is_observed:
                raise serializers.ValidationError({"contractor": (
                    "La contratista está observada: " + "; ".join(contratista.observations())
                )})
        for trabajador in attrs.get("workers", []):
            if trabajador.company_id != empresa:
                raise serializers.ValidationError(
                    {"workers": "Hay trabajadores que no pertenecen a tu empresa."}
                )
        desde = attrs.get("valid_from") or getattr(self.instance, "valid_from", None)
        hasta = attrs.get("valid_until") or getattr(self.instance, "valid_until", None)
        if desde and hasta and hasta <= desde:
            raise serializers.ValidationError(
                {"valid_until": "La vigencia debe terminar después de empezar."}
            )
        return attrs
