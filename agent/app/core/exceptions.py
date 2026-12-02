class AgentException(Exception):
    """Excepción base del servicio Agent."""


class ServiceUnavailableError(AgentException):
    """El modelo de lenguaje no está disponible."""