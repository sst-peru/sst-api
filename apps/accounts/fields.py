"""Campos cifrados en reposo (TS29, Ley N° 29733).

El DNI y el teléfono se guardan cifrados con Fernet (AES-128 en modo CBC con HMAC-SHA256). La
clave es FIELD_ENCRYPTION_KEY; si no se configura, se deriva de SECRET_KEY para que el entorno
de desarrollo funcione sin pasos extra. En producción debe configurarse una clave propia y
guardarse aparte: sin ella los datos no se pueden leer.

Un valor que no se pueda descifrar se devuelve tal cual: así conviven las filas antiguas en
texto plano hasta que la migración de datos las cifra.
"""
import base64
import hashlib
from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.core.validators import MaxLengthValidator
from django.db import models

PREFIJO = "enc:"


@lru_cache(maxsize=4)
def _fernet(clave: str) -> Fernet:
    if not clave:
        clave = base64.urlsafe_b64encode(
            hashlib.sha256(settings.SECRET_KEY.encode("utf-8")).digest()
        ).decode("ascii")
    return Fernet(clave.encode("ascii"))


def fernet() -> Fernet:
    return _fernet(getattr(settings, "FIELD_ENCRYPTION_KEY", ""))


def cifrar(valor: str) -> str:
    if not valor or valor.startswith(PREFIJO):
        return valor
    return PREFIJO + fernet().encrypt(valor.encode("utf-8")).decode("ascii")


def descifrar(valor: str) -> str:
    if not valor or not valor.startswith(PREFIJO):
        return valor
    try:
        return fernet().decrypt(valor[len(PREFIJO):].encode("ascii")).decode("utf-8")
    except InvalidToken:
        return valor


class EncryptedCharField(models.CharField):
    """CharField que cifra al guardar y descifra al leer.

    max_length limita el texto plano; la columna se crea con espacio para el texto cifrado.
    No admite búsquedas por contenido: el valor guardado cambia en cada cifrado.
    """

    def __init__(self, *args, plain_max_length=None, **kwargs):
        self.plain_max_length = plain_max_length or kwargs.get("max_length") or 64
        kwargs["max_length"] = 255
        kwargs["validators"] = [
            *kwargs.get("validators", []), MaxLengthValidator(self.plain_max_length)
        ]
        super().__init__(*args, **kwargs)

    def deconstruct(self):
        name, path, args, kwargs = super().deconstruct()
        kwargs["plain_max_length"] = self.plain_max_length
        kwargs.pop("max_length", None)
        kwargs["validators"] = [
            v for v in kwargs.get("validators", []) if not isinstance(v, MaxLengthValidator)
        ]
        if not kwargs["validators"]:
            kwargs.pop("validators")
        return name, path, args, kwargs

    def from_db_value(self, value, expression, connection):
        return descifrar(value) if value is not None else value

    def to_python(self, value):
        value = super().to_python(value)
        return descifrar(value) if isinstance(value, str) else value

    def get_prep_value(self, value):
        value = super().get_prep_value(value)
        return cifrar(value) if isinstance(value, str) else value
