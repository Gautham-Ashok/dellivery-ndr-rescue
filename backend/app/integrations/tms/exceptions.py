"""Only fixed categories cross the client boundary."""


class TMSError(Exception):
    category = "tms_error"

    def __init__(self):
        super().__init__(self.category)


class ConfigurationError(TMSError):
    category = "configuration"


class AuthenticationError(TMSError):
    category = "authentication"


class RateLimitError(TMSError):
    category = "rate_limit"


class NotFoundError(TMSError):
    category = "not_found"


class InvalidRequestError(TMSError):
    category = "invalid_request"


class InvalidResponseError(TMSError):
    category = "invalid_response"


class ServiceError(TMSError):
    category = "temporary_service"


class TransportError(TMSError):
    category = "transport"


class PaginationError(TMSError):
    category = "pagination"


class UncertainWrite(TMSError):
    category = "outcome_uncertain"
