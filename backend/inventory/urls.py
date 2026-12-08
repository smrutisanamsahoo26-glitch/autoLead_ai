"""Inventory URL routes."""

from rest_framework.routers import DefaultRouter

from inventory.views import InventoryVehicleViewSet

router = DefaultRouter()
router.register("", InventoryVehicleViewSet, basename="inventory")

urlpatterns = router.urls
