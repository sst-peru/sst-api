import uuid

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import Area, Company, Role
from apps.reports.models import Report, ReportAction, ReportStatus

User = get_user_model()


@pytest.fixture
def company(db):
    return Company.objects.create(name="Demo SAC", ruc="20100000001", worker_count=30)


@pytest.fixture
def area(company):
    return Area.objects.create(company=company, name="Obra Civil")


@pytest.fixture
def operario(company, area):
    return User.objects.create_user(
        username="op1", password="x", company=company, area=area, role=Role.OPERARIO
    )


@pytest.fixture
def supervisor(company):
    return User.objects.create_user(
        username="sup", password="x", company=company, role=Role.SUPERVISOR
    )


def auth_client(user):
    client = APIClient()
    client.force_authenticate(user=user)
    return client


def test_operario_crea_reporte_minimo(operario, area):
    """El flujo rápido manda lo mínimo: tipo, área y foto. Nada más es obligatorio."""
    client = auth_client(operario)
    response = client.post(
        reverse("report-list"),
        {"kind": "CONDICION", "area": area.id, "form_variant": "rapido"},
        format="json",
    )
    assert response.status_code == 201
    assert response.data["status"] == ReportStatus.ABIERTO
    assert response.data["reported_by"] == operario.id


def test_sincronizacion_offline_no_duplica(operario, area):
    """Reenviar el mismo client_uuid devuelve el reporte existente, no crea otro."""
    client = auth_client(operario)
    payload = {
        "client_uuid": str(uuid.uuid4()),
        "kind": "ACTO",
        "area": area.id,
        "synced_offline": True,
    }
    first = client.post(reverse("report-list"), payload, format="json")
    second = client.post(reverse("report-list"), payload, format="json")
    assert first.status_code == 201
    assert second.status_code == 200
    assert first.data["id"] == second.data["id"]
    assert Report.objects.count() == 1


def test_un_uuid_de_otra_empresa_no_devuelve_el_reporte_ajeno(operario, area):
    """Seguridad: el reintento solo es idempotente para el autor del reporte."""
    otra = Company.objects.create(name="Otra empresa SAC", ruc="20999999999", worker_count=10)
    otra_area = Area.objects.create(company=otra, name="Planta")
    ajeno = User.objects.create_user(
        username="ajeno", password="x", company=otra, area=otra_area, role=Role.OPERARIO
    )
    uuid_compartido = str(uuid.uuid4())
    Report.objects.create(
        company=otra, reported_by=ajeno, kind="ACTO", area=otra_area,
        client_uuid=uuid_compartido, description="dato de otra empresa",
    )

    response = auth_client(operario).post(
        reverse("report-list"),
        {"client_uuid": uuid_compartido, "kind": "ACTO", "area": area.id},
        format="json",
    )

    assert response.status_code == 409
    assert "description" not in response.data
    assert Report.objects.filter(company=operario.company).count() == 0


def test_operario_no_ve_reportes_de_otros(operario, supervisor, area, company):
    Report.objects.create(company=company, reported_by=supervisor, kind="ACTO", area=area)
    response = auth_client(operario).get(reverse("report-list"))
    assert response.status_code == 200
    assert response.data["count"] == 0


def test_operario_no_puede_cerrar(operario, area, company):
    report = Report.objects.create(company=company, reported_by=operario, kind="ACTO", area=area)
    response = auth_client(operario).post(
        reverse("report-close", args=[report.id]), {"closure_note": "listo"}, format="json"
    )
    assert response.status_code == 403


def test_supervisor_cierra_y_calcula_mttr(supervisor, operario, area, company):
    report = Report.objects.create(company=company, reported_by=operario, kind="ACTO", area=area)
    client = auth_client(supervisor)
    close = client.post(
        reverse("report-close", args=[report.id]),
        {"closure_note": "Se cambió el andamio"},
        format="json",
    )
    assert close.status_code == 200
    report.refresh_from_db()
    assert report.status == ReportStatus.CERRADO
    assert report.closed_at is not None
    assert report.resolution_hours is not None

    metrics = client.get(reverse("metrics-mttr"))
    assert metrics.status_code == 200
    assert metrics.data["closed_reports"] == 1
    assert metrics.data["mttr_hours"] is not None


