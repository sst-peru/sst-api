"""Auditoría (TS20, US113), cierre de sesión remoto (US114), retención (US115) y cifrado (TS29)."""
from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import Area, Company, Role
from apps.audit.models import AuditAction, AuditLog
from apps.notifications.tasks import purgar_fotos_vencidas
from apps.reports.models import Report, ReportStatus

User = get_user_model()

PNG = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00"
       b"\x00\x1f\x15\xc4\x89\x00\x00\x00\rIDATx\x9cc\xf8\x0f\x00\x00\x01\x01\x00\x05\x18\xd8N"
       b"\x00\x00\x00\x00IEND\xaeB`\x82")


@pytest.fixture
def empresa(db):
    return Company.objects.create(name="Obras SAC", ruc="20500000003", worker_count=30)


@pytest.fixture
def area(empresa):
    return Area.objects.create(company=empresa, name="Almacén")


@pytest.fixture
def supervisor(empresa):
    return User.objects.create_user(
        username="sup", password="clave-segura-123", company=empresa, role=Role.SUPERVISOR,
        dni="45678912", phone="987654321",
    )


@pytest.fixture
def operario(empresa, area):
    return User.objects.create_user(
        username="op", password="clave-segura-123", company=empresa, area=area,
        role=Role.OPERARIO,
    )


def login(username):
    c = APIClient()
    resp = c.post(reverse("login"), {"username": username, "password": "clave-segura-123"},
                  format="json")
    assert resp.status_code == 200, resp.data
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {resp.data['access']}")
    return c, resp.data


def test_crear_y_modificar_quedan_auditados_con_valores_anteriores(supervisor, area):
    c, _ = login("sup")
    resp = c.post(reverse("report-list"), {"kind": "CONDICION", "area": area.id,
                                           "description": "Piso mojado"}, format="json")
    assert resp.status_code == 201
    reporte_id = resp.data["id"]
    c.patch(reverse("report-detail", args=[reporte_id]), {"description": "Piso mojado y sin cono"},
            format="json")
    creado = AuditLog.objects.get(action=AuditAction.CREAR, resource="reports.report")
    assert creado.user == supervisor and creado.object_id == str(reporte_id)
    cambio = AuditLog.objects.get(action=AuditAction.MODIFICAR, resource="reports.report")
    assert cambio.changes["antes"]["description"] == "Piso mojado"
    assert cambio.changes["despues"]["description"] == "Piso mojado y sin cono"


def test_eliminar_queda_auditado(supervisor, area):
    c, _ = login("sup")
    resp = c.post(reverse("area-list"), {"name": "Taller"}, format="json")
    c.delete(reverse("area-detail", args=[resp.data["id"]]))
    assert AuditLog.objects.filter(action=AuditAction.ELIMINAR, resource="accounts.area").exists()


def test_la_entrada_de_auditoria_no_se_puede_editar_ni_borrar(supervisor):
    entrada = AuditLog.objects.create(user=supervisor, action=AuditAction.CREAR, resource="x")
    entrada.resource = "otro"
    with pytest.raises(PermissionError):
        entrada.save()
    with pytest.raises(PermissionError):
        entrada.delete()
    with pytest.raises(PermissionError):
        AuditLog.objects.filter(pk=entrada.pk).update(resource="otro")
    with pytest.raises(PermissionError):
        AuditLog.objects.all().delete()


def test_exportar_evidencia_queda_registrado(supervisor):
    c, _ = login("sup")
    assert c.get(reverse("export-reports")).status_code == 200
    entrada = AuditLog.objects.get(action=AuditAction.EXPORTAR)
    assert entrada.user == supervisor and "reports" in entrada.object_repr


def test_consultar_la_ficha_de_una_persona_queda_registrado(supervisor, operario):
    c, _ = login("sup")
    c.get(reverse("user-detail", args=[operario.id]))
    assert AuditLog.objects.filter(action=AuditAction.CONSULTAR, resource="accounts.user").exists()


def test_el_operario_no_ve_el_registro_de_auditoria(supervisor, operario):
    c, _ = login("op")
    assert c.get(reverse("audit-log-list")).status_code == 403
    c2, _ = login("sup")
    assert c2.get(reverse("audit-log-list")).status_code == 200


def test_cerrar_todas_las_sesiones_invalida_acceso_y_renovacion(operario):
    c, tokens = login("op")
    assert c.get(reverse("me")).status_code == 200
    assert c.post(reverse("logout-all")).status_code == 204
    assert c.get(reverse("me")).status_code == 401
    renovar = APIClient().post(reverse("token-refresh"), {"refresh": tokens["refresh"]},
                               format="json")
    assert renovar.status_code == 401
    nuevo, _ = login("op")
    assert nuevo.get(reverse("me")).status_code == 200


def test_dni_y_telefono_cifrados_en_la_base(supervisor):
    with connection.cursor() as cursor:
        cursor.execute("SELECT dni, phone FROM accounts_user WHERE id = %s", [supervisor.id])
        dni, telefono = cursor.fetchone()
    assert dni.startswith("enc:") and "45678912" not in dni
    assert telefono.startswith("enc:") and "987654321" not in telefono
    assert User.objects.get(pk=supervisor.pk).dni == "45678912"


def test_el_api_entrega_el_dni_descifrado_a_quien_corresponde(supervisor):
    c, _ = login("sup")
    assert c.get(reverse("me")).data["dni"] == "45678912"


def test_la_foto_vencida_se_elimina_y_el_registro_se_conserva(empresa, area, operario, settings,
                                                             tmp_path):
    settings.MEDIA_ROOT = tmp_path
    viejo = Report.objects.create(
        company=empresa, reported_by=operario, kind="CONDICION", area=area,
        description="Escalera sin baranda", status=ReportStatus.CERRADO,
        closure_note="Se instaló baranda", photo=SimpleUploadedFile("a.png", PNG),
    )
    Report.objects.filter(pk=viejo.pk).update(closed_at=timezone.now() - timedelta(days=2000))
    reciente = Report.objects.create(
        company=empresa, reported_by=operario, kind="CONDICION", area=area,
        status=ReportStatus.CERRADO, closed_at=timezone.now(),
        photo=SimpleUploadedFile("b.png", PNG),
    )
    ruta = viejo.photo.path
    assert "1 fotografías" in purgar_fotos_vencidas()
    viejo.refresh_from_db()
    reciente.refresh_from_db()
    assert not viejo.photo and viejo.photo_purged_at is not None
    assert viejo.closure_note == "Se instaló baranda"
    assert reciente.photo
    import os
    assert not os.path.exists(ruta)
