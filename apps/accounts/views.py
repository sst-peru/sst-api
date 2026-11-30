from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db.models import F
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import generics, permissions, viewsets
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import InvalidToken
from rest_framework_simplejwt.serializers import TokenRefreshSerializer
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import (
    TokenObtainPairView,
    TokenRefreshView,
    TokenVerifyView,
)

from apps.audit.models import AuditAction
from apps.audit.service import registrar_acceso

from .models import POLITICA_PRIVACIDAD_VERSION, Area, PrivacyConsent
from .serializers import (
    AreaSerializer,
    CompanyRegisterSerializer,
    CompanySerializer,
    PrivacyConsentWriteSerializer,
    PrivacyStateSerializer,
    RegisterSerializer,
    SSTTokenObtainPairSerializer,
    UserSerializer,
    UserWriteSerializer,
)

User = get_user_model()


@extend_schema(tags=["Autenticación y sesión"])
class SSTTokenObtainPairView(TokenObtainPairView):
    serializer_class = SSTTokenObtainPairSerializer
    # Límite propio y más estricto que el general: frena a quien prueba contraseñas.
    throttle_scope = "login"


class SSTTokenRefreshSerializer(TokenRefreshSerializer):
    """Rechaza el refresh emitido antes de cerrar todas las sesiones (US114)."""

    def validate(self, attrs):
        refresh = RefreshToken(attrs["refresh"])
        user = User.objects.filter(pk=refresh.get("user_id")).first()
        if user is None or refresh.get("tv", 0) != user.token_version:
            raise InvalidToken("La sesión se cerró desde otro dispositivo.")
        return super().validate(attrs)


@extend_schema(tags=["Autenticación y sesión"])
class SSTTokenRefreshView(TokenRefreshView):
    """Renueva el token de acceso a partir del refresh, sin volver a pedir la contraseña."""

    serializer_class = SSTTokenRefreshSerializer


@extend_schema(tags=["Autenticación y sesión"], request=None, responses={204: None})
class LogoutAllView(APIView):
    """Cierra todas las sesiones del usuario en todos sus dispositivos (US114).

    Los tokens de acceso y de renovación emitidos hasta ahora dejan de valer en el acto.
    """

    def post(self, request):
        User.objects.filter(pk=request.user.pk).update(token_version=F("token_version") + 1)
        return Response(status=204)


@extend_schema(tags=["Autenticación y sesión"])
class SSTTokenVerifyView(TokenVerifyView):
    """Comprueba que un token siga siendo válido."""


@extend_schema(tags=["Registro"])
class RegisterView(generics.CreateAPIView):
    serializer_class = RegisterSerializer
    permission_classes = (permissions.AllowAny,)
    queryset = User.objects.all()


@extend_schema(tags=["Registro"])
class CompanyRegisterView(generics.CreateAPIView):
    """Registro de empresa: crea la empresa y la cuenta de su administrador.

    Va aparte de RegisterView porque son dos altas distintas: aquí nace la empresa, allá
    un trabajador entra a una que ya existe.
    """

    serializer_class = CompanyRegisterSerializer
    permission_classes = (permissions.AllowAny,)


@extend_schema(tags=["Autenticación y sesión"])
class MeView(generics.RetrieveUpdateAPIView):
    serializer_class = UserSerializer

    def get_object(self):
        return self.request.user


@extend_schema(tags=["Empresa, áreas y usuarios"])
class CompanyView(generics.RetrieveUpdateAPIView):
    """Datos de la empresa del usuario autenticado.

    Leerla la puede cualquiera de la empresa —el panel muestra la razón social y el cupo
    de cuentas—, pero escribir solo los managers: el número de trabajadores decide cuántas
    cuentas admite el RUC y si la ley exige comité o supervisor.
    """

    serializer_class = CompanySerializer

    def get_object(self):
        empresa = self.request.user.company
        if empresa is None:
            raise NotFound("Tu cuenta no está asociada a ninguna empresa.")
        if self.request.method not in permissions.SAFE_METHODS and not self.request.user.can_manage:
            raise PermissionDenied(
                "Solo supervisor, comité de SST o administrador puede editar los datos de la empresa."
            )
        return empresa


