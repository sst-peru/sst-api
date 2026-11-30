from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import DeviceView, NotificationViewSet, PreferencesView, TaskRunListView

router = DefaultRouter()
router.register("notifications", NotificationViewSet, basename="notification")

urlpatterns = [
    path("notifications/preferences/", PreferencesView.as_view(), name="notification-preferences"),
    path("notifications/devices/", DeviceView.as_view(), name="notification-devices"),
    path("notifications/task-runs/", TaskRunListView.as_view(), name="task-runs"),
    path("", include(router.urls)),
]
