"""Indicadores del SGSST de un periodo, compartidos por la comparación (US124) y el PDF (US123)."""
from datetime import timedelta

from django.db.models import Avg, Count, F, Q
from django.utils import timezone

from .models import Report, ReportStatus


def _horas(duracion) -> float | None:
    return round(duracion.total_seconds() / 3600, 2) if duracion is not None else None


def indicadores(company_id: int, desde, hasta) -> dict:
    """Indicadores del periodo [desde, hasta)."""
    from apps.accidents.models import Accident
    from apps.committee.models import Agreement
    from apps.inspections.models import Inspection, InspectionStatus

    reportes = Report.objects.filter(company=company_id, created_at__gte=desde,
                                     created_at__lt=hasta)
    cerrados = Report.objects.filter(
        company=company_id, closed_at__isnull=False, closed_at__gte=desde, closed_at__lt=hasta,
    ).annotate(resolucion=F("closed_at") - F("created_at"))
    mttr = cerrados.aggregate(avg=Avg("resolucion"))["avg"]
    por_severidad = {
        fila["severity"]: {"mttr_hours": _horas(fila["avg"]), "closed": fila["total"]}
        for fila in cerrados.values("severity").annotate(avg=Avg("resolucion"), total=Count("id"))
    }
    inspecciones = Inspection.objects.filter(
        schedule__company=company_id, due_date__gte=desde.date(), due_date__lt=hasta.date(),
    ).aggregate(
        programadas=Count("id"),
        realizadas=Count("id", filter=Q(status=InspectionStatus.REALIZADA)),
    )
    programadas = inspecciones["programadas"] or 0
    acuerdos = Agreement.objects.filter(
        meeting__committee__company=company_id, due_date__gte=desde.date(),
        due_date__lt=hasta.date(),
    ).aggregate(total=Count("id"), cumplidos=Count("id", filter=Q(status="CUMPLIDO")))
    total_reportes = reportes.count()
    total_cerrados = reportes.filter(status=ReportStatus.CERRADO).count()
    return {
        "from": desde.date().isoformat(),
        "to": (hasta - timedelta(seconds=1)).date().isoformat(),
        "reports": total_reportes,
        "critical_reports": reportes.filter(severity="CRITICA").count(),
        "closed_reports": total_cerrados,
        "closure_rate_pct": round(total_cerrados / total_reportes * 100, 1) if total_reportes else None,
        "mttr_hours": _horas(mttr),
        "mttr_by_severity": por_severidad,
        "inspections_scheduled": programadas,
        "inspections_performed": inspecciones["realizadas"],
        "inspection_compliance_pct": (
            round(inspecciones["realizadas"] / programadas * 100, 1) if programadas else None
        ),
        "agreements_due": acuerdos["total"],
        "agreements_done": acuerdos["cumplidos"],
        "accidents": Accident.objects.filter(
            company=company_id, occurred_at__gte=desde, occurred_at__lt=hasta
        ).count(),
    }


# Indicadores donde subir es mejorar; en el resto (MTTR, accidentes, críticos) bajar es mejorar.
MAYOR_ES_MEJOR = {"closure_rate_pct", "inspection_compliance_pct", "reports"}
COMPARABLES = (
    "reports", "critical_reports", "closure_rate_pct", "mttr_hours",
    "inspection_compliance_pct", "accidents",
)


def comparar(company_id: int, dias: int, hasta=None) -> dict:
    """US124: el periodo actual frente al inmediatamente anterior de la misma duración."""
    hasta = hasta or timezone.now()
    actual = indicadores(company_id, hasta - timedelta(days=dias), hasta)
    anterior = indicadores(company_id, hasta - timedelta(days=2 * dias), hasta - timedelta(days=dias))
    variaciones = {}
    for clave in COMPARABLES:
        a, b = actual.get(clave), anterior.get(clave)
        if a is None or b is None:
            variaciones[clave] = {"delta": None, "delta_pct": None, "trend": "sin_datos"}
            continue
        delta = round(a - b, 2)
        if delta == 0:
            tendencia = "igual"
        else:
            mejora = delta > 0 if clave in MAYOR_ES_MEJOR else delta < 0
            tendencia = "mejora" if mejora else "empeora"
        variaciones[clave] = {
            "delta": delta,
            "delta_pct": round(delta / b * 100, 1) if b else None,
            "trend": tendencia,
        }
    return {"window_days": dias, "current": actual, "previous": anterior, "variation": variaciones}
