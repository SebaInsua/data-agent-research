"""Product Insight - fuente de información sobre productos."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional
import uuid
from enum import Enum


class DataMode(Enum):
    """Modos de origen de datos."""
    MOCK = "mock"
    CACHE = "cache" 
    LIVE = "live"


@dataclass
class ProductInsight:
    """Evidencia sobre productos obtenida de conectores comerciales."""
    
    product_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    product_title: str = ""
    category: str = ""
    niche: Optional[str] = None
    source_name: str = "unknown"
    url: str = ""
    collected_at: datetime = field(default_factory=datetime.now)
    data_mode: DataMode = DataMode.MOCK
    confidence: str = "low"
    score: float = 0.0
    source_metadata: Optional[Dict[str, Any]] = field(default_factory=dict)
    
    def __post_init__(self):
        """Validación post-inicialización."""
        if not self.product_title:
            raise ValueError("product_title es obligatorio")
        if not self.source_name or self.source_name == "unknown":
            raise ValueError("source_name debe especificarse explícitamente")
    
    def to_dict(self) -> Dict[str, Any]:
        """Mapeo a diccionario para serialización JSON."""
        
        # Validar data_mode explícitamente antes de usar
        if self.data_mode not in {DataMode.MOCK, DataMode.CACHE, DataMode.LIVE}:
            raise ValueError(f"Invalid data_mode. Allowed values: {[e.value for e in DataMode]}")
        
        # Mapeo exhaustivo de area con comportamiento explícito
        area_mapping = {
            "ebooks": "demand", "ebook": "demand",
            "curso": "demand", "cursos": "demand", 
            "libro": "demand",
            "app": "competitors", "apps": "competitors", 
            "software": "competitors", "saaas": "competitors",
            "herramienta": "competitors", "tool": "competitors",
            "plantilla": "demand", "template": "demand",
            "servicio": "problems", "servicios": "problems",
            "consultoria": "problems", "solución": "problems",
            "fitness": "demand", "marketing": "demand", 
            "business": "demand",
        }
        
        category_lower = self.category.lower()
        
        if category_lower in area_mapping:
            area = area_mapping[category_lower]
        elif category_lower and len(category_lower) > 0:
            if " " in category_lower or any(keyword in category_lower for keyword in ["online", "virtual"]):
                area = "demand"
            else:
                area = "demand"
        else:
            area = "problems"
        
        # NO inferir confianza de data_mode - siempre explícito o default low
        confidence = "low" if self.data_mode == DataMode.MOCK else "medium"
        
        return {
            "area": area,
            "source": self.source_name,
            "url": self.url,
            "product_title": self.product_title,
            "category": self.category,
            "title": self.product_title,
            "observation": self._get_observation_text(),
            "collected_at": self.collected_at.isoformat(),
            "confidence": confidence,
            "source_type": self.source_name,
            "evidence_type": "product_insight",
            "data_mode": self.data_mode.value if isinstance(self.data_mode, DataMode) else self.data_mode,
            "source_metadata": self.source_metadata,
        }
    
    def _get_observation_text(self) -> str:
        """Generar observation desde campos disponibles (no inventado)."""
        parts = [self.product_title]
        if self.niche:
            parts.append(f"niche: {self.niche}")
        return " | ".join(parts) if parts else self.product_title


__all__ = ["ProductInsight", "DataMode"]