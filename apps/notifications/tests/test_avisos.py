"""Pruebas de los avisos (EP17), sus preferencias (US105) y las tareas programadas (TS18)."""
from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import Area, Company, Role
from apps.committee.models import Agreement, Committee, Meeting
from apps.notifications.models import (
    DeviceToken,
    Notification,
    NotificationKind,
    NotificationPreference,
    PushLog,
    PushStatus,
    TaskRun,
    TaskStatus,
)
from apps.notifications.tasks import ejecutar
from apps.reports.models import Report

User = get_user_model()


@pytest.fixture(autouse=True)
def _correo_en_memoria(settings):
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"


@pytest.fixture
def empresa(db):
    return Company.objects.create(name="Obras SAC", ruc="20500000002", worker_count=30)


@pytest.fixture
def area(empresa):
    return Area.objects.create(company=empresa, name="Obra Civil")


@pytest.fixture
def operario(empresa, area):
    return User.objects.create_user(
        username="op", password="x", email="op@obras.pe", company=empresa, area=area,
        role=Role.OPERARIO,
    )


@pytest.fixture
def supervisor(empresa):
    return User.objects.create_user(
        username="sup", password="x", email="sup@obras.pe", company=empresa,
        role=Role.SUPERVISOR,
    )


def cliente(user):
    c = APIClient()
    c.force_authenticate(user=user)
    return c


def reporte(empresa, area, autor, **extra):
    return Report.objects.create(
        company=empresa, reported_by=autor, kind="CONDICION", area=area,
        description="Cable pelado junto al tablero", **extra,
    )


def test_asignar_avisa_al_responsable_con_severidad_y_plazo(empresa, area, operario, supervisor):
    r = reporte(empresa, area, operario, severity="ALTA")
    resp = cliente(supervisor).post(
        reverse("report-assign", args=[r.id]), {"assigned_to": operario.id}, format="json"
    )
    assert resp.status_code == 200
    aviso = Notification.objects.get(user=operario, kind=NotificationKind.ASIGNACION)
    assert "alta" in aviso.body and "3 días" in aviso.body
    assert aviso.sent_email is True
    assert mail.outbox[-1].to == ["op@obras.pe"]


def test_cerrar_avisa_al_reportante_con_la_accion_correctiva(empresa, area, operario, supervisor):
    r = reporte(empresa, area, operario)
    resp = cliente(supervisor).post(
        reverse("report-close", args=[r.id]), {"closure_note": "Se reemplazó el cable"},
        format="json",
    )
    assert resp.status_code == 200
    aviso = Notification.objects.get(user=operario, kind=NotificationKind.CIERRE_REPORTANTE)
    assert "Se reemplazó el cable" in aviso.body


def test_las_preferencias_apagan_el_aviso(empresa, area, operario, supervisor):
    resp = cliente(operario).put(
        reverse("notification-preferences"),
        [{"kind": "ASIGNACION", "in_app": False, "email": False, "push": False}],
        format="json",
    )
    assert resp.status_code == 200
    asignacion = next(p for p in resp.data if p["kind"] == "ASIGNACION")
    assert asignacion["in_app"] is False
    r = reporte(empresa, area, operario)
    cliente(supervisor).post(
        reverse("report-assign", args=[r.id]), {"assigned_to": operario.id}, format="json"
    )
    assert not Notification.objects.filter(user=operario, kind="ASIGNACION").exists()


def test_solo_correo_no_aparece_en_la_bandeja(empresa, area, operario, supervisor):
    NotificationPreference.objects.create(
        user=operario, kind="ASIGNACION", in_app=False, email=True, push=False
    )
    r = reporte(empresa, area, operario)
    cliente(supervisor).post(
        reverse("report-assign", args=[r.id]), {"assigned_to": operario.id}, format="json"
    )
    assert Notification.objects.get(user=operario).sent_email is True
    assert cliente(operario).get(reverse("notification-list")).data["count"] == 0


def test_marcar_como_leidas(empresa, area, operario, supervisor):
    r = reporte(empresa, area, operario)
    cliente(supervisor).post(reverse("report-close", args=[r.id]), {"closure_note": "ok"},
                             format="json")
    c = cliente(operario)
    assert c.get(reverse("notification-unread-count")).data["unread"] == 1
    c.post(reverse("notification-read-all"))
    assert c.get(reverse("notification-unread-count")).data["unread"] == 0


