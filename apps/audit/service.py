"""Escritura del registro de auditoría."""
from django.db import models

from . import context
from .models import AuditAction, AuditLog

# Modelos que no se auditan: el propio registro, la telemetría y las constancias de envío.
EXCLUIDOS = {
    "audit.auditlog", "notifications.notification", "notifications.emaillog",
    "notifications.pushlog", "notifications.taskrun", "notifications.devicetoken",
    "monitoring.clienterror", "monitoring.backuplog", "sessions.session",
    "admin.logentry", "contenttypes.contenttype",
}


def _empresa_de(instancia):
    for campo in ("company_id",):
        if getattr(instancia, campo, None):
            return getattr(instancia, campo)
    for relacion in ("report", "meeting", "committee", "schedule", "contractor", "area", "user",
                     "matrix", "accident", "document", "plan", "session", "program", "election"):
        destino = getattr(instancia, relacion, None)
        if destino is not None and hasattr(destino, "company_id"):
            return destino.company_id
        if destino is not None:
            anidada = _empresa_de(destino)
            if anidada:
                return anidada
    return None


def valores(instancia) -> dict:
    """Valores de los campos simples, con los datos cifrados enmascarados."""
    from apps.accounts.fields import EncryptedCharField

    datos = {}
    for campo in instancia._meta.concrete_fields:
        if campo.name in {"password", "last_login"}:
            continue
        if isinstance(campo, EncryptedCharField):
            datos[campo.name] = "•••" if getattr(instancia, campo.attname) else ""
            continue
        if isinstance(campo, models.FileField):
            archivo = getattr(instancia, campo.attname)
            datos[campo.name] = archivo.name if archivo else ""
            continue
        datos[campo.name] = campo.value_to_string(instancia)
    return datos


def registrar(action, *, resource: str, object_id="", object_repr="", changes=None,
              user=None, company_id=None) -> AuditLog | None:
    """Agrega una entrada. Si no hay usuario de una petición, no registra nada."""
    actor = user or context.get_actor()
    if actor is None or not getattr(actor, "is_authenticated", False):
        return None
    return AuditLog.objects.create(
        company_id=company_id if company_id is not None else actor.company_id,
        user=actor, user_label=actor.get_username(), action=action, resource=resource,
        object_id=str(object_id), object_repr=str(object_repr)[:200], changes=changes or {},
        ip=context.get_ip(),
    )


def registrar_acceso(action: AuditAction, request, *, resource: str, detail: str = "") -> None:
    """US113 / TB03: deja constancia de una exportación o de una consulta de datos sensibles."""
    registrar(
        action, resource=resource, object_repr=detail, user=request.user,
        changes={"ruta": request.get_full_path()},
    )
