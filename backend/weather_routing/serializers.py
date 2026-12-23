from rest_framework import serializers


class RouteAnalyzeSerializer(serializers.Serializer):
    origin = serializers.CharField(max_length=255)
    destination = serializers.CharField(max_length=255)
    departure_time = serializers.DateTimeField(required=False, allow_null=True)
    load_weight_lbs = serializers.FloatField(
        required=False, default=35000.0, min_value=0.0, max_value=120000.0
    )
    sample_interval_miles = serializers.ChoiceField(
        choices=[10, 25, 50], required=False, default=25
    )
