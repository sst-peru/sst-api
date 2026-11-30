"""Envío de notificaciones push al celular (TS17).

El proveedor se configura con PUSH_BACKEND. Con "fcm" se usa Firebase Cloud Messaging (API HTTP
v1) con la cuenta de servicio de FCM_CREDENTIALS_FILE; sin proveedor, cada push queda
registrado como "sin proveedor" para que el aviso no se pierda en silencio y siga visible
dentro de la aplicación.
"""
import json
import logging

from django.conf import settings

from .models import DeviceToken, PushLog, PushStatus

logger = logging.getLogger("sst.push")


def _enviar_fcm(token: str, title: str, body: str, data: dict) -> None:
    # Import diferido: google-auth solo es necesario si se configura FCM.
    from google.auth.transport.requests import AuthorizedSession
    from google.oauth2 import service_account

    credenciales = service_account.Credentials.from_service_account_file(
        settings.FCM_CREDENTIALS_FILE,
        scopes=["https://www.googleapis.com/auth/firebase.messaging"],
    )
    with open(settings.FCM_CREDENTIALS_FILE, encoding="utf-8") as archivo:
        proyecto = json.load(archivo)["project_id"]
    respuesta = AuthorizedSession(credenciales).post(
        f"https://fcm.googleapis.com/v1/projects/{proyecto}/messages:send",
        json={"message": {"token": token, "notification": {"title": title, "body": body},
                          "data": {k: str(v) for k, v in data.items()}}},
        timeout=10,
    )
    respuesta.raise_for_status()


def enviar_push(user, *, title: str, body: str, data: dict | None = None) -> bool:
    """Envía el aviso a todos los dispositivos del usuario. Devuelve True si llegó a alguno."""
    enviado = False
    for device in DeviceToken.objects.filter(user=user):
        if getattr(settings, "PUSH_BACKEND", "") != "fcm":
            PushLog.objects.create(device=device, title=title, status=PushStatus.SIN_PROVEEDOR)
            continue
        try:
            _enviar_fcm(device.token, title, body, data or {})
        except Exception as error:  # noqa: BLE001 - el fallo del proveedor se registra
            logger.warning("No se pudo enviar el push", extra={"status": 502})
            PushLog.objects.create(
                device=device, title=title, status=PushStatus.FALLIDO, error=str(error)
            )
            continue
        PushLog.objects.create(device=device, title=title, status=PushStatus.ENVIADO)
        enviado = True
    return enviado
