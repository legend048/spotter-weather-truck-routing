from django.urls import path

from weather_routing.views import GeocodeSuggestAPIView, HealthAPIView, RouteAnalyzeAPIView

urlpatterns = [
    path("api/health/", HealthAPIView.as_view(), name="api-health"),
    path("api/geocode/", GeocodeSuggestAPIView.as_view(), name="api-geocode"),
    path("api/routes/analyze/", RouteAnalyzeAPIView.as_view(), name="api-routes-analyze"),
]