def test_asignar_pasa_a_en_proceso(supervisor, operario, area, company):
    report = Report.objects.create(company=company, reported_by=operario, kind="ACTO", area=area)
    response = auth_client(supervisor).post(
        reverse("report-assign", args=[report.id]),
        {"assigned_to": supervisor.id, "note": "Lo veo hoy"},
        format="json",
    )
    assert response.status_code == 200
    assert response.data["status"] == ReportStatus.EN_PROCESO
    assert len(response.data["actions"]) == 1


def test_variante_es_estable_por_usuario(operario, db):
    from apps.experiments.models import Experiment

    exp = Experiment.objects.create(
        key="report_form", name="A/B", variants=["rapido", "largo"], is_active=True
    )
    primera = exp.variant_for(operario.id)
    assert primera in {"rapido", "largo"}
    assert primera == exp.variant_for(operario.id)


def test_occurred_at_puede_ser_anterior_al_registro(operario, area, company):
    """Caso offline real: el reporte ocurrió ayer en la mina y sincroniza hoy."""
    ayer = timezone.now() - timezone.timedelta(days=1)
    report = Report.objects.create(
        company=company, reported_by=operario, kind="CONDICION", area=area, occurred_at=ayer
    )
    assert report.occurred_at < report.created_at


# --- Reporte anónimo (US116) ---


def crear_anonimo(user, area, anonimo=True):
    return auth_client(user).post(
        reverse("report-list"),
        {
            "kind": "ACTO",
            "area": area.id,
            "description": "El encargado de turno trabaja en altura sin arnés.",
            "is_anonymous": anonimo,
        },
        format="json",
    )


def test_el_supervisor_no_ve_quien_hizo_un_reporte_anonimo(operario, supervisor, area):
    """Si el jefe del área puede ver quién lo reportó, la opción no sirve para nada."""
    creado = crear_anonimo(operario, area)
    assert creado.status_code == 201

    visto = auth_client(supervisor).get(reverse("report-detail", args=[creado.data["id"]]))

    assert visto.status_code == 200
    assert visto.data["is_anonymous"] is True
    assert visto.data["reported_by_name"] == "Anónimo"
    assert visto.data["reported_by"] is None


def test_el_autor_si_se_ve_a_si_mismo_en_su_reporte_anonimo(operario, area):
    """Tiene que poder seguir su propio reporte: el anonimato es frente a los demás."""
    creado = crear_anonimo(operario, area)

    visto = auth_client(operario).get(reverse("report-detail", args=[creado.data["id"]]))

    assert visto.data["reported_by"] == operario.id
    assert visto.data["reported_by_name"] != "Anónimo"


def test_la_identidad_se_guarda_aunque_no_se_exponga(operario, area):
    """Hace falta en la base para el aislamiento por empresa y para que el autor lo vea."""
    creado = crear_anonimo(operario, area)

    assert Report.objects.get(id=creado.data["id"]).reported_by_id == operario.id


def test_un_reporte_normal_sigue_mostrando_su_autor(operario, supervisor, area):
    creado = crear_anonimo(operario, area, anonimo=False)

    visto = auth_client(supervisor).get(reverse("report-detail", args=[creado.data["id"]]))

    assert visto.data["is_anonymous"] is False
    assert visto.data["reported_by"] == operario.id


def test_la_bitacora_tambien_oculta_al_autor_anonimo(operario, supervisor, area):
    creado = crear_anonimo(operario, area)
    reporte = Report.objects.get(id=creado.data["id"])
    ReportAction.objects.create(report=reporte, author=operario, note="Lo vi otra vez hoy.")

    visto = auth_client(supervisor).get(reverse("report-detail", args=[reporte.id]))
    autores = {a["author_name"] for a in visto.data["actions"]}

    assert autores == {"Anónimo"}


# --- Ubicación opcional y revocable (US112) ---


def test_con_la_ubicacion_apagada_el_servidor_no_la_guarda(operario, area):
    """La decisión no puede quedar solo en el cliente: una app vieja seguiría enviándola."""
    operario.location_sharing = False
    operario.save()

    creado = auth_client(operario).post(
        reverse("report-list"),
        {"kind": "CONDICION", "area": area.id, "latitude": "-12.046374", "longitude": "-77.042793"},
        format="json",
    )

    assert creado.status_code == 201
    assert creado.data["latitude"] is None
    assert creado.data["longitude"] is None


