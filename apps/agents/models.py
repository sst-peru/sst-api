"""Monitoreo de agentes ocupacionales (EP15, US93 a US95).

Registro obligatorio del artículo 33 del D.S. N° 005-2012-TR: mediciones de agentes físicos,
químicos, biológicos, psicosociales y disergonómicos, con su límite permisible y si lo excede.
"""
from datetime import timedelta

from django.conf import settings
from django.db import models
from django.utils import timezone


class AgentType(models.TextChoices):
    FISICO = "FISICO", "Físico"
    QUIMICO = "QUIMICO", "Químico"
    BIOLOGICO = "BIOLOGICO", "Biológico"
    ERGONOMICO = "ERGONOMICO", "Disergonómico"
    PSICOSOCIAL = "PSICOSOCIAL", "Psicosocial"


class Frequency(models.TextChoices):
    MENSUAL = "MENSUAL", "Mensual"
    TRIMESTRAL = "TRIMESTRAL", "Trimestral"
    SEMESTRAL = "SEMESTRAL", "Semestral"
    ANUAL = "ANUAL", "Anual"

    @staticmethod
    def days(value: str) -> int:
        return {"MENSUAL": 30, "TRIMESTRAL": 90, "SEMESTRAL": 180, "ANUAL": 365}[value]


class MonitoringProgram(models.Model):
    """Monitoreo periódico programado (US95)."""

    company = models.ForeignKey(
        "accounts.Company", on_delete=models.CASCADE, related_name="agent_programs"
    )
    area = models.ForeignKey(
        "accounts.Area", on_delete=models.CASCADE, related_name="agent_programs"
    )
    agent_type = models.CharField("tipo de agente", max_length=12, choices=AgentType.choices)
    agent = models.CharField("agente", max_length=120, help_text="Ej.: ruido, sílice, iluminación")
    frequency = models.CharField("frecuencia", max_length=12, choices=Frequency.choices)
    next_due = models.DateField("próximo monitoreo")
    responsible = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        verbose_name = "programa de monitoreo"
        verbose_name_plural = "programas de monitoreo"
        ordering = ("next_due",)

    def __str__(self) -> str:
        return f"{self.agent} en {self.area.name}"

    @property
    def is_overdue(self) -> bool:
        return self.is_active and self.next_due < timezone.localdate()


class Measurement(models.Model):
    """Medición de un agente con su límite permisible (US93)."""

    company = models.ForeignKey(
        "accounts.Company", on_delete=models.CASCADE, related_name="agent_measurements"
    )
    program = models.ForeignKey(
        MonitoringProgram, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="measurements",
    )
    area = models.ForeignKey(
        "accounts.Area", on_delete=models.CASCADE, related_name="agent_measurements"
    )
    agent_type = models.CharField("tipo de agente", max_length=12, choices=AgentType.choices)
    agent = models.CharField("agente", max_length=120)
    measured_value = models.DecimalField("valor medido", max_digits=12, decimal_places=4)
    permissible_limit = models.DecimalField("límite permisible", max_digits=12, decimal_places=4)
    unit = models.CharField("unidad", max_length=30)
    measured_on = models.DateField("fecha de medición", default=timezone.localdate)
    method = models.CharField("método o equipo", max_length=200, blank=True)
    notes = models.TextField("observaciones", blank=True)
    iperc_entry = models.ForeignKey(
        "iperc.IpercEntry", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="agent_measurements",
    )
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "medición de agente"
        verbose_name_plural = "mediciones de agentes"
        ordering = ("-measured_on", "-id")

    def __str__(self) -> str:
        return f"{self.agent}: {self.measured_value} {self.unit}"

    def save(self, *args, **kwargs):
        nuevo = self.pk is None
        super().save(*args, **kwargs)
        # Registrar la medición de un programa mueve su próximo vencimiento.
        if nuevo and self.program_id:
            programa = self.program
            base = max(programa.next_due, self.measured_on)
            programa.next_due = base + timedelta(days=Frequency.days(programa.frequency))
            programa.save(update_fields=["next_due"])

    @property
    def exceeds_limit(self) -> bool:
        return self.measured_value > self.permissible_limit
