"""Autenticación JWT con cierre de sesión remoto (US114) y registro del actor (TS20).

Cada token lleva la versión de sesión del usuario ("tv"). Al cerrar todas las sesiones la
versión sube y todos los tokens emitidos antes —de acceso y de renovación— dejan de valer en el
acto, sin esperar a que venzan.
"""
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import AuthenticationFailed

from . import context


class SesionCerrada(AuthenticationFailed):
    default_detail = "La sesión se cerró desde otro dispositivo. Vuelve a iniciar sesión."
    default_code = "session_revoked"


class SSTJWTAuthentication(JWTAuthentication):
    def authenticate(self, request):
        resultado = super().authenticate(request)
        if resultado is None:
            context.clear()
            return None
        user, token = resultado
        if token.get("tv", 0) != user.token_version:
            raise SesionCerrada()
        context.set_actor(user, context.client_ip(request))
        return user, token
