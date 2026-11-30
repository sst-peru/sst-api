"""Tareas periódicas del servidor (TS18).

El comando `python manage.py tareas_programadas` ejecuta todas las tareas de TAREAS: cada una
deja una fila en TaskRun con su resultado y, si falla, se reintenta hasta tres veces antes de
registrarse como fallida. En producción se agenda cada hora (cron, systemd timer o el
programador de la plataforma); con `--loop` el propio comando queda corriendo.

Cada tarea es idempotente: correrla dos veces en la misma hora no repite avisos, porque cada
aviso lleva una dedupe_key.
"""
import time
from datetime import timedelta

from django.db.models import Q
from django.utils import timezone

from .models import NotificationKind, TaskRun, TaskStatus
from .service import gestores, notificar

MAX_INTENTOS = 3


def avisar_criticos_sin_asignar() -> str:
    """US100 / TB04: hallazgo crítico abierto más de 24 horas sin responsable."""
    from apps.reports.models import Report, ReportStatus

    limite = timezone.now() - timedelta(hours=24)
    pendientes = Report.objects.filter(
        severity="CRITICA", status=ReportStatus.ABIERTO, assigned_to__isnull=True,
        created_at__lte=limite,
    ).select_related("area")
    avisos = 0
    for reporte in pendientes:
        horas = int((timezone.now() - reporte.created_at).total_seconds() // 3600)
        for usuario in gestores(reporte.company_id):
            if notificar(
                usuario, NotificationKind.HALLAZGO_CRITICO,
                title=f"Hallazgo crítico #{reporte.id} sin responsable",
                body=(f"Lleva {horas} horas abierto sin asignar"
                      f"{' en ' + reporte.area.name if reporte.area else ''}. "
                      f"{reporte.description[:160]}"),
                link=f"/reportes/{reporte.id}", dedupe_key=f"critico-{reporte.id}",
            ):
                avisos += 1
    return f"{pendientes.count()} hallazgos críticos sin asignar, {avisos} avisos enviados"


def avisar_acuerdos_por_vencer() -> str:
    """US104: tres días antes del plazo de un acuerdo del comité, a su responsable."""
    from apps.committee.models import Agreement, AgreementStatus

    hoy = timezone.localdate()
    proximos = Agreement.objects.filter(
        status__in=[AgreementStatus.PENDIENTE, AgreementStatus.EN_PROCESO],
        due_date__gte=hoy, due_date__lte=hoy + timedelta(days=3), responsible__isnull=False,
    ).select_related("responsible", "meeting")
    avisos = 0
    for acuerdo in proximos:
        if notificar(
            acuerdo.responsible, NotificationKind.ACUERDO_POR_VENCER,
            title="Un acuerdo del comité vence pronto",
            body=(f"«{acuerdo.description[:140]}» vence el "
                  f"{acuerdo.due_date.strftime('%d/%m/%Y')} (acta N° {acuerdo.meeting.number})."),
            link="/comite", dedupe_key=f"acuerdo-{acuerdo.id}-{acuerdo.due_date.isoformat()}",
        ):
            avisos += 1
    return f"{proximos.count()} acuerdos por vencer, {avisos} avisos enviados"


def resumen_diario() -> str:
    """US103: a la hora configurada por la empresa, resumen de lo abierto y lo vencido."""
    from django.contrib.auth import get_user_model

    from apps.accounts.models import Company, Role
    from apps.committee.models import Agreement, AgreementStatus
    from apps.inspections.models import Inspection, InspectionStatus
    from apps.reports.models import Report, ReportStatus

    ahora = timezone.localtime()
    hoy = ahora.date()
    enviados = 0
    for empresa in Company.objects.filter(daily_summary_hour__lte=ahora.hour):
        abiertos = Report.objects.filter(
            company=empresa, status__in=[ReportStatus.ABIERTO, ReportStatus.EN_PROCESO]
        )
        criticos = abiertos.filter(severity="CRITICA").count()
        vencidas = Inspection.objects.filter(
            schedule__company=empresa, status=InspectionStatus.PENDIENTE, due_date__lt=hoy
        ).count()
        por_vencer = Agreement.objects.filter(
            meeting__committee__company=empresa,
            status__in=[AgreementStatus.PENDIENTE, AgreementStatus.EN_PROCESO],
            due_date__gte=hoy, due_date__lte=hoy + timedelta(days=7),
        ).count()
        cuerpo = (
            f"Hallazgos abiertos: {abiertos.count()} (críticos: {criticos}).\n"
            f"Inspecciones vencidas: {vencidas}.\n"
            f"Acuerdos del comité que vencen en los próximos 7 días: {por_vencer}."
        )
        destinatarios = get_user_model().objects.filter(company=empresa, is_active=True).filter(
            Q(role__in=[Role.COMITE, Role.SUPERVISOR])
            | Q(committee_memberships__is_active=True)
        ).distinct()
        for usuario in destinatarios:
            if notificar(
                usuario, NotificationKind.RESUMEN_DIARIO,
                title=f"Resumen del {hoy.strftime('%d/%m/%Y')}", body=cuerpo, link="/",
                dedupe_key=f"resumen-{empresa.id}-{hoy.isoformat()}",
            ):
                enviados += 1
    return f"{enviados} resúmenes enviados"


def purgar_fotos_vencidas() -> str:
    """US115: elimina las fotos de hallazgos cerrados que superaron el plazo de retención."""
    from apps.reports.retention import purgar_fotos_vencidas as purgar

    return purgar()


def avisar_monitoreos_vencidos() -> str:
    """US95: el monitoreo programado que venció sin medición avisa a su responsable."""
    from apps.agents.models import MonitoringProgram

    vencidos = MonitoringProgram.objects.filter(
        is_active=True, next_due__lt=timezone.localdate()
    ).select_related("area", "responsible")
    avisos = 0
    for programa in vencidos:
        destinatarios = [programa.responsible] if programa.responsible else list(
            gestores(programa.company_id)
        )
        for usuario in destinatarios:
            if notificar(
                usuario, NotificationKind.MONITOREO_VENCIDO,
                title=f"Monitoreo vencido: {programa.agent}",
                body=(f"El monitoreo de {programa.agent} en {programa.area.name} venció el "
                      f"{programa.next_due:%d/%m/%Y} y no tiene medición registrada."),
                link="/monitoreo-agentes",
                dedupe_key=f"monitoreo-{programa.id}-{programa.next_due.isoformat()}",
            ):
                avisos += 1
    return f"{vencidos.count()} monitoreos vencidos, {avisos} avisos enviados"


# Lista de tareas que ejecuta el comando. Otras apps agregan las suyas aquí.
TAREAS = [
    ("avisar_criticos_sin_asignar", avisar_criticos_sin_asignar),
    ("avisar_acuerdos_por_vencer", avisar_acuerdos_por_vencer),
    ("resumen_diario", resumen_diario),
    ("purgar_fotos_vencidas", purgar_fotos_vencidas),
    ("avisar_monitoreos_vencidos", avisar_monitoreos_vencidos),
]


def registrar(nombre: str, funcion) -> None:
    if nombre not in {n for n, _ in TAREAS}:
        TAREAS.append((nombre, funcion))


def ejecutar(nombre: str, funcion, *, espera: float = 1.0) -> TaskRun:
    """Ejecuta una tarea con reintentos y deja constancia del resultado."""
    inicio = timezone.now()
    ultimo_error = ""
    for intento in range(1, MAX_INTENTOS + 1):
        try:
            detalle = funcion() or ""
        except Exception as error:  # noqa: BLE001 - se registra y se reintenta
            ultimo_error = f"{type(error).__name__}: {error}"
            if intento < MAX_INTENTOS:
                time.sleep(espera * intento)
            continue
        return TaskRun.objects.create(
            name=nombre, started_at=inicio, finished_at=timezone.now(),
            status=TaskStatus.OK, attempts=intento, detail=detalle,
        )
    return TaskRun.objects.create(
        name=nombre, started_at=inicio, finished_at=timezone.now(),
        status=TaskStatus.FALLIDA, attempts=MAX_INTENTOS, detail=ultimo_error,
    )


def ejecutar_todas(*, espera: float = 1.0) -> list[TaskRun]:
    return [ejecutar(nombre, funcion, espera=espera) for nombre, funcion in list(TAREAS)]
