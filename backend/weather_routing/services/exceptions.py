class RoutingAPIError(Exception):
    status_code: int = 400


class InvalidLocationError(RoutingAPIError):
    status_code: int = 400


class ExternalServiceError(RoutingAPIError):
    status_code: int = 502