def test_con_la_ubicacion_encendida_se_guarda_normalmente(operario, area):
    creado = auth_client(operario).post(
        reverse("report-list"),
        {"kind": "CONDICION", "area": area.id, "latitude": "-12.046374", "longitude": "-77.042793"},
        format="json",
    )

    assert creado.status_code == 201
    assert creado.data["latitude"] is not None


def test_el_reporte_no_necesita_ubicacion_para_crearse(operario, area):
    creado = auth_client(operario).post(
        reverse("report-list"), {"kind": "CONDICION", "area": area.id}, format="json"
    )

    assert creado.status_code == 201
    assert creado.data["latitude"] is None
# --- Conflictos de sincronización (TS31) ---


def test_un_reintento_idempotente_se_anuncia_en_la_cabecera(operario, area):
    """Así el cliente sabe que no creó nada y puede sacar el reporte de su cola local."""
    identificador = str(uuid.uuid4())
    datos = {"kind": "CONDICION", "area": area.id, "client_uuid": identificador}

    primera = auth_client(operario).post(reverse("report-list"), datos, format="json")
    segunda = auth_client(operario).post(reverse("report-list"), datos, format="json")

    assert primera.status_code == 201
    assert "X-Idempotent-Replay" not in primera
    assert segunda.status_code == 200
    assert segunda["X-Idempotent-Replay"] == "true"


def test_editar_con_una_base_desactualizada_devuelve_conflicto(operario, supervisor, area):
    """El celular estuvo sin señal y el supervisor cerró el hallazgo en el medio."""
    creado = auth_client(operario).post(
        reverse("report-list"), {"kind": "CONDICION", "area": area.id}, format="json"
    )
    reporte = Report.objects.get(id=creado.data["id"])
    base_vieja = reporte.updated_at.isoformat()

    auth_client(supervisor).post(
        reverse("report-close", args=[reporte.id]),
        {"closure_note": "Se señalizó la zona."},
        format="json",
    )

    conflicto = auth_client(supervisor).patch(
        reverse("report-detail", args=[reporte.id]),
        {"description": "Otra cosa", "base_updated_at": base_vieja},
        format="json",
    )

    assert conflicto.status_code == 409
    assert conflicto.data["code"] == "sync_conflict"
    assert conflicto.data["server_version"]["status"] == ReportStatus.CERRADO
    assert conflicto.data["your_base_updated_at"] == base_vieja


def test_editar_con_la_base_al_dia_funciona(operario, supervisor, area):
    creado = auth_client(operario).post(
        reverse("report-list"), {"kind": "CONDICION", "area": area.id}, format="json"
    )
    reporte = Report.objects.get(id=creado.data["id"])

    respuesta = auth_client(supervisor).patch(
        reverse("report-detail", args=[reporte.id]),
        {"description": "Descripción corregida", "base_updated_at": reporte.updated_at.isoformat()},
        format="json",
    )

    assert respuesta.status_code == 200
    assert respuesta.data["description"] == "Descripción corregida"


def test_sin_base_updated_at_se_conserva_el_comportamiento_de_siempre(
    operario, supervisor, area
):
    """La comprobación es opcional: quien no la manda escribe como antes."""
    creado = auth_client(operario).post(
        reverse("report-list"), {"kind": "CONDICION", "area": area.id}, format="json"
    )

    respuesta = auth_client(supervisor).patch(
        reverse("report-detail", args=[creado.data["id"]]),
        {"description": "Sin control de concurrencia"},
        format="json",
    )

    assert respuesta.status_code == 200


def test_cerrar_con_una_base_desactualizada_tambien_da_conflicto(operario, supervisor, area):
    creado = auth_client(operario).post(
        reverse("report-list"), {"kind": "CONDICION", "area": area.id}, format="json"
    )
    reporte = Report.objects.get(id=creado.data["id"])
    base_vieja = reporte.updated_at.isoformat()
    auth_client(supervisor).post(
        reverse("report-assign", args=[reporte.id]), {"assigned_to": supervisor.id}, format="json"
    )

    conflicto = auth_client(supervisor).post(
        reverse("report-close", args=[reporte.id]),
        {"closure_note": "Listo", "base_updated_at": base_vieja},
        format="json",
    )

    assert conflicto.status_code == 409
