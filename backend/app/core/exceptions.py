class OfficeFlowException(Exception):
    """Excepción base de OfficeFlow AI."""

    def __init__(self, message: str):
        self.message = message
        super().__init__(message)


class ServiceUnavailableError(OfficeFlowException):
    """Un servicio externo o infraestructura no está disponible."""


class ResourceNotFoundError(OfficeFlowException):
    """No se encontró un recurso solicitado."""


class BusinessRuleError(OfficeFlowException):
    """Una operación incumple una regla de negocio."""

class AuthenticationError(OfficeFlowException):
    pass