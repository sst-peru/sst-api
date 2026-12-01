"""Valor crítico de la t de Student, sin dependencias externas.

Con grupos de pocos sujetos la aproximación normal (z = 1,96) subestima la incertidumbre: con
dos usuarios por variante el valor crítico real de Welch ronda 8 o más. Se calcula la
distribución t integrando su densidad (regla de Simpson) y se invierte por bisección; para
el tamaño de este experimento es exacto a la centésima y tarda milisegundos.
"""
from functools import lru_cache
from math import gamma, pi, sqrt


def _densidad(t: float, gl: float) -> float:
    return gamma((gl + 1) / 2) / (sqrt(gl * pi) * gamma(gl / 2)) * (1 + t * t / gl) ** (-(gl + 1) / 2)


def _acumulada(x: float, gl: float, pasos: int = 4000) -> float:
    h = x / pasos
    suma = _densidad(0, gl) + _densidad(x, gl)
    for i in range(1, pasos):
        suma += (4 if i % 2 else 2) * _densidad(i * h, gl)
    return 0.5 + suma * h / 3


@lru_cache(maxsize=256)
def t_critico(gl: float, confianza: float = 0.95) -> float:
    """Valor t tal que P(|T| <= t) = confianza con gl grados de libertad."""
    if gl >= 200:
        return 1.96
    objetivo = 0.5 + confianza / 2
    bajo, alto = 0.0, 500.0
    for _ in range(60):
        medio = (bajo + alto) / 2
        if _acumulada(medio, gl) < objetivo:
            bajo = medio
        else:
            alto = medio
    return (bajo + alto) / 2


def grados_welch(va: float, na: int, vb: float, nb: int) -> float:
    """Grados de libertad de Welch-Satterthwaite."""
    a, b = va / na, vb / nb
    denominador = (a * a) / (na - 1) + (b * b) / (nb - 1)
    return (a + b) ** 2 / denominador if denominador else float(na + nb - 2)
