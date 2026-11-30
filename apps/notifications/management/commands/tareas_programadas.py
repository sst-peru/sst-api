"""Ejecuta las tareas periódicas del servidor (TS18).

    python manage.py tareas_programadas            # una pasada, para cron cada hora
    python manage.py tareas_programadas --loop     # queda corriendo, una pasada por hora
"""
import time

from django.core.management.base import BaseCommand

from apps.notifications.tasks import ejecutar_todas


class Command(BaseCommand):
    help = "Calcula vencimientos y envía recordatorios; deja registro de cada ejecución."

    def add_arguments(self, parser):
        parser.add_argument("--loop", action="store_true", help="Repetir indefinidamente.")
        parser.add_argument("--interval", type=int, default=3600, help="Segundos entre pasadas.")

    def handle(self, *args, **opts):
        while True:
            for corrida in ejecutar_todas():
                estilo = self.style.SUCCESS if corrida.status == "OK" else self.style.ERROR
                self.stdout.write(estilo(
                    f"{corrida.name}: {corrida.get_status_display()} "
                    f"({corrida.attempts} intento(s)) · {corrida.detail}"
                ))
            if not opts["loop"]:
                break
            time.sleep(opts["interval"])
