from django.conf import settings
from django.contrib import admin
from django.urls import include, path, re_path
from django.views.generic import RedirectView
from django.views.static import serve
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

urlpatterns = [
    # La raiz no sirve contenido: el API no tiene pagina. Mandamos al visitante a la
    # documentacion, que es lo unico navegable que ofrece el servicio.
    path("", RedirectView.as_view(url="/api/docs/", permanent=False), name="root"),
    path("admin/", admin.site.urls),
    path("api/v1/auth/", include("apps.accounts.urls")),
    path("api/v1/", include("apps.reports.urls")),
    path("api/v1/", include("apps.accidents.urls")),
    path("api/v1/", include("apps.iperc.urls")),
    path("api/v1/", include("apps.epp.urls")),
    path("api/v1/", include("apps.inspections.urls")),
    path("api/v1/", include("apps.experiments.urls")),
    path("api/v1/", include("apps.committee.urls")),
    path("api/v1/", include("apps.exports.urls")),
    path("api/v1/", include("apps.training.urls")),
    path("api/v1/", include("apps.riskmap.urls")),
    path("api/v1/", include("apps.documents.urls")),
    path("api/v1/", include("apps.monitoring.urls")),
    path("api/v1/", include("apps.notifications.urls")),
    path("api/v1/", include("apps.audit.urls")),
    path("api/v1/", include("apps.agents.urls")),
    path("api/v1/", include("apps.contractors.urls")),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui"),
]

# Fotos y documentos subidos guardados en disco (sin bucket). El ayudante static() de Django
# solo funciona con DEBUG, así que en producción sin bucket las fotos daban 404; aquí se sirven
# siempre que SERVE_MEDIA esté activo. Con bucket no hace falta: el API entrega enlaces firmados.
if settings.SERVE_MEDIA:
    urlpatterns += [
        re_path(
            rf"^{settings.MEDIA_URL.lstrip('/')}(?P<path>.*)$",
            serve,
            {"document_root": settings.MEDIA_ROOT},
        ),
    ]
