"""CommercialConnector base - Contrato para conectores."""

from abc import ABC, abstractmethod
from typing import List, Dict, Any, Optional
from dataclasses import dataclass
from enum import Enum

# Importar DataMode de product_insight para uso compartido
from app.services.research.product_insight import DataMode


@dataclass  
class ConnectorConfig:
    """Configuración explícita del conector - sin inferencia automática."""
    
    source_name: str          # Identificador explícito de fuente
    mode: Optional[str] = None  # "mock", "cache" o "live" (futuro)
    api_key: Optional[str] = None
    endpoint_url: Optional[str] = None


class CommercialConnector(ABC):
    """Contrato mínimo para MOCK EXCLUSIVO.
    
    Reglas estrictas:
    - Modos explícitos en config (NO inferir)
    - LIVE sin implementar (solo contrato futuro)
    - CACHE sin implementar (solo contrato futuro)
    - Solo lógica MOCK implementada actualmente
    - NO parámetro mode en discover_products (seguridad)
    
    Reglas:
    1. Modo explícito en config
    2. Si mode="live" o mode="cache": lanzar NotImplementedError
    3. Nunca ejecutar MOCK como fallback de LIVE o CACHE
    """
    
    def __init__(self, config: Dict[str, Any]):
        self.config = config
        
        valid_modes = {"mock", "cache", "live"}
        explicit_mode = config.get("mode")
        
        if explicit_mode is not None:
            if explicit_mode not in valid_modes:
                raise ValueError(
                    f"Invalid mode '{explicit_mode}'. Allowed values: {sorted(valid_modes)}.")
            self.mode = explicit_mode
        
        else:  # Default a MOCK para esta implementación
            self.mode = DataMode.MOCK.value
    
    @property  
    def source_name(self) -> str:
        """Nombre único identificativo de la fuente."""
        return self.config.get("source_name", self.__class__.__name__.lower().replace("connector", ""))
    
    async def discover_products(
        self,
        market: str,
        niche: Optional[str] = None,
        queries: Optional[List[str]] = None,
        max_results: int = 10,
    ) -> List[Dict[str, Any]]:
        """Implementación solo MOCK.
        
        Reglas:
        - NO parámetro mode (seguridad)
        - Usar self.mode (configurado en __init__)
        - LIVE/CACHE sin implementar - lanzar NotImplementedError
        """
        
        if self.mode not in {DataMode.MOCK.value}:
            raise NotImplementedError(
                f"Mode '{self.mode}' is not yet implemented.\n"
                f"Currently only 'mock' mode (DataMode.MOCK) is supported."
            )
        
        return await self._call_mock(market, niche, queries, max_results)
    
    def _call_mock(
        self,
        market: str,
        niche: Optional[str],
        queries: Optional[List[str]],
        max_results: int
    ) -> List[Dict[str, Any]]:
        """Implementación abstracta de MOCK."""
        return self._generate_mock_data(market, niche)


# Subclase para conectores MOCK específicos con método abstracto
class MockProductSource(CommercialConnector):
    """Subclase para conectores MOCK específicos.
    
    Cada subclase debe implementar:
    - _get_catalog(self) -> List[Dict[str, Any]]
    """
    
    @abstractmethod
    def _get_catalog(self) -> List[Dict[str, Any]]:
        """Método abstracto para obtener catálogo sintético."""
        pass


__all__ = ["CommercialConnector", "MockProductSource", "ConnectorConfig"]
