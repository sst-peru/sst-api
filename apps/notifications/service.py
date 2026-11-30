"""Punto único para avisar a un usuario respetando sus preferencias (US105)."""
from django.conf import settings

from .email import enviar_correo
from .models import DEFAULT_CHANNELS, Notification, NotificationKind, NotificationPreference
from .push import enviar_push

# Plazo de atención sugerido según la severidad, que acompaña al aviso de asignación (US102).
PLAZO_POR_SEVERIDAD = {
    "CRITICA": "24 horas",
    "ALTA": "3 días",
    "MEDIA": "7 días",
    "BAJA": "15 días",
}


def canales(user, kind: str) -> dict:
    """Canales activos del usuario para ese tipo de aviso, con los valores por defecto."""
    pref = NotificationPreference.objects.filter(user=user, kind=kind).first()
    if pref is not None:
        return {"in_app": pref.in_app, "email": pref.email, "push": pref.push}
    return dict(DEFAULT_CHANNELS.get(kind, {"in_app": True, "email": False, "push": False}))


def notificar(user, kind: NotificationKind | str, *, title: str, body: str = "",
              link: str = "", dedupe_key: str = "") -> Notification | None:
    """Crea y envía el aviso por los canales habilitados.

    Devuelve None si el usuario deshabilitó todos los canales de ese tipo o si ya recibió un
    aviso con la misma dedupe_key.
    """
    if user is None or not user.is_active:
        return None
    activos = canales(user, kind)
    if not any(activos.values()):
        return None
    if dedupe_key and Notification.objects.filter(user=user, dedupe_key=dedupe_key).exists():
        return None
    aviso = Notification.objects.create(
        user=user, kind=kind, title=title, body=body, link=link, dedupe_key=dedupe_key,
        in_app=activos["in_app"],
    )
    if activos["email"] and user.email:
        enlace = f"\n\n{settings.FRONTEND_URL}{link}" if link else ""
        aviso.sent_email = enviar_correo(
            kind=f"aviso:{kind}", to=user.email, subject=f"Resguardo · {title}",
            body=f"{body}{enlace}",
        )
    if activos["push"]:
        aviso.sent_push = enviar_push(user, title=title, body=body, data={"link": link})
    aviso.save(update_fields=["sent_email", "sent_push"])
    return aviso


def gestores(company_id):
    """Usuarios que gestionan el SGSST de la empresa: supervisor, comité y administrador."""
    from django.contrib.auth import get_user_model

    from apps.accounts.models import Role

    return get_user_model().objects.filter(
        company_id=company_id, is_active=True,
        role__in=[Role.SUPERVISOR, Role.COMITE, Role.ADMIN],
    )


def avisar_asignacion(report) -> None:
    """US102: al responsable asignado, con la severidad y el plazo sugerido."""
    plazo = PLAZO_POR_SEVERIDAD.get(report.severity, "7 días")
    notificar(
        report.assigned_to, NotificationKind.ASIGNACION,
        title=f"Te asignaron el hallazgo #{report.id}",
        body=(f"Severidad {report.get_severity_display().lower()}. Plazo sugerido de atención: "
              f"{plazo}. {report.description[:160]}").strip(),
        link=f"/reportes/{report.id}",
    )


def avisar_cierre(report) -> None:
    """US101 / TB05: al reportante, con la acción correctiva aplicada."""
    notificar(
        report.reported_by, NotificationKind.CIERRE_REPORTANTE,
        title=f"Se cerró tu reporte #{report.id}",
        body=f"Acción correctiva aplicada: {report.closure_note or 'sin detalle registrado'}.",
        link=f"/reportes/{report.id}",
    )
