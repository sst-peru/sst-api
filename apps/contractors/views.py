from django.db import transaction
from django.db.models import Max
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from apps.accounts.permissions import ManagerEscribe

from .models import Contractor, ContractorDocument, PermitStatus, WorkPermit
from .serializers import ContractorDocumentSerializer, ContractorSerializer, WorkPermitSerializer


@extend_schema(tags=["Contratistas y permisos de trabajo"])
class ContractorViewSet(viewsets.ModelViewSet):
    """Contratistas (US96). ?observed=true lista las que tienen documentos o contrato vencidos."""

    serializer_class = ContractorSerializer
    permission_classes = (ManagerEscribe,)
    filterset_fields = ("is_active",)
    search_fields = ("name", "ruc", "activity")

    def get_queryset(self):
        return Contractor.objects.filter(
            company=self.request.user.company_id
        ).prefetch_related("documents", "workers")

    def list(self, request, *args, **kwargs):
        if request.query_params.get("observed") in {"true", "1"}:
            observadas = [c for c in self.filter_queryset(self.get_queryset()) if c.is_observed]
            return Response(self.get_serializer(observadas, many=True).data)
        return super().list(request, *args, **kwargs)

    def perform_create(self, serializer):
        serializer.save(company=self.request.user.company)


@extend_schema(tags=["Contratistas y permisos de trabajo"])
class ContractorDocumentViewSet(viewsets.ModelViewSet):
    """Documentos de seguridad de cada contratista con su vigencia (US97)."""

    serializer_class = ContractorDocumentSerializer
    permission_classes = (ManagerEscribe,)
    filterset_fields = ("contractor", "kind")

    def get_queryset(self):
        return ContractorDocument.objects.filter(
            contractor__company=self.request.user.company_id
        ).select_related("contractor")


@extend_schema(tags=["Contratistas y permisos de trabajo"])
class WorkPermitViewSet(viewsets.ModelViewSet):
    """Permisos de trabajo de alto riesgo (US99).

    Cualquiera de la empresa puede solicitar uno y consultarlos; solo el supervisor, el comité
    o el administrador lo autoriza, y únicamente con todas las condiciones verificadas.
    """

    serializer_class = WorkPermitSerializer
    filterset_fields = ("status", "work_type", "area", "contractor")

    def get_queryset(self):
        return WorkPermit.objects.filter(
            company=self.request.user.company_id
        ).select_related("area", "contractor", "authorized_by").prefetch_related("workers")

    def perform_create(self, serializer):
        empresa = self.request.user.company
        with transaction.atomic():
            ultimo = WorkPermit.objects.select_for_update().filter(company=empresa).aggregate(
                n=Max("number")
            )["n"] or 0
            serializer.save(company=empresa, number=ultimo + 1, requested_by=self.request.user)

    def _solo_gestor(self):
        if not self.request.user.can_manage:
            raise PermissionDenied("Solo supervisor, comité o administrador autoriza permisos.")

    def perform_update(self, serializer):
        if serializer.instance.status != PermitStatus.SOLICITADO:
            raise ValidationError({"detail": "Solo se edita un permiso solicitado."})
        serializer.save()

    def perform_destroy(self, instance):
        self._solo_gestor()
        instance.delete()

    @action(detail=True, methods=["post"])
    def authorize(self, request, pk=None):
        self._solo_gestor()
        permiso = self.get_object()
        if permiso.status != PermitStatus.SOLICITADO:
            raise ValidationError({"detail": "El permiso ya no está pendiente de autorización."})
        if isinstance(request.data.get("checklist"), dict):
            permiso.checklist = {**permiso.checklist, **request.data["checklist"]}
        if permiso.pending_conditions:
            permiso.save(update_fields=["checklist"])
            raise ValidationError({"checklist": (
                "Faltan verificar: " + "; ".join(permiso.pending_conditions)
            )})
        if permiso.contractor and permiso.contractor.is_observed:
            raise ValidationError({"contractor": "La contratista está observada."})
        permiso.status = PermitStatus.AUTORIZADO
        permiso.authorized_by = request.user
        permiso.authorized_at = timezone.now()
        permiso.save(update_fields=["checklist", "status", "authorized_by", "authorized_at"])
        return Response(self.get_serializer(permiso).data)

    @action(detail=True, methods=["post"])
    def close(self, request, pk=None):
        self._solo_gestor()
        permiso = self.get_object()
        if permiso.status != PermitStatus.AUTORIZADO:
            raise ValidationError({"detail": "Solo se cierra un permiso autorizado."})
        permiso.status = PermitStatus.CERRADO
        permiso.closed_at = timezone.now()
        permiso.save(update_fields=["status", "closed_at"])
        return Response(self.get_serializer(permiso).data)

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        self._solo_gestor()
        permiso = self.get_object()
        if permiso.status in {PermitStatus.CERRADO, PermitStatus.ANULADO}:
            raise ValidationError({"detail": "El permiso ya está cerrado o anulado."})
        permiso.status = PermitStatus.ANULADO
        permiso.save(update_fields=["status"])
        return Response(self.get_serializer(permiso).data)
