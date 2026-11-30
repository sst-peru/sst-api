from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import ContractorDocumentViewSet, ContractorViewSet, WorkPermitViewSet

router = DefaultRouter()
router.register("contractors/documents", ContractorDocumentViewSet, basename="contractor-document")
router.register("contractors", ContractorViewSet, basename="contractor")
router.register("work-permits", WorkPermitViewSet, basename="work-permit")

urlpatterns = [path("", include(router.urls))]