def test_un_usuario_no_ve_avisos_ajenos(empresa, area, operario, supervisor):
    r = reporte(empresa, area, operario)
    cliente(supervisor).post(reverse("report-close", args=[r.id]), {"closure_note": "ok"},
                             format="json")
    aviso = Notification.objects.get(user=operario)
    assert cliente(supervisor).post(reverse("notification-read", args=[aviso.id])).status_code == 404


def test_critico_sin_asignar_avisa_una_sola_vez(empresa, area, operario, supervisor):
    r = reporte(empresa, area, operario, severity="CRITICA")
    Report.objects.filter(pk=r.pk).update(created_at=timezone.now() - timedelta(hours=30))
    call_command("tareas_programadas")
    call_command("tareas_programadas")
    avisos = Notification.objects.filter(user=supervisor, kind="HALLAZGO_CRITICO")
    assert avisos.count() == 1
    assert "30 horas" in avisos.get().body


def test_critico_reciente_no_avisa(empresa, area, operario, supervisor):
    reporte(empresa, area, operario, severity="CRITICA")
    call_command("tareas_programadas")
    assert not Notification.objects.filter(kind="HALLAZGO_CRITICO").exists()


def test_acuerdo_por_vencer_avisa_al_responsable(empresa, supervisor, operario):
    hoy = timezone.localdate()
    comite = Committee.objects.create(company=empresa, period_start=hoy, period_end=hoy)
    acta = Meeting.objects.create(committee=comite, number=1, date=hoy)
    Agreement.objects.create(meeting=acta, description="Señalizar la escalera",
                             responsible=operario, due_date=hoy + timedelta(days=3))
    Agreement.objects.create(meeting=acta, description="Lejano", responsible=operario,
                             due_date=hoy + timedelta(days=20))
    call_command("tareas_programadas")
    avisos = Notification.objects.filter(user=operario, kind="ACUERDO_POR_VENCER")
    assert avisos.count() == 1
    assert "Señalizar la escalera" in avisos.get().body


def test_resumen_diario_al_comite(empresa, area, operario, supervisor):
    empresa.daily_summary_hour = 0
    empresa.save()
    reporte(empresa, area, operario, severity="CRITICA")
    call_command("tareas_programadas")
    resumen = Notification.objects.get(user=supervisor, kind="RESUMEN_DIARIO")
    assert "Hallazgos abiertos: 1 (críticos: 1)" in resumen.body
    assert not Notification.objects.filter(user=operario, kind="RESUMEN_DIARIO").exists()


def test_la_tarea_que_falla_se_reintenta_y_queda_registrada(db):
    llamadas = []

    def falla():
        llamadas.append(1)
        raise RuntimeError("sin conexión")

    corrida = ejecutar("prueba", falla, espera=0)
    assert len(llamadas) == 3
    assert corrida.status == TaskStatus.FALLIDA and "sin conexión" in corrida.detail
    assert TaskRun.objects.filter(name="prueba").exists()


def test_push_sin_proveedor_queda_registrado(empresa, area, operario, supervisor):
    resp = cliente(operario).post(
        reverse("notification-devices"), {"token": "abc123", "platform": "android"}, format="json"
    )
    assert resp.status_code == 201
    r = reporte(empresa, area, operario)
    cliente(supervisor).post(reverse("report-close", args=[r.id]), {"closure_note": "ok"},
                             format="json")
    assert PushLog.objects.get(device__token="abc123").status == PushStatus.SIN_PROVEEDOR


def test_el_token_se_reasigna_si_cambia_el_usuario(operario, supervisor):
    cliente(operario).post(reverse("notification-devices"), {"token": "t1"}, format="json")
    cliente(supervisor).post(reverse("notification-devices"), {"token": "t1"}, format="json")
    assert DeviceToken.objects.get(token="t1").user == supervisor


def test_historial_de_tareas_solo_para_gestores(operario, supervisor):
    call_command("tareas_programadas")
    assert cliente(operario).get(reverse("task-runs")).status_code == 403
    assert cliente(supervisor).get(reverse("task-runs")).data["count"] >= 3
