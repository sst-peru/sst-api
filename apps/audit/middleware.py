from . import context


class AuditContextMiddleware:
    """Limpia el actor al empezar y terminar cada petición.

    Los hilos del servidor se reutilizan: sin esta limpieza, una petición anónima podría
    heredar el usuario de la anterior que atendió el mismo hilo.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        context.clear()
        try:
            return self.get_response(request)
        finally:
            context.clear()
