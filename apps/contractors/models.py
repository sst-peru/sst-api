"""Contratistas y permisos de trabajo de alto riesgo (EP16, US96 a US99).

El artículo 68 de la Ley N° 29783 obliga a la empresa principal a garantizar que sus
contratistas cumplan la normativa de SST en sus instalaciones: se registra cada contratista,
se controla la vigencia de su documentación y sus trabajadores reportan como los propios.
"""
from django.conf import settings
from django.db import models
from django.utils import timezone


class Contractor(models.Model):
    """Empresa contratista que opera en las instalaciones (US96)."""

    company = models.ForeignKey(
        "accounts.Company", on_delete=models.CASCADE, related_name="contractors"
    )
    name = models.CharField("razón social", max_length=200)
    ruc = models.CharField("RUC", max_length=11)
    activity = models.CharField("actividad", max_length=200)
    contract_start = models.DateField("inicio del contrato")
    contract_end = models.DateField("fin del contrato")
    sst_contact_name = models.CharField("responsable de SST", max_length=150)
    sst_contact_email = models.EmailField("correo del responsable", blank=True)
    sst_contact_phone = models.CharField("teléfono del responsable", max_length=20, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "contratista"
        verbose_name_plural = "contratistas"
        ordering = ("name",)
        constraints = [
            models.UniqueConstraint(fields=("company", "ruc"), name="unique_contractor_ruc")
        ]

    def __str__(self) -> str:
        return self.name

    def observations(self) -> list[str]:
        """Motivos por los que la contratista está observada (US97)."""
        hoy = timezone.localdate()
        motivos = []
        if self.contract_end < hoy:
            motivos.append(f"Contrato vencido el {self.contract_end:%d/%m/%Y}")
        for doc in self.documents.all():
            if doc.expires_on and doc.expires_on < hoy:
                motivos.append(f"{doc.get_kind_display()} vencido el {doc.expires_on:%d/%m/%Y}")
        return motivos

    @property
    def is_observed(self) -> bool:
        return bool(self.observations())


class DocumentKind(models.TextChoices):
    SCTR = "SCTR", "SCTR (seguro complementario de trabajo de riesgo)"
    PLAN_SST = "PLAN_SST", "Plan de SST de la contratista"
    IPERC = "IPERC", "Matriz IPERC de la contratista"
    EXAMENES = "EXAMENES", "Exámenes médicos ocupacionales"
    CAPACITACION = "CAPACITACION", "Constancia de inducción y capacitación"
    OTRO = "OTRO", "Otro"


class ContractorDocument(models.Model):
    """Documento de seguridad de la contratista con su vigencia (US97)."""

    contractor = models.ForeignKey(Contractor, on_delete=models.CASCADE, related_name="documents")
    kind = models.CharField("tipo", max_length=14, choices=DocumentKind.choices)
    description = models.CharField("descripción", max_length=200, blank=True)
    file = models.FileField("archivo", upload_to="contractors/%Y/", null=True, blank=True)
    issued_on = models.DateField("emitido el", null=True, blank=True)
    expires_on = models.DateField("vence el", null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "documento de contratista"
        verbose_name_plural = "documentos de contratistas"
        ordering = ("expires_on",)

    def __str__(self) -> str:
        return f"{self.get_kind_display()} · {self.contractor}"

    @property
    def is_expired(self) -> bool:
        return bool(self.expires_on and self.expires_on < timezone.localdate())


class WorkType(models.TextChoices):
    ALTURA = "ALTURA", "Trabajo en altura"
    CALIENTE = "CALIENTE", "Trabajo en caliente"
    ESPACIO_CONFINADO = "ESPACIO_CONFINADO", "Espacio confinado"
    ELECTRICO = "ELECTRICO", "Trabajo eléctrico"
    EXCAVACION = "EXCAVACION", "Excavación"
    IZAJE = "IZAJE", "Izaje de cargas"


# Condiciones mínimas que se verifican antes de autorizar cada tipo de trabajo.
CONDICIONES = {
    WorkType.ALTURA: ["Arnés y línea de vida inspeccionados", "Punto de anclaje certificado",
                      "Área señalizada bajo la zona de trabajo"],
    WorkType.CALIENTE: ["Extintor a menos de 10 m", "Material combustible retirado",
                        "Vigía contra incendios asignado"],
    WorkType.ESPACIO_CONFINADO: ["Medición de oxígeno y gases", "Ventilación forzada",
                                 "Vigía en la entrada y plan de rescate"],
    WorkType.ELECTRICO: ["Bloqueo y etiquetado aplicado", "Ausencia de tensión verificada",
                         "EPP dieléctrico"],
    WorkType.EXCAVACION: ["Interferencias subterráneas ubicadas", "Talud o entibado",
                          "Accesos y barandas"],
    WorkType.IZAJE: ["Plan de izaje aprobado", "Aparejos inspeccionados",
                     "Área de influencia aislada"],
}


class PermitStatus(models.TextChoices):
    SOLICITADO = "SOLICITADO", "Solicitado"
    AUTORIZADO = "AUTORIZADO", "Autorizado"
    CERRADO = "CERRADO", "Cerrado"
    ANULADO = "ANULADO", "Anulado"


class WorkPermit(models.Model):
    """Permiso de trabajo de alto riesgo (US99)."""

    company = models.ForeignKey(
        "accounts.Company", on_delete=models.CASCADE, related_name="work_permits"
    )
    number = models.PositiveIntegerField("número de permiso")
    contractor = models.ForeignKey(
        Contractor, on_delete=models.SET_NULL, null=True, blank=True, related_name="permits"
    )
    area = models.ForeignKey("accounts.Area", on_delete=models.CASCADE, related_name="permits")
    work_type = models.CharField("tipo de trabajo", max_length=18, choices=WorkType.choices)
    description = models.TextField("descripción del trabajo")
    valid_from = models.DateTimeField("vigente desde")
    valid_until = models.DateTimeField("vigente hasta")
    workers = models.ManyToManyField(
        settings.AUTH_USER_MODEL, related_name="work_permits", blank=True,
        verbose_name="trabajadores autorizados",
    )
    executor_name = models.CharField("responsable de la ejecución", max_length=150)
    checklist = models.JSONField("condiciones verificadas", default=dict, blank=True)
    status = models.CharField(
        "estado", max_length=12, choices=PermitStatus.choices, default=PermitStatus.SOLICITADO
    )
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
        related_name="permits_requested",
    )
    authorized_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="permits_authorized",
    )
    authorized_at = models.DateTimeField("autorizado el", null=True, blank=True)
    closed_at = models.DateTimeField("cerrado el", null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "permiso de trabajo"
        verbose_name_plural = "permisos de trabajo"
        ordering = ("-number",)
        constraints = [
            models.UniqueConstraint(fields=("company", "number"), name="unique_permit_number")
        ]

    def __str__(self) -> str:
        return f"Permiso N° {self.number} · {self.get_work_type_display()}"

    @property
    def required_conditions(self) -> list[str]:
        return CONDICIONES.get(self.work_type, [])

    @property
    def pending_conditions(self) -> list[str]:
        return [c for c in self.required_conditions if not self.checklist.get(c)]

    @property
    def is_current(self) -> bool:
        ahora = timezone.now()
        return (self.status == PermitStatus.AUTORIZADO
                and self.valid_from <= ahora <= self.valid_until)
