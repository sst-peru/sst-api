from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import generics, mixins, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import DeviceToken, Notification, NotificationKind, NotificationPreference, TaskRun
from .serializers import (
    DeviceTokenSerializer,
    NotificationSerializer,
    PreferenceSerializer,
    TaskRunSerializer,
)
from .service import canales


@extend_schema(tags=["Notificaciones"])
class NotificationViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    """Avisos del usuario autenticado. ?unread=true muestra solo los no leídos."""

    serializer_class = NotificationSerializer

    def get_queryset(self):
        qs = Notification.objects.filter(user=self.request.user, in_app=True)
        if self.request.query_params.get("unread") in {"true", "1"}:
            qs = qs.filter(read_at__isnull=True)
        return qs

    @action(detail=False, methods=["get"], url_path="unread-count")
    def unread_count(self, request):
        return Response({"unread": self.get_queryset().filter(read_at__isnull=True).count()})

    @action(detail=True, methods=["post"])
    def read(self, request, pk=None):
        aviso = generics.get_object_or_404(self.get_queryset(), pk=pk)
        if aviso.read_at is None:
            aviso.read_at = timezone.now()
            aviso.save(update_fields=["read_at"])
        return Response(NotificationSerializer(aviso).data)

    @action(detail=False, methods=["post"], url_path="read-all")
    def read_all(self, request):
        marcados = self.get_queryset().filter(read_at__isnull=True).update(read_at=timezone.now())
        return Response({"marked": marcados})


@extend_schema(tags=["Notificaciones"])
class PreferencesView(APIView):
    """Qué avisos recibir y por qué canal (US105)."""

    def _listado(self, user):
        return [
            {"kind": kind, "label": label, **canales(user, kind)}
            for kind, label in NotificationKind.choices
        ]

    @extend_schema(responses=PreferenceSerializer(many=True))
    def get(self, request):
        return Response(self._listado(request.user))

    @extend_schema(request=PreferenceSerializer(many=True), responses=PreferenceSerializer(many=True))
    def put(self, request):
        datos = PreferenceSerializer(data=request.data, many=True)
        datos.is_valid(raise_exception=True)
        for item in datos.validated_data:
            NotificationPreference.objects.update_or_create(
                user=request.user, kind=item["kind"],
                defaults={"in_app": item["in_app"], "email": item["email"], "push": item["push"]},
            )
        return Response(self._listado(request.user))


@extend_schema(tags=["Notificaciones"])
class DeviceView(APIView):
    """Registra el celular para recibir push (TS17). DELETE con el token lo da de baja."""

    @extend_schema(request=DeviceTokenSerializer, responses=DeviceTokenSerializer)
    def post(self, request):
        datos = DeviceTokenSerializer(data=request.data)
        datos.is_valid(raise_exception=True)
        device, _ = DeviceToken.objects.update_or_create(
            token=datos.validated_data["token"],
            defaults={"user": request.user,
                      "platform": datos.validated_data.get("platform", "android")},
        )
        return Response(DeviceTokenSerializer(device).data, status=201)

    def delete(self, request):
        DeviceToken.objects.filter(user=request.user, token=request.data.get("token", "")).delete()
        return Response(status=204)


@extend_schema(tags=["Notificaciones"])
class TaskRunListView(generics.ListAPIView):
    """Historial de las tareas programadas (TS18). Solo para quien gestiona el SGSST."""

    serializer_class = TaskRunSerializer
    queryset = TaskRun.objects.all()

    def get_queryset(self):
        if not self.request.user.can_manage:
            raise PermissionDenied("Solo supervisor, comité o administrador.")
        return super().get_queryset()
