"""Señales que registran cada creación, modificación y eliminación (TS20)."""
from django.db.models.signals import post_delete, post_save, pre_save
from django.dispatch import receiver

from . import context
from .models import AuditAction
from .service import EXCLUIDOS, _empresa_de, registrar, valores


def _etiqueta(sender) -> str:
    return f"{sender._meta.app_label}.{sender._meta.model_name}"


def _auditable(sender) -> bool:
    return (
        sender.__module__.startswith("apps.")
        and _etiqueta(sender) not in EXCLUIDOS
        and context.get_actor() is not None
    )


@receiver(pre_save)
def _guardar_estado_anterior(sender, instance, raw=False, **kwargs):
    if raw or not _auditable(sender) or instance.pk is None:
        return
    anterior = sender._base_manager.filter(pk=instance.pk).first()
    instance._audit_before = valores(anterior) if anterior is not None else None


@receiver(post_save)
def _registrar_guardado(sender, instance, created, raw=False, **kwargs):
    if raw or not _auditable(sender):
        return
    despues = valores(instance)
    antes = getattr(instance, "_audit_before", None)
    if created or antes is None:
        accion, cambios = AuditAction.CREAR, {"despues": despues}
    else:
        diferencias = {k for k in despues if antes.get(k) != despues.get(k)} - {"updated_at"}
        if not diferencias:
            return
        accion = AuditAction.MODIFICAR
        cambios = {
            "antes": {k: antes.get(k) for k in sorted(diferencias)},
            "despues": {k: despues.get(k) for k in sorted(diferencias)},
        }
    registrar(
        accion, resource=_etiqueta(sender), object_id=instance.pk, object_repr=str(instance),
        changes=cambios, company_id=_empresa_de(instance),
    )


@receiver(post_delete)
def _registrar_eliminacion(sender, instance, **kwargs):
    if not _auditable(sender):
        return
    registrar(
        AuditAction.ELIMINAR, resource=_etiqueta(sender), object_id=instance.pk,
        object_repr=str(instance), changes={"antes": valores(instance)},
        company_id=_empresa_de(instance),
    )
