"""Avisos del sistema: correo (TS19), notificaciones dentro de la aplicación y push (EP17).

Cada envío queda con su estado: si el proveedor lo rechazó, el error se guarda para revisarlo,
en vez de perderse en la consola del servidor.
"""
from django.conf import settings
from django.db import models


class EmailStatus(models.TextChoices):
    ENVIADO = "ENVIADO", "Enviado"
    FALLIDO = "FALLIDO", "Falló"


class EmailLog(models.Model):
    kind = models.CharField("tipo", max_length=40)
    to = models.EmailField("destinatario")
    subject = models.CharField("asunto", max_length=200)
    status = models.CharField("estado", max_length=10, choices=EmailStatus.choices)
    error = models.TextField("error", blank=True)
    created_at = models.DateTimeField("enviado el", auto_now_add=True)

    class Meta:
        verbose_name = "correo enviado"
        verbose_name_plural = "correos enviados"
        ordering = ("-created_at",)

    def __str__(self) -> str:
        return f"{self.kind} → {self.to} ({self.get_status_display()})"


class NotificationKind(models.TextChoices):
    """Tipos de aviso. Cada uno corresponde a una historia del épico EP17."""

    HALLAZGO_CRITICO = "HALLAZGO_CRITICO", "Hallazgo crítico sin asignar"  # US100
    CIERRE_REPORTANTE = "CIERRE_REPORTANTE", "Cierre de un hallazgo que reporté"  # US101
    ASIGNACION = "ASIGNACION", "Me asignaron un hallazgo"  # US102
    RESUMEN_DIARIO = "RESUMEN_DIARIO", "Resumen diario del comité"  # US103
    ACUERDO_POR_VENCER = "ACUERDO_POR_VENCER", "Acuerdo del comité por vencer"  # US104
    MONITOREO_VENCIDO = "MONITOREO_VENCIDO", "Monitoreo de agentes vencido"  # US95


# Canales activos por defecto. El usuario los cambia en sus preferencias (US105).
DEFAULT_CHANNELS = {
    NotificationKind.HALLAZGO_CRITICO: {"in_app": True, "email": True, "push": True},
    NotificationKind.CIERRE_REPORTANTE: {"in_app": True, "email": False, "push": True},
    NotificationKind.ASIGNACION: {"in_app": True, "email": True, "push": True},
    NotificationKind.RESUMEN_DIARIO: {"in_app": True, "email": True, "push": False},
    NotificationKind.ACUERDO_POR_VENCER: {"in_app": True, "email": True, "push": True},
    NotificationKind.MONITOREO_VENCIDO: {"in_app": True, "email": True, "push": False},
}


class Notification(models.Model):
    """Aviso dirigido a un usuario. Es también la constancia de que se envió."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications"
    )
    kind = models.CharField("tipo", max_length=24, choices=NotificationKind.choices)
    title = models.CharField("título", max_length=200)
    body = models.TextField("detalle", blank=True)
    link = models.CharField("enlace en la aplicación", max_length=200, blank=True)
    # Evita repetir un aviso periódico: la tarea programada corre cada hora y no debe avisar
    # dos veces del mismo hallazgo crítico.
    dedupe_key = models.CharField(max_length=120, blank=True, db_index=True)
    in_app = models.BooleanField("visible en la aplicación", default=True)
    sent_email = models.BooleanField("enviado por correo", default=False)
    sent_push = models.BooleanField("enviado por push", default=False)
    created_at = models.DateTimeField("creado el", auto_now_add=True)
    read_at = models.DateTimeField("leído el", null=True, blank=True)

    class Meta:
        verbose_name = "notificación"
        verbose_name_plural = "notificaciones"
        ordering = ("-created_at",)
        indexes = [models.Index(fields=("user", "read_at"))]

    def __str__(self) -> str:
        return f"{self.get_kind_display()} → {self.user}"


class NotificationPreference(models.Model):
    """Canales que el usuario habilitó para un tipo de aviso (US105)."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notification_preferences"
    )
    kind = models.CharField("tipo", max_length=24, choices=NotificationKind.choices)
    in_app = models.BooleanField("en la aplicación", default=True)
    email = models.BooleanField("por correo", default=True)
    push = models.BooleanField("push en el celular", default=True)

    class Meta:
        verbose_name = "preferencia de notificación"
        verbose_name_plural = "preferencias de notificación"
        constraints = [
            models.UniqueConstraint(fields=("user", "kind"), name="unique_preference_per_kind")
        ]

    def __str__(self) -> str:
        return f"{self.user} · {self.get_kind_display()}"


class DeviceToken(models.Model):
    """Dispositivo registrado para recibir push (TS17)."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="devices"
    )
    token = models.CharField("token del dispositivo", max_length=255, unique=True)
    platform = models.CharField("plataforma", max_length=12, default="android")
    created_at = models.DateTimeField(auto_now_add=True)
    last_seen_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "dispositivo"
        verbose_name_plural = "dispositivos"

    def __str__(self) -> str:
        return f"{self.user} · {self.platform}"


class PushStatus(models.TextChoices):
    ENVIADO = "ENVIADO", "Enviado"
    FALLIDO = "FALLIDO", "Falló"
    SIN_PROVEEDOR = "SIN_PROVEEDOR", "Sin proveedor configurado"


class PushLog(models.Model):
    """Constancia de cada push: también cuando no hay proveedor configurado."""

    device = models.ForeignKey(DeviceToken, on_delete=models.CASCADE, related_name="pushes")
    title = models.CharField(max_length=200)
    status = models.CharField(max_length=14, choices=PushStatus.choices)
    error = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "push enviado"
        verbose_name_plural = "push enviados"
        ordering = ("-created_at",)

    def __str__(self) -> str:
        return f"{self.title} ({self.get_status_display()})"


class TaskStatus(models.TextChoices):
    OK = "OK", "Completada"
    FALLIDA = "FALLIDA", "Fallida"


class TaskRun(models.Model):
    """Registro de cada ejecución de una tarea programada (TS18)."""

    name = models.CharField("tarea", max_length=60)
    started_at = models.DateTimeField("inicio")
    finished_at = models.DateTimeField("fin")
    status = models.CharField("estado", max_length=8, choices=TaskStatus.choices)
    attempts = models.PositiveSmallIntegerField("intentos", default=1)
    detail = models.TextField("resultado", blank=True)

    class Meta:
        verbose_name = "ejecución de tarea"
        verbose_name_plural = "ejecuciones de tareas"
        ordering = ("-started_at",)

    def __str__(self) -> str:
        return f"{self.name} · {self.get_status_display()}"
