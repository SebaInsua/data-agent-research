"""Hotmart Mock Connector con catalogo original."""

from app.services.research.product_insight import ProductInsight, DataMode
from typing import Dict, List, Any, Optional
from datetime import datetime


class HotmartMockConnector:
    """Conector Mock para testing con datos sinteticos."""

    def __init__(self, config):
        self.source_name = config.get("source_name", "hotmart_mock")
        
        mode_str = config.get("mode", "mock")
        
        if mode_str.lower() == "live":
            raise NotImplementedError("Live queries to HotMart API not yet implemented.")
        elif mode_str.lower() == "cache":
            raise NotImplementedError("Cache mode requires external implementation. Use MOCK mode only.")
        elif mode_str.lower() == "mock":
            self.mode = DataMode.MOCK
        else:
            raise ValueError(f"Invalid mode")

    async def discover_products(
        self,
        market: str = "ebooks",
        niche: Optional[str] = None,
        queries: Optional[List[str]] = None,
        max_results: int = 10,
    ) -> List[Dict[str, Any]]:
        """Discover products - Solo MOCK mode es funcional."""
        
        if self.mode != DataMode.MOCK:
            raise ValueError(f"discover_products only supported for MOCK mode. Current mode: {self.mode}")
        
        mock_catalog = [
            {"product_id": 1, "product_title": "Cursos de Reposteria Online", "category": "e-learning"},
            {"product_id": 2, "product_title": "Recetarios Digitales para Vender", "category": "ebook"},
            {"product_id": 3, "product_title": "Plantillas de Negocio para Reposteros", "category": "template"},
            {"product_id": 4, "product_title": "Masterclass en Decoracion de Pastel", "category": "video-course"},
            {"product_id": 5, "product_title": "Guia de Emprendimiento en Reposteria Casera", "category": "guide"},
        ]
        
        if queries and len(queries) > 0:
            filtered = [p for p in mock_catalog if any(q in p.get("product_title", "").lower() or q in p.get("category", "").lower() for q in queries)] or []
        else:
            filtered = mock_catalog[:]
        
        if market:
            market_lower = market.lower()
            if market_lower == "all":
                pass
            elif market_lower == "ebooks":
                filtered = [p for p in filtered if p.get("category", "").lower() in ["e-learning", "ebook", "guide"]]
            elif market_lower == "marketplace":
                filtered = [p for p in filtered if p.get("category", "").lower() in ["template", "video-course", "ebook"]]
            else:
                filtered = mock_catalog[:]
        
        if niche and len(niche) > 0:
            niche_filtered = [p for p in filtered if niche.lower() in " ".join(p.get("niche_tags", [])).lower()]
            filtered = niche_filtered
        
        limited = filtered[:max_results]
        
        enriched = []
        
        for product in limited:
            source_metadata = {
                "connector_source": self.source_name,
                "is_synthetic": True,
                "synthetic_data_note": "Mock data for testing purposes only",
                "source_type": "mock",
            }
            
            url = (
                f"https://example.com/hotmart/synthetic/"
                f"{market.lower()}/"
                f"product-{product['product_id']}/"
                f"{self.source_name}"
            )
            
            category_str = product.get("category", "ebook")
            
            insight = ProductInsight(
                source_name=self.source_name,
                product_title=product["product_title"],
                url=url,
                category=category_str,
                niche=niche,
                data_mode=self.mode,
                collected_at=datetime.utcnow(),
                source_metadata=source_metadata,
            )
            
            enriched.append(insight.to_dict())
        
        return enriched


try:
    from app.services.research.connector_registry import ConnectorRegistry
    CONNECTOR = HotmartMockConnector
    name = ConnectorRegistry.register(CONNECTOR, name="hotmart_mock")
    print(f"[HOTMART-MOCK] Conector registrado con nombre: '{name}'", flush=True)
except ImportError:
    print("[HOTMART-MOCK] Registry no disponible", flush=True)
