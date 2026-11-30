"""Planes de suscripción (US108).

El precio de cada plan todavía no está definido (sección 2.1.1 del informe): el API entrega la
cobertura de trabajadores, que es lo que decide qué plan corresponde. El plan Básico es gratuito
para empresas por debajo del umbral de comité, como propone la matriz de evaluación ética.
"""
from django.db import models


class Plan(models.TextChoices):
    BASICO = "BASICO", "Básico"
    ESTANDAR = "ESTANDAR", "Estándar"
    CORPORATIVO = "CORPORATIVO", "Corporativo"


PLANES = {
    Plan.BASICO: {"max_workers": 19, "price": "Gratuito",
                  "description": "Para empresas con supervisor de SST (menos de 20 trabajadores)."},
    Plan.ESTANDAR: {"max_workers": 200, "price": None,
                    "description": "Comité paritario, contratistas y monitoreo de agentes."},
    Plan.CORPORATIVO: {"max_workers": 5000, "price": None,
                       "description": "Varias sedes, exportación completa y soporte prioritario."},
}


def plan_para(trabajadores: int) -> str:
    for plan, datos in PLANES.items():
        if trabajadores <= datos["max_workers"]:
            return plan
    return Plan.CORPORATIVO
