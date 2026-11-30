"""Elección del comité (US122), tablero PDF (US123), comparar periodos (US124), empresa (US107),
planes (US108) y exportación completa (US109)."""
import io
import json
import zipfile
from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import Area, Company, Role
from apps.committee.models import Committee
from apps.reports.models import Report, ReportStatus

User = get_user_model()


@pytest.fixture
def empresa(db):
    return Company.objects.create(name="Obras SAC", ruc="20500000005", worker_count=30,
                                  plan="ESTANDAR")


@pytest.fixture
def area(empresa):
    return Area.objects.create(company=empresa, name="Obra")


@pytest.fixture
def admin(empresa):
    return User.objects.create_user(username="adm", password="x", company=empresa,
                                    role=Role.ADMIN, dni="40000001")


@pytest.fixture
def supervisor(empresa):
    return User.objects.create_user(username="sup", password="x", company=empresa,
                                    role=Role.SUPERVISOR)


@pytest.fixture
def operario(empresa, area):
    return User.objects.create_user(username="op", password="x", company=empresa, area=area,
                                    role=Role.OPERARIO)


@pytest.fixture
def comite(empresa):
    hoy = timezone.localdate()
    return Committee.objects.create(company=empresa, period_start=hoy,
                                    period_end=hoy + timedelta(days=730))


def cliente(user):
    c = APIClient()
    c.force_authenticate(user=user)
    return c


def reporte(empresa, area, autor, dias_atras, cerrado_en_horas=None, **extra):
    r = Report.objects.create(company=empresa, reported_by=autor, kind="CONDICION", area=area,
                              **extra)
    creado = timezone.now() - timedelta(days=dias_atras)
    cambios = {"created_at": creado}
    if cerrado_en_horas is not None:
        cambios.update(status=ReportStatus.CERRADO,
                       closed_at=creado + timedelta(hours=cerrado_en_horas))
    Report.objects.filter(pk=r.pk).update(**cambios)
    return r


# --- US122 ---

def test_eleccion_con_candidatos_y_elegidos(supervisor, comite):
    c = cliente(supervisor)
    hoy = timezone.localdate()
    eleccion = c.post(reverse("committee-election-list"), {
        "convened_on": str(hoy - timedelta(days=15)), "held_on": str(hoy),
        "period_start": str(hoy), "period_end": str(hoy + timedelta(days=730)),
        "minutes": "Votación secreta con 28 votantes.",
    }, format="json")
    assert eleccion.status_code == 201
    for nombre, votos, elegido in [("Luis Ramos", 15, True), ("Carmen Rojas", 9, True),
                                   ("Pedro Soto", 4, False)]:
        r = c.post(reverse("election-candidate-list"), {
            "election": eleccion.data["id"], "full_name": nombre, "votes": votos,
            "is_elected": elegido,
        }, format="json")
        assert r.status_code == 201
    datos = c.get(reverse("committee-election-detail", args=[eleccion.data["id"]])).data
    assert datos["elected"] == ["Luis Ramos", "Carmen Rojas"]
    assert datos["total_votes"] == 28


def test_la_eleccion_no_puede_ser_antes_de_la_convocatoria(supervisor, comite):
    hoy = timezone.localdate()
    r = cliente(supervisor).post(reverse("committee-election-list"), {
        "convened_on": str(hoy), "held_on": str(hoy - timedelta(days=1)),
        "period_start": str(hoy), "period_end": str(hoy + timedelta(days=10)),
    }, format="json")
    assert r.status_code == 400


def test_el_operario_no_registra_elecciones(operario, comite):
    hoy = timezone.localdate()
    r = cliente(operario).post(reverse("committee-election-list"), {
        "convened_on": str(hoy), "held_on": str(hoy), "period_start": str(hoy),
        "period_end": str(hoy + timedelta(days=10)),
    }, format="json")
    assert r.status_code == 403


# --- US124 y US123 ---

def test_comparar_periodos_calcula_la_variacion(empresa, area, operario, supervisor):
    reporte(empresa, area, operario, dias_atras=5, cerrado_en_horas=10)
    reporte(empresa, area, operario, dias_atras=6, cerrado_en_horas=20)
    reporte(empresa, area, operario, dias_atras=40, cerrado_en_horas=50)
    datos = cliente(supervisor).get(reverse("metrics-compare"), {"days": 30}).data
    assert datos["current"]["reports"] == 2
    assert datos["previous"]["reports"] == 1
    assert datos["current"]["mttr_hours"] == 15.0
    assert datos["previous"]["mttr_hours"] == 50.0
    assert datos["variation"]["mttr_hours"]["trend"] == "mejora"
    assert datos["variation"]["mttr_hours"]["delta"] == -35.0


