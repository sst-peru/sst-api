from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import MeasurementViewSet, MonitoringProgramViewSet

router = DefaultRouter()
router.register("agents/programs", MonitoringProgramViewSet, basename="agent-program")
router.register("agents/measurements", MeasurementViewSet, basename="agent-measurement")

urlpatterns = [path("", include(router.urls))]
