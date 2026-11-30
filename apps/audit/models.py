"""Registro de auditoría (TS20) y de accesos a datos sensibles (US113, TB03).

Cada entrada es inmutable: no se puede editar ni borrar desde el código, el API ni el admin.
Sin esa garantía el registro no serviría para reconstruir quién hizo qué.
"""
from django.conf import settings
from django.db import models


class AuditAction(models.TextChoices):
    CREAR = "CREAR", "Creó"
    MODIFICAR = "MODIFICAR", "Modificó"
    ELIMINAR = "ELIMINAR", "Eliminó"
    EXPORTAR = "EXPORTAR", "Exportó"
    CONSULTAR = "CONSULTAR", "Consultó datos sensibles"


class InmutableQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise PermissionError("El registro de auditoría no se puede modificar.")

    def delete(self):
        raise PermissionError("El registro de auditoría no se puede borrar.")


class AuditLog(models.Model):
    company = models.ForeignKey(
        "accounts.Company", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="audit_entries",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="audit_entries",
    )
    user_label = models.CharField("usuario", max_length=150, blank=True)
    action = models.CharField("acción", max_length=10, choices=AuditAction.choices)
    resource = models.CharField("recurso", max_length=80)
    object_id = models.CharField("id del registro", max_length=64, blank=True)
    object_repr = models.CharField("registro", max_length=200, blank=True)
    changes = models.JSONField("valores anteriores y nuevos", default=dict, blank=True)
    ip = models.CharField("IP", max_length=45, blank=True)
    created_at = models.DateTimeField("fecha", auto_now_add=True, db_index=True)

    objects = InmutableQuerySet.as_manager()

    class Meta:
        verbose_name = "entrada de auditoría"
        verbose_name_plural = "registro de auditoría"
        ordering = ("-created_at", "-id")

    def __str__(self) -> str:
        return f"{self.user_label} {self.get_action_display().lower()} {self.resource}"

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise PermissionError("El registro de auditoría no se puede modificar.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise PermissionError("El registro de auditoría no se puede borrar.")