def test_tablero_en_pdf(empresa, area, operario, supervisor):
    reporte(empresa, area, operario, dias_atras=3, cerrado_en_horas=5, severity="CRITICA")
    r = cliente(supervisor).get(reverse("export-dashboard"), {"days": 30})
    assert r.status_code == 200
    assert r["Content-Type"] == "application/pdf"
    assert r.content.startswith(b"%PDF")


def test_el_operario_no_exporta_el_tablero(operario):
    assert cliente(operario).get(reverse("export-dashboard")).status_code == 403


# --- US107 y US108 ---

def test_bajar_de_20_trabajadores_pasa_a_modo_supervisor(admin, comite, empresa):
    assert comite.is_supervisor_mode is False
    r = cliente(admin).patch(reverse("company"), {"worker_count": 12}, format="json")
    assert r.status_code == 200 and r.data["requires_committee"] is False
    comite.refresh_from_db()
    assert comite.is_supervisor_mode is True


def test_la_suscripcion_muestra_plan_cobertura_y_renovacion(admin):
    datos = cliente(admin).get(reverse("subscription")).data
    assert datos["plan"] == "ESTANDAR" and datos["covered_workers"] == 200
    assert datos["worker_count"] == 30 and datos["renewal_date"]
    basico = next(p for p in datos["plans"] if p["plan"] == "BASICO")
    assert basico["fits"] is False


def test_cambiar_de_plan_valida_la_cobertura(admin, supervisor):
    assert cliente(supervisor).put(reverse("subscription"), {"plan": "CORPORATIVO"},
                                   format="json").status_code == 403
    malo = cliente(admin).put(reverse("subscription"), {"plan": "BASICO"}, format="json")
    assert malo.status_code == 400
    ok = cliente(admin).put(reverse("subscription"), {"plan": "CORPORATIVO"}, format="json")
    assert ok.status_code == 200 and ok.data["plan"] == "CORPORATIVO"


def test_no_se_declaran_mas_trabajadores_que_los_del_plan(admin):
    r = cliente(admin).patch(reverse("company"), {"worker_count": 500}, format="json")
    assert r.status_code == 400 and "plan" in str(r.data["worker_count"])


def test_la_empresa_nueva_arranca_en_el_plan_que_le_corresponde(db):
    r = APIClient().post(reverse("register-company"), {
        "name": "Taller SAC", "ruc": "20512345678", "address": "Lima", "worker_count": 8,
        "username": "dueno", "password": "clave-segura-123",
        "password_confirm": "clave-segura-123", "first_name": "Ana",
        "last_name": "Paz", "email": "ana@taller.pe", "dni": "41234567", "phone": "999888777",
    }, format="json")
    assert r.status_code == 201, r.data
    assert Company.objects.get(ruc="20512345678").plan == "BASICO"


# --- US109 ---

def test_exportacion_completa_en_formato_abierto(empresa, area, admin, operario):
    reporte(empresa, area, operario, dias_atras=1, description="Cable pelado")
    otra = Company.objects.create(name="Ajena", ruc="20500000077", worker_count=5)
    r = cliente(admin).get(reverse("export-full"))
    assert r.status_code == 200 and r["Content-Type"] == "application/zip"
    zf = zipfile.ZipFile(io.BytesIO(r.content))
    nombres = zf.namelist()
    assert "json/reports.report.json" in nombres and "csv/reports.report.csv" in nombres
    reportes = json.loads(zf.read("json/reports.report.json"))
    assert reportes[0]["description"] == "Cable pelado"
    usuarios = json.loads(zf.read("json/accounts.user.json"))
    assert all("password" not in u for u in usuarios)
    assert {u["username"] for u in usuarios} == {"adm", "op"}
    empresas = json.loads(zf.read("json/accounts.company.json"))
    assert [e["ruc"] for e in empresas] == [empresa.ruc] and otra.ruc not in str(empresas)


def test_solo_el_administrador_exporta_todo(supervisor):
    assert cliente(supervisor).get(reverse("export-full")).status_code == 403
