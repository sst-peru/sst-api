"""Tablero de indicadores en PDF para el informe mensual a la gerencia (US123)."""
from io import BytesIO

from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

SEVERIDADES = {"CRITICA": "Crítica", "ALTA": "Alta", "MEDIA": "Media", "BAJA": "Baja"}


def _valor(v, sufijo=""):
    return "—" if v is None else f"{v}{sufijo}"


def _variacion(var: dict) -> str:
    if var["trend"] == "sin_datos":
        return "Sin datos previos"
    signo = "+" if var["delta"] > 0 else ""
    texto = {"mejora": "mejora", "empeora": "empeora", "igual": "sin cambio"}[var["trend"]]
    return f"{signo}{var['delta']} ({texto})"


def generar(company, comparacion: dict, demo: bool) -> bytes:
    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm,
                            topMargin=2 * cm, bottomMargin=2 * cm,
                            title=f"Tablero de SST - {company.name}")
    estilos = getSampleStyleSheet()
    actual, anterior, var = comparacion["current"], comparacion["previous"], comparacion["variation"]
    ahora = timezone.localtime()
    partes = [
        Paragraph("Tablero de indicadores del SGSST", estilos["Title"]),
        Paragraph(f"{company.name} · RUC {company.ruc}", estilos["Normal"]),
        Paragraph(
            f"Periodo: {actual['from']} al {actual['to']} ({comparacion['window_days']} días) · "
            f"Generado el {ahora:%d/%m/%Y a las %H:%M}", estilos["Normal"],
        ),
    ]
    if demo:
        partes.append(Paragraph(
            "<b>Datos de demostración:</b> no corresponden a una operación real.",
            estilos["Normal"],
        ))
    partes.append(Spacer(1, 0.5 * cm))

    filas = [
        ["Indicador", "Periodo actual", "Periodo anterior", "Variación"],
        ["Reportes registrados", _valor(actual["reports"]), _valor(anterior["reports"]),
         _variacion(var["reports"])],
        ["Reportes críticos", _valor(actual["critical_reports"]),
         _valor(anterior["critical_reports"]), _variacion(var["critical_reports"])],
        ["Tasa de cierre", _valor(actual["closure_rate_pct"], " %"),
         _valor(anterior["closure_rate_pct"], " %"), _variacion(var["closure_rate_pct"])],
        ["MTTR (horas)", _valor(actual["mttr_hours"]), _valor(anterior["mttr_hours"]),
         _variacion(var["mttr_hours"])],
        ["Cumplimiento de inspecciones", _valor(actual["inspection_compliance_pct"], " %"),
         _valor(anterior["inspection_compliance_pct"], " %"),
         _variacion(var["inspection_compliance_pct"])],
        ["Accidentes e incidentes", _valor(actual["accidents"]), _valor(anterior["accidents"]),
         _variacion(var["accidents"])],
        ["Acuerdos del comité cumplidos",
         f"{actual['agreements_done']} de {actual['agreements_due']}",
         f"{anterior['agreements_done']} de {anterior['agreements_due']}", ""],
    ]
    tabla = Table(filas, colWidths=[6 * cm, 3.4 * cm, 3.4 * cm, 4.2 * cm])
    tabla.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E2A32")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#C9D1D6")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#EEF2F4")]),
        ("FONTSIZE", (0, 0), (-1, -1), 9.5),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ]))
    partes += [tabla, Spacer(1, 0.6 * cm), Paragraph("MTTR por severidad", estilos["Heading2"])]

    severidad = [["Severidad", "Hallazgos cerrados", "MTTR (horas)"]]
    for clave, nombre in SEVERIDADES.items():
        dato = actual["mttr_by_severity"].get(clave)
        severidad.append([nombre, _valor(dato and dato["closed"]),
                          _valor(dato and dato["mttr_hours"])])
    tabla2 = Table(severidad, colWidths=[6 * cm, 5 * cm, 5 * cm])
    tabla2.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E2A32")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#C9D1D6")),
        ("FONTSIZE", (0, 0), (-1, -1), 9.5),
    ]))
    partes.append(tabla2)
    doc.build(partes)
    return buffer.getvalue()
