from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from weather_routing.serializers import RouteAnalyzeSerializer
from weather_routing.services.exceptions import RoutingAPIError
from weather_routing.services.geocoder import suggest_places
from weather_routing.services.planner import analyze_truck_routes


class HealthAPIView(APIView):
    permission_classes = [AllowAny]

    def get(self, request) -> Response:
        return Response({"status": "ok", "service": "spotter-weather-truck-routing"})


class GeocodeSuggestAPIView(APIView):
    permission_classes = [AllowAny]

    def get(self, request) -> Response:
        q = request.query_params.get("q", "")
        raw_limit = request.query_params.get("limit", "6")
        try:
            limit = min(10, max(1, int(raw_limit)))
        except ValueError:
            limit = 6
        return Response({"results": suggest_places(q, limit=limit)})


class RouteAnalyzeAPIView(APIView):
    permission_classes = [AllowAny]

    def post(self, request) -> Response:
        serializer = RouteAnalyzeSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(
                {"error": "Invalid request parameters.", "details": serializer.errors},
                status=status.HTTP_400_BAD_REQUEST,
            )

        data = serializer.validated_data
        try:
            result = analyze_truck_routes(
                origin_query=data["origin"],
                destination_query=data["destination"],
                departure_time=data.get("departure_time"),
                load_weight_lbs=float(data["load_weight_lbs"]),
                sample_interval_miles=int(data["sample_interval_miles"]),
            )
        except RoutingAPIError as exc:
            return Response({"error": str(exc)}, status=exc.status_code)

        return Response(result, status=status.HTTP_200_OK)
