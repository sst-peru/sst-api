"""Política de retención de la evidencia fotográfica (US115).

Al vencer el plazo de conservación de la empresa, la fotografía de un hallazgo cerrado se borra
del almacenamiento y el registro documental del hallazgo se conserva: descripción, acción
correctiva, fechas y bitácora siguen disponibles para una fiscalización.
"""
from datetime import timedelta

from django.utils import timezone

from .models import Report, ReportStatus


def purgar_fotos_vencidas() -> str:
    from apps.accounts.models import Company

    ahora = timezone.now()
    eliminadas = 0
    for empresa in Company.objects.all():
        limite = ahora - timedelta(days=empresa.evidence_retention_days)
        vencidos = Report.objects.filter(
            company=empresa, status=ReportStatus.CERRADO, closed_at__lt=limite,
        ).exclude(photo="").exclude(photo__isnull=True)
        for reporte in vencidos:
            reporte.photo.delete(save=False)
            reporte.photo = None
            reporte.photo_purged_at = ahora
            reporte.save(update_fields=["photo", "photo_purged_at", "updated_at"])
            eliminadas += 1
    return f"{eliminadas} fotografías eliminadas por vencer su plazo de conservación"
