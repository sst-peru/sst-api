from django.db import transaction
from django.db.models import F
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from apps.accounts.permissions import ManagerEscribe
from apps.iperc.models import IpercEntry, IpercMatrix, MatrixStatus
from apps.iperc.serializers import IpercEntrySerializer

from .models import Measurement, MonitoringProgram
from .serializers import MeasurementSerializer, MonitoringProgramSerializer


@extend_schema(tags=["Monitoreo de agentes"])
class MonitoringProgramViewSet(viewsets.ModelViewSet):
    """Programa de monitoreos periódicos (US95). ?overdue=true lista los vencidos."""

    serializer_class = MonitoringProgramSerializer
    permission_classes = (ManagerEscribe,)
    filterset_fields = ("area", "agent_type", "is_active")

    def get_queryset(self):
        qs = MonitoringProgram.objects.filter(
            company=self.request.user.company_id
        ).select_related("area")
        if self.request.query_params.get("overdue") in {"true", "1"}:
            qs = qs.filter(is_active=True, next_due__lt=timezone.localdate())
        return qs

    def perform_create(self, serializer):
        serializer.save(company=self.request.user.company)


@extend_schema(tags=["Monitoreo de agentes"])
class MeasurementViewSet(viewsets.ModelViewSet):
    """Mediciones de agentes (US93). ?exceeds=true lista las que superan el límite (US94)."""

    serializer_class = MeasurementSerializer
    permission_classes = (ManagerEscribe,)
    filterset_fields = ("area", "agent_type", "program")

    def get_queryset(self):
        qs = Measurement.objects.filter(
            company=self.request.user.company_id
        ).select_related("area")
        if self.request.query_params.get("exceeds") in {"true", "1"}:
            qs = qs.filter(measured_value__gt=F("permissible_limit"))
        return qs

    def perform_create(self, serializer):
        serializer.save(company=self.request.user.company, recorded_by=self.request.user)

    @extend_schema(request=None, responses=IpercEntrySerializer)
    @action(detail=True, methods=["post"], url_path="generate-iperc")
    def generate_iperc(self, request, pk=None):
        """US94: crea la entrada IPERC del agente que supera el límite permisible.

        Va a la matriz vigente; si no hay, a un borrador nuevo para que el comité la apruebe.
        """
        medicion = self.get_object()
        if not medicion.exceeds_limit:
            raise ValidationError({"detail": "La medición no supera el límite permisible."})
        if medicion.iperc_entry_id:
            raise ValidationError({"detail": "La medición ya tiene su entrada en la matriz IPERC."})
        empresa = request.user.company
        with transaction.atomic():
            matriz = (
                IpercMatrix.objects.filter(company=empresa, status=MatrixStatus.VIGENTE).first()
                or IpercMatrix.objects.filter(company=empresa, status=MatrixStatus.BORRADOR).first()
            )
            if matriz is None:
                ultima = IpercMatrix.objects.filter(company=empresa).order_by("-version").first()
                matriz = IpercMatrix.objects.create(
                    company=empresa, version=(ultima.version + 1) if ultima else 1,
                )
            entrada = IpercEntry.objects.create(
                matrix=matriz, area=medicion.area,
                job_position="Personal expuesto del área",
                hazard=f"Agente {medicion.get_agent_type_display().lower()}: {medicion.agent}",
                risk=(f"Exposición sobre el límite permisible ({medicion.measured_value} "
                      f"{medicion.unit}; límite {medicion.permissible_limit} {medicion.unit})"),
                probability=3, consequence=2,
                proposed_controls="Controles de ingeniería y EPP según la medición del "
                                  f"{medicion.measured_on:%d/%m/%Y}.",
            )
            medicion.iperc_entry = entrada
            medicion.save(update_fields=["iperc_entry"])
        return Response(IpercEntrySerializer(entrada).data, status=201)
