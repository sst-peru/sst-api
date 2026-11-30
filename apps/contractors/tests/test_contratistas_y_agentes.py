"""Monitoreo de agentes (US93-US95), contratistas (US96-US98) y permisos de alto riesgo (US99)."""
from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import Area, Company, Role
from apps.agents.models import MonitoringProgram
from apps.contractors.models import Contractor, ContractorDocument
from apps.iperc.models import IpercEntry
from apps.notifications.models import Notification

User = get_user_model()
HOY = timezone.localdate


@pytest.fixture
def empresa(db):
    return Company.objects.create(name="Minera SAC", ruc="20500000004", worker_count=50)


@pytest.fixture
def area(empresa):
    return Area.objects.create(company=empresa, name="Chancado")


@pytest.fixture
def supervisor(empresa):
    return User.objects.create_user(username="sup", password="x", company=empresa,
                                    role=Role.SUPERVISOR)


@pytest.fixture
def operario(empresa, area):
    return User.objects.create_user(username="op", password="x", company=empresa, area=area,
                                    role=Role.OPERARIO)


@pytest.fixture
def contratista(empresa):
    return Contractor.objects.create(
        company=empresa, name="Montajes Andinos SAC", ruc="20600000001", activity="Montaje",
        contract_start=HOY() - timedelta(days=30), contract_end=HOY() + timedelta(days=180),
        sst_contact_name="Luis Ramos",
    )


def cliente(user):
    c = APIClient()
    c.force_authenticate(user=user)
    return c


# --- Monitoreo de agentes ---

def medir(c, area, valor, limite="85"):
    return c.post(reverse("agent-measurement-list"), {
        "area": area.id, "agent_type": "FISICO", "agent": "Ruido", "measured_value": valor,
        "permissible_limit": limite, "unit": "dB(A)",
    }, format="json")


def test_la_medicion_registra_si_excede_el_limite(supervisor, area):
    resp = medir(cliente(supervisor), area, "92.5")
    assert resp.status_code == 201
    assert resp.data["exceeds_limit"] is True
    assert "IPERC" in resp.data["suggestion"]
    assert medir(cliente(supervisor), area, "70").data["exceeds_limit"] is False


def test_la_medicion_fuera_de_limite_genera_la_entrada_iperc(supervisor, area):
    c = cliente(supervisor)
    medicion = medir(c, area, "92.5").data
    resp = c.post(reverse("agent-measurement-generate-iperc", args=[medicion["id"]]))
    assert resp.status_code == 201
    entrada = IpercEntry.objects.get()
    assert "Ruido" in entrada.hazard and entrada.area == area
    assert c.post(reverse("agent-measurement-generate-iperc", args=[medicion["id"]])).status_code == 400


def test_solo_las_que_exceden(supervisor, area):
    c = cliente(supervisor)
    medir(c, area, "92.5")
    medir(c, area, "60")
    assert c.get(reverse("agent-measurement-list"), {"exceeds": "true"}).data["count"] == 1


def test_el_operario_consulta_pero_no_registra_mediciones(operario, area):
    assert medir(cliente(operario), area, "90").status_code == 403
    assert cliente(operario).get(reverse("agent-measurement-list")).status_code == 200


def test_el_monitoreo_vencido_aparece_con_las_inspecciones_y_avisa(empresa, supervisor, area):
    MonitoringProgram.objects.create(
        company=empresa, area=area, agent_type="QUIMICO", agent="Sílice",
        frequency="TRIMESTRAL", next_due=HOY() - timedelta(days=2), responsible=supervisor,
    )
    resp = cliente(supervisor).get(reverse("metrics-inspection-compliance"))
    assert resp.data["overdue_monitoring"] == 1
    call_command("tareas_programadas")
    assert Notification.objects.filter(user=supervisor, kind="MONITOREO_VENCIDO").count() == 1


def test_medir_un_programa_mueve_su_vencimiento(empresa, supervisor, area):
    programa = MonitoringProgram.objects.create(
        company=empresa, area=area, agent_type="FISICO", agent="Ruido", frequency="MENSUAL",
        next_due=HOY(),
    )
    cliente(supervisor).post(reverse("agent-measurement-list"), {
        "program": programa.id, "area": area.id, "agent_type": "FISICO", "agent": "Ruido",
        "measured_value": "80", "permissible_limit": "85", "unit": "dB(A)",
    }, format="json")
    programa.refresh_from_db()
    assert programa.next_due == HOY() + timedelta(days=30)


# --- Contratistas ---

