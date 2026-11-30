"""Usuario e IP de la petición en curso, disponibles para las señales de auditoría.

La autenticación JWT ocurre dentro de la vista de DRF y no en el middleware de Django, así que
el usuario se registra aquí desde la clase de autenticación (apps.audit.authentication).
"""
from contextvars import ContextVar

_actor: ContextVar = ContextVar("audit_actor", default=None)
_ip: ContextVar = ContextVar("audit_ip", default="")


def set_actor(user, ip: str = "") -> None:
    _actor.set(user)
    _ip.set(ip)


def clear() -> None:
    _actor.set(None)
    _ip.set("")


def get_actor():
    return _actor.get()


def get_ip() -> str:
    return _ip.get()


def client_ip(request) -> str:
    reenviada = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if reenviada:
        return reenviada.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR", "")