@extend_schema(tags=["Empresa, áreas y usuarios"])
class SubscriptionView(APIView):
    """Plan vigente, trabajadores cubiertos y renovación (US108). PUT {plan} lo cambia."""

    def _datos(self, empresa):
        from .plans import PLANES

        renovacion = empresa.plan_renewal_date or (
            empresa.created_at.date() + timedelta(days=365)
        )
        return {
            "plan": empresa.plan,
            "plan_label": empresa.get_plan_display(),
            "covered_workers": PLANES[empresa.plan]["max_workers"],
            "worker_count": empresa.worker_count,
            "renewal_date": renovacion.isoformat(),
            "plans": [
                {"plan": clave, "label": clave.label, **datos,
                 "fits": empresa.worker_count <= datos["max_workers"]}
                for clave, datos in PLANES.items()
            ],
        }

    def get(self, request):
        if request.user.company is None:
            raise NotFound("Tu cuenta no está asociada a ninguna empresa.")
        return Response(self._datos(request.user.company))

    def put(self, request):
        from .plans import PLANES, Plan

        if request.user.role != "ADMIN":
            raise PermissionDenied("Solo el administrador de la empresa cambia el plan.")
        empresa = request.user.company
        nuevo = request.data.get("plan")
        if nuevo not in Plan.values:
            raise ValidationError({"plan": "Plan no válido."})
        if empresa.worker_count > PLANES[nuevo]["max_workers"]:
            raise ValidationError({"plan": (
                f"El plan {Plan(nuevo).label} cubre hasta {PLANES[nuevo]['max_workers']} "
                f"trabajadores y tu empresa declara {empresa.worker_count}."
            )})
        empresa.plan = nuevo
        empresa.plan_renewal_date = timezone.localdate() + timedelta(days=365)
        empresa.save(update_fields=["plan", "plan_renewal_date"])
        return Response(self._datos(empresa))


@extend_schema(tags=["Privacidad y datos personales"])
class PrivacyView(APIView):
    """Estado de privacidad del usuario y uso de su ubicación.

    GET devuelve la versión vigente de la política, si hay consentimiento y el historial.
    PATCH enciende o apaga el envío de la ubicación en los reportes.
    """

    @extend_schema(responses=PrivacyStateSerializer)
    def get(self, request):
        return Response(PrivacyStateSerializer.estado(request.user))

    @extend_schema(request=PrivacyStateSerializer, responses=PrivacyStateSerializer)
    def patch(self, request):
        serializer = PrivacyStateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        if "location_sharing" in serializer.validated_data:
            request.user.location_sharing = serializer.validated_data["location_sharing"]
            request.user.save(update_fields=["location_sharing"])
        return Response(PrivacyStateSerializer.estado(request.user))


@extend_schema(tags=["Privacidad y datos personales"])
class PrivacyConsentView(APIView):
    """Otorga o revoca el consentimiento para el tratamiento de datos personales.

    POST registra el consentimiento con fecha, versión de la política y origen. DELETE lo
    revoca: la Ley N° 29733 exige que sea tan fácil retirarlo como darlo, y revocarlo
    apaga también el envío de la ubicación, que es el dato más sensible que se recoge.
    """

    @extend_schema(request=PrivacyConsentWriteSerializer, responses=PrivacyStateSerializer)
    def post(self, request):
        serializer = PrivacyConsentWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        # Idempotente: volver a aceptar con un consentimiento vigente no crea otro registro.
        if request.user.privacy_consent is None:
            PrivacyConsent.objects.create(
                user=request.user,
                policy_version=POLITICA_PRIVACIDAD_VERSION,
                source=serializer.validated_data["source"],
            )
        return Response(PrivacyStateSerializer.estado(request.user))

    @extend_schema(responses=PrivacyStateSerializer)
    def delete(self, request):
        ahora = timezone.now()
        request.user.consents.filter(revoked_at__isnull=True).update(revoked_at=ahora)
        request.user.location_sharing = False
        request.user.save(update_fields=["location_sharing"])
        return Response(PrivacyStateSerializer.estado(request.user))


@extend_schema(tags=["Empresa, áreas y usuarios"])
class AreaViewSet(viewsets.ModelViewSet):
    serializer_class = AreaSerializer

    def get_queryset(self):
        return Area.objects.filter(company=self.request.user.company_id)

    def perform_create(self, serializer):
        serializer.save(company=self.request.user.company)


@extend_schema(tags=["Empresa, áreas y usuarios"])
class UserViewSet(viewsets.ModelViewSet):
    """Usuarios de la empresa.

    La web y el móvil lo necesitan para poblar el selector de responsable al asignar un
    hallazgo o un acuerdo del comité. Solo los managers pueden verlo y escribir en él: un
    operario no tiene por qué ver el directorio completo de la empresa.
    """

    filterset_fields = ("role", "area", "is_active")
    # El DNI está cifrado en reposo (TS29) y no admite búsqueda por contenido.
    search_fields = ("first_name", "last_name", "username")

    def get_serializer_class(self):
        if self.action in {"create", "update", "partial_update"}:
            return UserWriteSerializer
        return UserSerializer

    def get_queryset(self):
        if not self.request.user.can_manage:
            raise PermissionDenied("Solo supervisor o comité de SST puede ver los usuarios.")
        return (
            User.objects.filter(company=self.request.user.company_id)
            .select_related("area")
            .order_by("first_name", "last_name", "id")
        )

    def retrieve(self, request, *args, **kwargs):
        respuesta = super().retrieve(request, *args, **kwargs)
        # US113: consultar la ficha de una persona (DNI y teléfono) queda registrado.
        registrar_acceso(
            AuditAction.CONSULTAR, request, resource="accounts.user",
            detail=f"Ficha del usuario #{kwargs.get('pk')}",
        )
        return respuesta

    def perform_create(self, serializer):
        serializer.save(company=self.request.user.company)