def test_registrar_contratista_con_ruc_y_vigencia(supervisor):
    resp = cliente(supervisor).post(reverse("contractor-list"), {
        "name": "Eléctricas del Sur", "ruc": "20600000009", "activity": "Instalaciones",
        "contract_start": str(HOY()), "contract_end": str(HOY() + timedelta(days=90)),
        "sst_contact_name": "Ana Paz",
    }, format="json")
    assert resp.status_code == 201
    assert resp.data["is_observed"] is False
    malo = cliente(supervisor).post(reverse("contractor-list"), {
        "name": "X", "ruc": "123", "activity": "Y", "contract_start": str(HOY()),
        "contract_end": str(HOY()), "sst_contact_name": "Z",
    }, format="json")
    assert malo.status_code == 400 and "ruc" in malo.data


def test_documento_vencido_deja_observada_a_la_contratista(supervisor, contratista):
    ContractorDocument.objects.create(contractor=contratista, kind="SCTR",
                                      expires_on=HOY() - timedelta(days=1))
    datos = cliente(supervisor).get(reverse("contractor-detail", args=[contratista.id])).data
    assert datos["is_observed"] is True
    assert "SCTR" in datos["observations"][0]
    observadas = cliente(supervisor).get(reverse("contractor-list"), {"observed": "true"}).data
    assert [c["id"] for c in observadas] == [contratista.id]


def test_el_reporte_del_trabajador_contratista_muestra_su_contratista(empresa, area, supervisor,
                                                                       contratista):
    trabajador = User.objects.create_user(username="ct1", password="x", company=empresa,
                                          role=Role.OPERARIO, contractor=contratista)
    resp = cliente(trabajador).post(reverse("report-list"), {"kind": "CONDICION", "area": area.id},
                                    format="json")
    assert resp.status_code == 201
    visto = cliente(supervisor).get(reverse("report-detail", args=[resp.data["id"]])).data
    assert visto["contractor_name"] == "Montajes Andinos SAC"


def test_el_reporte_anonimo_no_revela_la_contratista(empresa, area, supervisor, contratista):
    trabajador = User.objects.create_user(username="ct2", password="x", company=empresa,
                                          role=Role.OPERARIO, contractor=contratista)
    resp = cliente(trabajador).post(reverse("report-list"), {
        "kind": "ACTO", "area": area.id, "is_anonymous": True}, format="json")
    visto = cliente(supervisor).get(reverse("report-detail", args=[resp.data["id"]])).data
    assert visto["contractor_name"] is None


# --- Permisos de trabajo de alto riesgo ---

def solicitar(c, area, **extra):
    datos = {
        "area": area.id, "work_type": "ALTURA", "description": "Cambio de luminarias a 6 m",
        "valid_from": timezone.now().isoformat(),
        "valid_until": (timezone.now() + timedelta(hours=8)).isoformat(),
        "executor_name": "Pedro Huamán", **extra,
    }
    return c.post(reverse("work-permit-list"), datos, format="json")


def test_el_permiso_se_numera_y_no_se_autoriza_sin_condiciones(supervisor, operario, area):
    resp = solicitar(cliente(operario), area)
    assert resp.status_code == 201 and resp.data["number"] == 1
    assert len(resp.data["pending_conditions"]) == 3
    assert solicitar(cliente(operario), area).data["number"] == 2
    c = cliente(supervisor)
    sin = c.post(reverse("work-permit-authorize", args=[resp.data["id"]]), {}, format="json")
    assert sin.status_code == 400 and "Faltan verificar" in str(sin.data)
    condiciones = {k: True for k in resp.data["required_conditions"]}
    ok = c.post(reverse("work-permit-authorize", args=[resp.data["id"]]),
                {"checklist": condiciones}, format="json")
    assert ok.status_code == 200
    assert ok.data["status"] == "AUTORIZADO" and ok.data["is_current"] is True
    assert ok.data["authorized_by"] == supervisor.id


def test_el_operario_no_autoriza_permisos(operario, area):
    resp = solicitar(cliente(operario), area)
    assert cliente(operario).post(
        reverse("work-permit-authorize", args=[resp.data["id"]]), {}, format="json"
    ).status_code == 403


def test_no_se_emite_permiso_a_contratista_observada(supervisor, area, contratista):
    ContractorDocument.objects.create(contractor=contratista, kind="SCTR",
                                      expires_on=HOY() - timedelta(days=1))
    resp = solicitar(cliente(supervisor), area, contractor=contratista.id)
    assert resp.status_code == 400 and "observada" in str(resp.data)


def test_la_vigencia_debe_ser_coherente(supervisor, area):
    resp = solicitar(cliente(supervisor), area,
                     valid_until=(timezone.now() - timedelta(hours=1)).isoformat())
    assert resp.status_code == 400


def test_otra_empresa_no_ve_los_permisos(supervisor, area):
    solicitar(cliente(supervisor), area)
    otra = Company.objects.create(name="Otra", ruc="20500000099", worker_count=5)
    ajeno = User.objects.create_user(username="aj", password="x", company=otra,
                                     role=Role.SUPERVISOR)
    assert cliente(ajeno).get(reverse("work-permit-list")).data["count"] == 0
