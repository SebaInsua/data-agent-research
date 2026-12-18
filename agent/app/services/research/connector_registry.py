"""ConnectorRegistry - Registro global de conectores."""

from typing import Dict, List, Optional, Type, Any
import logging


# ÚNICO registro global coherente (no mezclar modelos)
_connector_registry_map: Dict[str, Type[Any]] = {}  # Registro global persistente


class ConnectorRegistry:
    """Implementación coherente con único registro global.
    
    Reglas:
    - Único _registry global (sin duplicados ni mezclas)
    - register(connector_class): método de clase que usa registry global
    - get_connector_class(source_name): recuperación por nombre explícito
    - Identificadores explícitos y estables
    """
    
    def __init__(self) -> None:
        pass  # No instanciar _registry local - usar siempre el global
    
    @classmethod  
    def register(cls, connector_class: Type[Any], name: Optional[str] = None) -> str:
        """Corrección 2: Implementar register coherente usando solo registry global."""
        
        if not connector_class or not isinstance(connector_class, type):
            raise TypeError(
                f"connector_class must be a class instance, got: {{type(connector_class).__name__}}."
            )
        
        # Usar parámetro 'name' explícito si proporcionado
        if name is not None and name.strip():
            registered_name = name.strip()
        else:
            # Inferir del nombre de clase
            class_name = connector_class.__name__
            if "mock" in class_name.lower():
                registered_name = f"{class_name.lower()}_mock"
            else:
                registered_name = class_name.lower().replace("connector", "")
        
        # Validar que no está vacío
        if not registered_name or registered_name in ("", "unknown"):
            raise ValueError(
                f"Could not determine a valid source_name for class: {{class_name}}."
            )
        
        # Manejar duplicados con logging apropiado
        if registered_name in _connector_registry_map:
            logger = logging.getLogger(__name__)
            logger.warning(
                f"Connector '{{registered_name}}' already registered. Overriding."
            )
        
        # Guardar en registry global ÚNICO
        _connector_registry_map[registered_name] = connector_class
        
        return registered_name
    
    @classmethod  
    def get_connector_class(cls, source_name: str) -> Type[Any]:
        """Corrección 7: Recuperar clase usando solo registry global."""
        
        if not source_name or source_name in (None, "", "unknown"):
            raise ValueError(
                f"source_name cannot be empty or 'unknown'.\nReceived: '{{repr(source_name)}}'."
            )
        
        connector_class = _connector_registry_map.get(source_name)
        
        if connector_class is None:
            registered_names = list(_connector_registry_map.keys())
            raise ValueError(
                f"No registered connector found for source_name: '{{source_name}}'.\n\n"
                f"Registered connectors: {', '.join(sorted(registered_names))}."
            )
        
        if not isinstance(connector_class, type):
            raise RuntimeError(f"Registry entry corrupted: '{{source_name}}'")
        
        return connector_class
    
    @classmethod  
    def list_registered(cls) -> List[str]:
        """Listar conectores registrados desde ÚNICO registry global."""
        return list(sorted(_connector_registry_map.keys()))
    
    @classmethod
    def unregister(cls, source_name: str) -> bool:
        """Eliminar conector del registry global (utilidad)."""
        if source_name in _connector_registry_map:
            del _connector_registry_map[source_name]
            logging.getLogger(__name__).info(f"Unregistered connector: '{{source_name}}'")
            return True
        else:
            logging.getLogger(__name__).warning(f"Non-existent connector: '{{source_name}}'")
            return False


# Decorador compatible con register()
def register_as_connector(name: Optional[str] = None):
    """Decorador que usa registry global."""
    def decorator(cls):
        if name:
            ConnectorRegistry.register(cls, name)
        else:
            connector_name = cls.__name__.lower()
            if "mock" in cls.__name__.lower():
                connector_name = f"{cls.__name__.lower()}_mock"
            ConnectorRegistry.register(cls, connector_name)
        return cls
    
    return decorator


__all__ = ["ConnectorRegistry", "register_as_connector"]
