"""Exportación completa de los datos de una empresa (US109).

Genera un .zip con cada tabla en JSON y en CSV —formatos abiertos que cualquier herramienta
lee— más los archivos subidos (fotos, planos, documentos). Así la empresa puede llevarse toda
su información sin depender del proveedor.
"""
import csv
import io
import json
import zipfile
from collections import deque

from django.apps import apps
from django.core.serializers.json import DjangoJSONEncoder
from django.db import models
from django.utils import timezone

# Datos que no se entregan: credenciales y telemetría interna del servicio.
EXCLUIR_CAMPOS = {"password", "token_version"}
EXCLUIR_MODELOS = {"monitoring.clienterror", "monitoring.backuplog", "notifications.devicetoken",
                   "notifications.pushlog", "notifications.taskrun", "notifications.emaillog"}


def _ruta_a_empresa(modelo, profundidad=4) -> str | None:
    """Camino de búsqueda (company__..., schedule__company, ...) desde el modelo hasta Company."""
    Company = apps.get_model("accounts", "Company")
    if modelo is Company:
        return "pk"
    cola = deque([(modelo, "")])
    vistos = {modelo}
    while cola:
        actual, ruta = cola.popleft()
        if ruta.count("__") >= profundidad:
            continue
        for campo in actual._meta.concrete_fields:
            if not isinstance(campo, models.ForeignKey):
                continue
            destino = campo.related_model
            nueva = f"{ruta}__{campo.name}" if ruta else campo.name
            if destino is Company:
                return nueva
            if destino not in vistos:
                vistos.add(destino)
                cola.append((destino, nueva))
    return None


def _modelos():
    for modelo in apps.get_models():
        etiqueta = f"{modelo._meta.app_label}.{modelo._meta.model_name}"
        if modelo.__module__.startswith("apps.") and etiqueta not in EXCLUIR_MODELOS:
            yield etiqueta, modelo


def _fila(objeto) -> dict:
    fila = {}
    for campo in objeto._meta.concrete_fields:
        if campo.name in EXCLUIR_CAMPOS:
            continue
        valor = getattr(objeto, campo.attname)
        if isinstance(campo, models.FileField):
            valor = valor.name if valor else ""
        fila[campo.name] = valor
    return fila


def generar(company) -> bytes:
    buffer = io.BytesIO()
    resumen = {"empresa": company.name, "ruc": company.ruc,
               "generado_el": timezone.localtime().isoformat(), "tablas": {}}
    archivos = set()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        for etiqueta, modelo in _modelos():
            ruta = _ruta_a_empresa(modelo)
            if ruta is None:
                continue
            filas = [_fila(o) for o in modelo._base_manager.filter(**{ruta: company.pk})]
            resumen["tablas"][etiqueta] = len(filas)
            if not filas:
                continue
            zf.writestr(f"json/{etiqueta}.json",
                        json.dumps(filas, cls=DjangoJSONEncoder, ensure_ascii=False, indent=1))
            salida = io.StringIO()
            escritor = csv.DictWriter(salida, fieldnames=list(filas[0].keys()))
            escritor.writeheader()
            for fila in filas:
                escritor.writerow({k: json.dumps(v, cls=DjangoJSONEncoder, ensure_ascii=False)
                                   if isinstance(v, dict | list) else v for k, v in fila.items()})
            zf.writestr(f"csv/{etiqueta}.csv", "﻿" + salida.getvalue())
            for campo in modelo._meta.concrete_fields:
                if isinstance(campo, models.FileField):
                    archivos.update(
                        (campo.storage, f[campo.name]) for f in filas if f[campo.name]
                    )
        for almacenamiento, nombre in sorted(archivos, key=lambda x: x[1]):
            try:
                with almacenamiento.open(nombre, "rb") as origen:
                    zf.writestr(f"archivos/{nombre}", origen.read())
            except (FileNotFoundError, OSError):
                resumen.setdefault("archivos_no_encontrados", []).append(nombre)
        zf.writestr("LEEME.json", json.dumps(resumen, ensure_ascii=False, indent=1))
    return buffer.getvalue()
