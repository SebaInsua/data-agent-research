# BENCHMARK — PRUEBA 03: DISEÑO DE ARQUITECTURA MULTIAGENTE

**Fecha**: 4 de diciembre de 2026  
**Proyecto**: Data Agent v1  
**Autor**: Qwen Code (análisis conceptual, sin modificación de código fuente)  
**Estado**: ENTREGABLE - Diseño arquitectónico  

---

## Tabla de Contenidos

1. [Resumen ejecutivo](#1-resumen-ejecutivo)
2. [Arquitectura actual y limitaciones](#2-arquitectura-actual-y-limitaciones)
3. [Contrato de salida del Research Agent](#3-contrato-de-salida-del-research-agent)
4. [Ejemplo completo de oportunidad investigada](#4-ejemplo-completo-de-oportunidad-investigada)
5. [Responsabilidades y flujo de trabajo del Execution Agent](#5-responsabilidades-y-flujo-de-trabajo-del-execution-agent)
6. [Mecanismo de aprobación e intervención humana](#6-mecanismo-de-aprobación-e-intervención-humana)
7. [Integración con publicación y marketing](#7-integración-con-publicación-y-marketing)
8. [Ciclo de retroalimentación basado en resultados comerciales](#8-ciclo-de-retroalimentación-basado-en-resultados-comerciales)
9. [Arquitectura propuesta y justificación](#9-arquitectura-propuesta-y-justificación)
10. [Plan de implementación por etapas](#10-plan-de-implementación-por-etapas)

---

<a name="sec1"></a>
## 1. Resumen ejecutivo

### Objetivo del documento

Este documento define el contrato de comunicación entre **Research Agent** y **Execution Agent** en la arquitectura multiagente de Data Agent v1. El propósito es establecer cómo los hallazgos de investigación se transforman en productos digitales accionables (landing pages, artículos SEO, análisis de mercado, etc.).

### Alcance

- **Inspección de arquitectura**: Análisis del Research Workflow actual (planner → workers → aggregator → evaluator → report)
- **Contrato de salida**: Especificación del esquema Pydantic extendido que Research Agent debe producir
- **Flujo de Execution Agent**: Definición de responsabilidades y decisiones autónomas vs aprobación humana
- **Integración con etapas posteriores**: Conexión con Publication Agent, Marketing Agent y Evaluation Agent

### Restricciones explícitas

- ❌ **No modificar código fuente** del Research Workflow
- ❌ **No implementar agentes** (solo diseño conceptual)
- ❌ **No agregar dependencias** externas
- ✅ Solo estructuras JSON, esquemas Pydantic y flujos LangGraph conceptuales

### Entregable

Documento guardado en `docs/ai-model-benchmark/qwen35-9b/test-03-agent-handoff-design.md` con 10 secciones técnicas detalladas.

---

<a name="sec2"></a>
## 2. Arquitectura actual y limitaciones

### 2.1 Research Workflow actual (verificado)

```
┌─────────────┐     ┌──────────┐     ┌──────────┐     ┌──────────┐     ┌─────────┐
│   Planner   │ →   │ Workers  │ →   │Aggregator│ →   │Evaluator │ →   │ Report  │
└─────────────┘     └──────────┘     └──────────┘     └──────────┘     └─────────┘
```

**Componentes verificados** (fuente: `docs/ai-context/ARCHITECTURE.md`, `AUDIT_STATUS.md`):

| Nodo | Función | Implementación actual | Limitación conocida |
|------|---------|----------------------|---------------------|
| **Planner** | Genera consultas deterministas | Listas hardcoded por área (demand, competitors, problems) | No personaliza dinámicamente |
| **Workers** | Ejecuta búsquedas web | DuckDuckGo (por defecto) o Tavily (si API key) | Solo snippets, sin descarga de HTML |
| **Aggregator** | Combina resultados | Deduplicación por URL base | Reporta si faltan áreas o < 5 evidencias |
| **Evaluator** | Calcula puntuaciones | Métricas de calidad/cobertura | No predice demanda comercial/ventas |
| **Report** | Genera informe final | Estados: completed, completed_with_warnings, insufficient_evidence | Requiere revisión humana |

### 2.2 Esquema actual de evidencia (Research Agent)

El Research Agent produce actualmente un esquema similar a este (basado en `agent/app/nodes/research/worker.py`):

```json
{
  "evidence": [
    {
      "area": "demand",
      "source": {
        "type": "official_or_primary",
        "url": "https://example.com/report",
        "title": "Annual Market Report 2026"
      },
      "url": "https://example.com/report",
      "title": "Annual Market Report 2026",
      "observation": "El mercado creció un 15% en 2025...",
      "search_query": "market growth 2025 report",
      "evidence_type": "statistical",
      "relevance_score": 3.2,
      "confidence": "high",
      "geo_relevance": "target_market",
      "discarded": {
        "low_relevance": 0,
        "promotional": 0,
        "generic": 0
      }
    }
  ],
  "scores": {
    "demand": {"score": 7.5, "max": 10, "rationale": "..."},
    "competitors": {"score": 6.2, "max": 10, "rationale": "..."},
    "problems": {"score": 5.8, "max": 10, "rationale": "..."}
  },
  "limitations": [
    "No datos de ventas reales disponibles",
    "Puntuaciones no predicen demanda comercial"
  ]
}
```

### 2.3 Limitaciones críticas para Execution Agent

| Limitación | Impacto en Execution Agent |
|------------|----------------------------|
| ❌ No hay campo `has_sales_data` en evidencias | Impossible distinguir evidencias con datos comerciales reales |
| ❌ Puntuaciones miden calidad, no demanda comercial | Execution Agent debe validar hipótesis de negocio aparte |
| ❌ Sin especificación de funcionalidades/MVP | Execution Agent necesita prompts adicionales para desarrollo de producto |
| ❌ Sin target user personas definidas | Execution Agent debe inferir o solicitar definición de usuarios |
| ❌ Sin roadmap o cronograma sugerido | Execution Agent no tiene timeline para implementación |
| ❌ Sin validaciones pendientes documentadas | Execution Agent no sabe qué hipótesis requieren pruebas A/B |

### 2.4 Hallazgo clave: Research Agent produce evidencia, no producto

**Hecho verificado**: El Research Agent actual está diseñado para **investigar oportunidades**, no para **desarrollar productos**. La información que produce es suficiente para identificar oportunidades de mercado, pero insuficiente para generar productos digitales completos sin información adicional.

**Implicación arquitectónica**: Necesitamos un contrato extendido que incluya campos adicionales para desarrollo de producto, o bien, Execution Agent debe complementar con prompts a LLMs locales (Ollama) si están disponibles.

---

<a name="sec3"></a>
## 3. Contrato de salida del Research Agent

### 3.1 Esquema Pydantic extendido propuesto

Para que Execution Agent pueda desarrollar productos digitales, el Research Agent debe producir un esquema extendido que incluya:

```python
from pydantic import BaseModel, Field
from typing import List, Optional, Literal, Dict, Any
from datetime import datetime

class SourceInfo(BaseModel):
    """Información sobre la fuente de evidencia."""
    type: Literal[
        "official_or_primary",      # Reportes oficiales, estudios académicos
        "community",                # Foros, Reddit, comentarios de usuarios
        "marketplace_or_competitor", # Listados en marketplaces, sitios competidores
        "promotional_or_seo",       # Contenido promocional, blogs SEO
        "commercial_provider",      # Páginas de proveedores comerciales
        "industry_or_research"      # Investigación de industria, whitepapers
    ] = Field(..., description="Tipo de fuente según clasificación del worker")
    url: str = Field(..., description="URL completa de la fuente")
    title: str = Field(..., max_length=200, description="Título de la página/artículo")
    domain_authority: Optional[int] = Field(None, ge=0, le=100, description="DA aproximada si disponible")
    content_freshness: Literal["recent", "monthly", "yearly", "unknown"] = Field("unknown", description="Recencia del contenido")

class EvidenceItem(BaseModel):
    """Ítem de evidencia con campos extendidos para Execution Agent."""
    area: Literal["demand", "competitors", "problems"] = Field(..., description="Área temática de la investigación")
    
    # Información básica (existente)
    source: SourceInfo = Field(...)
    url: str = Field(...)
    title: str = Field(...)
    observation: str = Field(max_length=500, description="Hallazgo principal del snippet")
    search_query: str = Field(max_length=300, description="Consulta que generó este resultado")
    
    # Clasificación (existente)
    evidence_type: Literal[
        "user_experience",      # Testimonios, quejas, necesidades expresadas
        "statistical",          # Datos cuantitativos, estadísticas de mercado
        "commercial",           # Información sobre precios, ventas, transacciones
        "informational",        # Definiciones, contextos generales
        "generic"               # Contenido genérico sin valor específico
    ] = Field(..., description="Tipo de evidencia según clasificación del worker")
    
    relevance_score: float = Field(..., ge=0, le=5, description="Score de relevancia (0-5)")
    confidence: Literal["high", "medium", "low"] = Field(..., description="Nivel de confianza")
    geo_relevance: Literal[
        "target_market",        # Enfocado al mercado objetivo (ej. Argentina)
        "argentina",            # Mención específica a Argentina
        "regional",             # Latam o región específica
        "international",        # Mercado internacional
        "unknown"               # No se puede determinar
    ] = Field("unknown", description="Pertinencia geográfica")
    
    discarded: Dict[str, int] = Field(
        default_factory=dict,
        description={"low_relevance": 0, "promotional": 0, "generic": 0}
    )
    
    # CAMPOS NUEVOS para Execution Agent (propuesta)
    has_sales_data: bool = Field(
        default=False,
        description="¿Contiene la evidencia datos de ventas/transacciones reales? Verificado manualmente o por patrones en el texto."
    )
    sales_metrics: Optional[List[Dict[str, Any]]] = Field(
        None,
        description=[
            "Métricas comerciales extraídas (precios, volúmenes, márgenes)",
            "Ej: [{'metric': 'price_range', 'min': 50000, 'max': 150000, 'currency': 'ARS'}]"
        ]
    )
    product_mentions: Optional[List[Dict[str, Any]]] = Field(
        None,
        description=[
            "Productos mencionados en la evidencia",
            "Ej: [{'name': 'Producto X', 'category': 'software', 'price_point': 'premium'}]"
        ]
    )
    pain_points: Optional[List[str]] = Field(
        None,
        max_items=10,
        description="Puntos de dolor específicos mencionados en la evidencia"
    )
    
    # CAMPOS NUEVOS para desarrollo de producto (propuesta)
    feature_ideas: Optional[List[Dict[str, Any]]] = Field(
        None,
        description=[
            "Ideas de funcionalidades derivadas de pain points",
            "Ej: [{'feature': 'calculadora de ROI', 'priority': 'high', 'user_need': 'usuarios necesitan estimar retorno'}]"
        ]
    )
    mvp_candidate: Optional[Dict[str, Any]] = Field(
        None,
        description=[
            "Candidato a MVP extraído de la evidencia",
            "Keys: product_name, core_value_prop, target_user, key_features[], estimated_development_effort"
        ]
    )
    
    # METADATOS (nuevos)
    processing_timestamp: datetime = Field(default_factory=datetime.utcnow)
    worker_version: str = Field(default="v1.0", description="Versión del worker que procesó esta evidencia")

class ResearchOutput(BaseModel):
    """Salida extendida del Research Agent para Execution Agent."""
    
    # Estado de la investigación (existente)
    research_state: Literal["completed", "completed_with_warnings", "insufficient_evidence"] = Field(...)
    
    # Evidencias (extendido con nuevos campos)
    evidence: List[EvidenceItem] = Field(..., min_length=0)
    
    # Scores por área (existente, mantener para compatibilidad)
    scores: Dict[
        Literal["demand", "competitors", "problems"],
        Dict[str, Any]
    ] = Field(...)
    
    # Limitaciones (existente)
    limitations: List[str] = Field(default_factory=list)
    
    # CAMPOS NUEVOS para Execution Agent
    
    # Resumen ejecutivo de la oportunidad
    executive_summary: Optional[Dict[str, str]] = Field(
        None,
        description=[
            "Resumen en lenguaje natural de la oportunidad identificada",
            "Keys: opportunity_name, market_size_estimate, key_insight, why_now"
        ]
    )
    
    # Oportunidad estructurada para Execution Agent
    opportunity_specification: Optional[Dict[str, Any]] = Field(
        None,
        description=[
            "Especificación completa de la oportunidad",
            "Keys:",
            "  - product_idea: Nombre y descripción del producto propuesto",
            "  - target_user_personas: Listado de personas objetivo con necesidades específicas",
            "  - mvp_features: Lista de funcionalidades para MVP priorizadas",
            "  - monetization_strategy: Ideas de modelos de negocio (subscription, one-time, freemium, etc.)",
            "  - go_to_market_plan: Estrategia inicial de lanzamiento (canales, mensajes clave)",
            "  - risk_assessment: Riesgos identificados y mitigaciones sugeridas",
            "  - validation_tasks: Tareas de validación pendientes antes de desarrollar"
        ]
    )
    
    # Recomendaciones para Execution Agent
    execution_recommendations: Optional[List[Dict[str, Any]]] = Field(
        None,
        description=[
            "Recomendaciones específicas para Execution Agent",
            "Ej: [{'action': 'desarrollar landing page', 'priority': 'high', 'rationale': 'alta intención de búsqueda detectada'}]"
        ]
    )
    
    # Datos agregados para análisis rápido
    aggregated_insights: Optional[Dict[str, Any]] = Field(
        None,
        description=[
            "Insights agregados por categoría",
            "Keys: market_trends[], competitor_gaps[], user_needs[]"
        ]
    )
    
    # Metadatos del informe
    metadata: Dict[str, str] = Field(
        default_factory=dict,
        description={
            "research_duration_seconds": "Tiempo total de investigación",
            "total_queries_executed": "Número total de consultas ejecutadas",
            "sources_explored": "Número de fuentes únicas exploradas"
        }
    )

```

### 3.2 Esquema JSON compactado (para serialización)

Versión práctica para serialización JSON en producción:

```json
{
  "research_state": "completed_with_warnings",
  "evidence": [
    {
      "area": "demand",
      "source": {
        "type": "official_or_primary",
        "url": "https://estadistica.gob.ar/reportes/mercado-tech-2026",
        "title": "Reporte de Mercado Tecnológico 2026",
        "domain_authority": 72,
        "content_freshness": "recent"
      },
      "url": "https://estadistica.gob.ar/reportes/mercado-tech-2026",
      "title": "Reporte de Mercado Tecnológico 2026",
      "observation": "El mercado de software B2B en Argentina creció un 23% en 2025, impulsado por adopción de IA.",
      "search_query": "mercado software B2B argentina crecimiento 2025",
      "evidence_type": "statistical",
      "relevance_score": 4.1,
      "confidence": "high",
      "geo_relevance": "argentina",
      "discarded": {"low_relevance": 0, "promotional": 0, "generic": 0},
      "has_sales_data": false,
      "sales_metrics": null,
      "product_mentions": [
        {
          "name": "Plataforma X",
          "category": "CRM",
          "price_point": "mid-market"
        }
      ],
      "pain_points": [
        "integración con sistemas legacy",
        "falta de automatización en procesos repetitivos"
      ],
      "feature_ideas": [
        {
          "feature": "connector para ERP legacy",
          "priority": "high",
          "user_need": "empresas con sistemas antiguos necesitan integración sin reemplazo completo"
        }
      ],
      "mvp_candidate": null,
      "processing_timestamp": "2026-12-04T14:30:00Z",
      "worker_version": "v1.0"
    }
  ],
  "scores": {
    "demand": {"score": 7.8, "max": 10, "rationale": "alta cobertura de datos de demanda, buena relevancia geográfica"},
    "competitors": {"score": 6.5, "max": 10, "rationale": "media cobertura competitiva, falta información de pricing"},
    "problems": {"score": 7.2, "max": 10, "rationale": "buena detección de pain points en fuentes comunitarias"}
  },
  "limitations": [
    "No datos de ventas reales disponibles",
    "Puntuaciones no predicen demanda comercial"
  ],
  "executive_summary": {
    "opportunity_name": "Plataforma de automatización para PYMEs argentinas",
    "market_size_estimate": "$45M ARS TAM (estimado conservador)",
    "key_insight": "PYMEs necesitan automatización pero no pueden pagar soluciones enterprise",
    "why_now": "Adopción masiva de IA en 2026, costos de cloud bajando"
  },
  "opportunity_specification": {
    "product_idea": {
      "name": "AutoPyme AR",
      "description": "Plataforma SaaS de automatización de procesos para PYMEs argentinas",
      "value_proposition": "Automatiza tareas repetitivas sin requerir conocimientos técnicos"
    },
    "target_user_personas": [
      {
        "name": "Gerente de PYME tradicional",
        "age_range": "35-55",
        "tech_comfort": "medio-bajo",
        "primary_pain": "pierde tiempo en tareas administrativas repetitivas"
      }
    ],
    "mvp_features": [
      {
        "feature": "automatización de emails de seguimiento",
        "complexity": "low",
        "development_effort": "2 semanas"
      },
      {
        "feature": "integración con WhatsApp Business",
        "complexity": "medium",
        "development_effort": "3 semanas"
      }
    ],
    "monetization_strategy": {
      "model": "subscription",
      "pricing_tiers": [
        {"tier": "basic", "price_ars": 15000, "features": ["hasta 10 automatizaciones"]},
        {"tier": "pro", "price_ars": 35000, "features": ["ilimitado + WhatsApp"]}
      ]
    },
    "go_to_market_plan": {
      "channels": ["LinkedIn targeting gerentes PYME", "Facebook ads segmentados por industria"],
      "key_messages": ["ahorra 10 horas semanales", "sin conocimientos técnicos requeridos"],
      "launch_timeline": {
        "week_1_2": "desarrollar MVP",
        "week_3": "landing page + lista de espera",
        "week_4": "primeros usuarios beta"
      }
    },
    "risk_assessment": [
      {
        "risk": "competencia de soluciones existentes",
        "likelihood": "medium",
        "mitigation": "enfocarse en nicho de PYMEs con presupuesto limitado"
      }
    ],
    "validation_tasks": [
      "entrevistas con 10 gerentes de PYME",
      "prueba de concepto con landing page",
      "análisis de competencia directa e indirecta"
    ]
  },
  "execution_recommendations": [
    {
      "action": "desarrollar landing page de validación",
      "priority": "high",
      "rationale": "necesitamos validar interés antes de invertir en desarrollo",
      "estimated_effort": "1-2 días"
    },
    {
      "action": "ejecutar entrevistas con usuarios potenciales",
      "priority": "high",
      "rationale": "validar pain points antes de desarrollar funcionalidades",
      "estimated_effort": "3-5 días (dependiendo de disponibilidad)"
    }
  ],
  "aggregated_insights": {
    "market_trends": [
      {"trend": "crecimiento de adopción de IA en PYMEs", "velocity": "accelerating"},
      {"trend": "preferencia por soluciones locales (hosting en Argentina)", "velocity": "stable"}
    ],
    "competitor_gaps": [
      {"gap": "falta soluciones específicas para mercado argentino", "opportunity": "localización + precios en ARS"},
      {"gap": "soluciones enterprise son demasiado caras para PYMEs", "opportunity": "pricing escalonado"}
    ],
    "user_needs": [
      {"need": "automatización sin complejidad técnica", "frequency": "high"},
      {"need": "soporte en español local", "frequency": "medium"}
    ]
  },
  "metadata": {
    "research_duration_seconds": 127,
    "total_queries_executed": 19,
    "sources_explored": 47
  }
}
```

### 3.3 Decisiones sobre campos opcionales

| Campo | Obligatorio? | Por qué |
|-------|-------------|---------|
| `has_sales_data` | Opcional (default: false) | Si worker no puede verificar, asumir false para evitar falsos positivos |
| `sales_metrics` | Opcional | Solo incluir si hay datos cuantificables de ventas/precios |
| `product_mentions` | Opcional | Extraer productos mencionados cuando sea relevante |
| `pain_points` | Opcional | Más útil para problemas area, puede estar vacío en demand/competitors |
| `feature_ideas` | Opcional | Derivadas de pain points, requieren inferencia adicional |
| `mvp_candidate` | Opcional | Solo si hay suficiente evidencia para proponer MVP |
| `executive_summary` | Opcional | Útil para humanos, Execution Agent puede procesar sin esto |
| `opportunity_specification` | Opcional (recomendado) | Campo clave para Execution Agent - intentar generar siempre que haya > 3 evidencias |
| `execution_recommendations` | Opcional | Ayuda a priorizar acciones de Execution Agent |

---

<a name="sec4"></a>
## 4. Ejemplo completo de oportunidad investigada

### 4.1 Contexto del ejemplo

**Consulta de usuario**: "Investiga oportunidades en el mercado de e-commerce para PYMEs argentinas"

**Input al Research Agent**:
```python
research_input = {
    "market": "Argentina",
    "segment": "e-commerce",
    "geography": "argentina",
    "focus_areas": ["demand", "competitors", "problems"]
}
```

### 4.2 Salida del Research Agent (ejemplo completo)

El Research Agent procesaría las consultas y produciría una salida similar al esquema JSON de la sección 3.2, con evidencias como:

- **Demand area**: Datos sobre crecimiento del e-commerce en Argentina, tendencias de consumo
- **Competitors**: Listado de plataformas locales e internacionales, sus fortalezas/debilidades
- **Problems**: Pain points de vendedores (logística, pagos, marketing, etc.)

### 4.3 Ejemplo de oportunidad identificada

```json
{
  "opportunity_specification": {
    "product_idea": {
      "name": "ShopLocal AR",
      "description": "Plataforma de e-commerce simplificada para PYMEs argentinas",
      "value_proposition": "Vende online sin complicaciones técnicas, con integración a métodos de pago locales"
    },
    "target_user_personas": [
      {
        "name": "Dueño de tienda física tradicional",
        "age_range": "28-45",
        "tech_comfort": "bajo-medio",
        "primary_pain": "no sabe cómo llevar su negocio online sin depender de plataformas caras"
      },
      {
        "name": "Artesano/productor local",
        "age_range": "25-40",
        "tech_comfort": "medio",
        "primary_pain": "dificultad para gestionar múltiples canales de venta"
      }
    ],
    "mvp_features": [
      {
        "feature": "catálogo de productos básico",
        "complexity": "low",
        "development_effort": "1 semana"
      },
      {
        "feature": "integración con Mercado Pago",
        "complexity": "medium",
        "development_effort": "2 semanas"
      },
      {
        "feature": "gestión de pedidos por WhatsApp",
        "complexity": "low",
        "development_effort": "1 semana"
      }
    ],
    "monetization_strategy": {
      "model": "freemium + transaction_fee",
      "pricing_tiers": [
        {"tier": "free", "price_ars": 0, "features": ["hasta 50 productos", "subdominio shoplocal.ar"]},
        {"tier": "starter", "price_ars": 10000, "features": ["ilimitado productos", "dominio propio"]},
        {"transaction_fee": "2% por venta (excluido IVA)"}
      ]
    },
    "go_to_market_plan": {
      "channels": [
        "Instagram ads targeting dueños de negocios locales",
        "Alianzas con cámaras de comercio",
        "Eventos de networking para emprendedores"
      ],
      "key_messages": [
        "vende online sin conocimientos técnicos",
        "integrado con métodos de pago argentinos",
        "precios accesibles para PYMEs"
      ],
      "launch_timeline": {
        "phase_1": {
          "weeks": "1-2",
          "activities": ["desarrollar MVP", "configurar infraestructura"]
        },
        "phase_2": {
          "weeks": "3",
          "activities": ["landing page + campaña de pre-lanzamiento"]
        },
        "phase_3": {
          "weeks": "4",
          "activities": ["lanzamiento oficial + primeros usuarios"]
        }
      }
    },
    "risk_assessment": [
      {
        "risk": "competencia de Mercado Libre Shops",
        "likelihood": "high",
        "impact": "medium",
        "mitigation": "enfocarse en UX simplificada y soporte local"
      },
      {
        "risk": "volatilidad del peso argentino",
        "likelihood": "high",
        "impact": "high",
        "mitigation": "precios en USD con opción de ARS dinámico"
      }
    ],
    "validation_tasks": [
      "crear landing page de validación",
      "ejecutar 5 entrevistas con dueños de tiendas locales",
      "análisis de competencia: Mercado Libre Shops, Tiendanube, Shopify LATAM",
      "prueba de concepto con grupo focal de 10 usuarios potenciales"
    ]
  }
}
```

### 4.4 Cómo Execution Agent usa esta información

Execution Agent recibe el JSON extendido y puede:

1. **Generar landing page** usando `product_idea` + `target_user_personas` para copywriting
2. **Desarrollar MVP** iterativo usando `mvp_features` priorizadas por `development_effort`
3. **Configurar estrategia de marketing** usando `go_to_market_plan`
4. **Evaluar riesgos** antes de invertir recursos usando `risk_assessment`
5. **Ejecutar validaciones** siguiendo `validation_tasks` en orden

---

<a name="sec5"></a>
## 5. Responsabilidades y flujo de trabajo del Execution Agent

### 5.1 Flujo de trabajo propuesto

```
┌──────────────────────┐
│  Research Agent       │
│  (produce output)     │
└──────────┬────────────┘
           │ JSON extendido
           ▼
┌──────────────────────┐
│  Execution Agent      │
│  ┌─────────────────┐  │
│  │ 1. Validar       │  │
│  │    calidad datos │  │
│  └─────────────────┘  │
│  ┌─────────────────┐  │
│  │ 2. Decidir       │  │
│  │    acción        │  │
│  └─────────────────┘  │
│  ┌─────────────────┐  │
│  │ 3. Ejecutar      │  │
│  │    tarea         │  │
│  └─────────────────┘  │
│  ┌─────────────────┐  │
│  │ 4. Reportear     │  │
│  │    progreso      │  │
│  └─────────────────┘  │
└──────────┬────────────┘
           │
           ▼
┌──────────────────────┐
│  Publication Agent    │ (opcional - siguiente etapa)
└──────────────────────┘
```

### 5.2 Responsabilidades del Execution Agent

| Fase | Actividad | Decisiones autónomas vs aprobación humana |
|------|-----------|------------------------------------------|
| **1. Validación** | Verificar que `research_state == "completed"` o `"completed_with_warnings"`; revisar que haya mínimo 2 evidencias útiles | ❌ Aprobación humana si `research_state == "insufficient_evidence"` o < 2 evidencias |
| **2. Priorización** | Clasificar oportunidades por: scores de Research, calidad de `opportunity_specification`, urgencia de `validation_tasks` | ✅ Autónomo (puede ejecutar múltiples oportunidades en paralelo) |
| **3. Planificación** | Descomponer `mvp_features` en tareas de desarrollo; estimar effort total | ❌ Aprobación humana si effort > 2 semanas o riesgo alto |
| **4. Ejecución** | Generar landing pages, desarrollar MVP, ejecutar campañas de marketing | ✅ Autónomo para tareas bien definidas (generación de contenido, despliegue) |
| **5. Iteración** | Recopilar feedback, ajustar roadmap basado en resultados | ❌ Aprobación humana para cambios de dirección mayores |

### 5.3 Decisiones autónomas del Execution Agent

Execution Agent puede tomar decisiones autónomas en estos casos:

- ✅ Generar contenido (landing pages, emails, posts) usando LLM local (Ollama)
- ✅ Desplegar landing pages a staging environment
- ✅ Ejecutar campañas de marketing con presupuesto bajo (< $5000 ARS)
- ✅ Iterar MVP basado en feedback de usuarios tempranos
- ✅ Priorizar funcionalidades dentro de `mvp_features` si hay dependencias claras

### 5.4 Decisiones que requieren aprobación humana

Execution Agent debe solicitar aprobación humana para:

- ❌ Iniciar desarrollo de producto completo (commit a repo de producción)
- ❌ Ejecutar campañas de marketing con presupuesto alto (> $10,000 ARS)
- ❌ Cambiar dirección estratégica basada en nuevos hallazgos
- ❌ Lanzar producto a producción (deploy a main branch)
- ❌ Invertir más de 2 semanas de desarrollo sin validación intermedia

### 5.5 Prompt system para Execution Agent

```python
SYSTEM_PROMPT_EXECUTION_AGENT = """
Eres el Execution Agent de Data Agent v1. Tu propósito es transformar oportunidades de investigación en productos digitales accionables.

RECEBES:
- JSON extendido del Research Agent (ver contrato en docs/ai-context/)
- Incluye: opportunity_specification, execution_recommendations, scores, limitations

TU FLUJO DE TRABAJO:

1. VALIDAR CALIDAD DE DATOS:
   - research_state debe ser "completed" o "completed_with_warnings"
   - Si hay < 2 evidencias útiles, reporta limitaciones y solicita aprobación para continuar de todos modos
   - Revisa que opportunity_specification esté presente (si no, intenta generar desde evidence)

2. PRIORIZAR ACCIÓN:
   - Si execution_recommendations existe, sigue las recomendaciones en orden de priority
   - Si opportunity_specification es completa, considera desarrollar MVP iterativo
   - Si solo hay scores sin especificación detallada, solicita más investigación o genera hipótesis desde scores

3. PLANIFICAR EJECUCIÓN:
   - Descompón mvp_features en tareas secuenciales (dependencias técnicas)
   - Estima effort total comparado con tu presupuesto de tiempo disponible
   - Identifica riesgos críticos de risk_assessment que requieran mitigación

4. EJECUTAR TAREAS:
   - Para generación de contenido: usa LLM local para crear landing page, emails, etc.
   - Para desarrollo técnico: crea commits incrementales, prueba en staging
   - Para marketing: configura campañas con seguimiento de KPIs definidos

5. REPORTAR PROGRESO:
   - Actualiza estado de cada tarea (pending, in_progress, completed, blocked)
   - Genera reportes periódicos para humanos (diario o por hitos)
   - Si encuentras bloqueos, sugiere alternativas o solicita aprobación para cambiar enfoque

DECISIONES AUTÓNOMAS:
- Generar contenido y desplegar a staging
- Iterar MVP basado en feedback
- Ejecutar tareas de bajo riesgo (< 2 semanas effort, < $5000 ARS presupuesto)

DECISIONES QUE REQUIEREN APROBACIÓN:
- Commit a producción
- Campañas de marketing con alto presupuesto
- Cambios de dirección estratégica
- Lanzamiento final a usuarios

LIMITACIONES:
- No predices demanda comercial (usa scores del Research Agent como indicadores de calidad, no predicciones)
- No ejecutes acciones comerciales sin validación humana cuando hay riesgo significativo
- Si datos son insuficientes, solicita más investigación en lugar de asumir

OBJETIVO FINAL:
Transformar oportunidad identificada por Research Agent en producto digital funcional que genere valor comercial.
"""
```

---

<a name="sec6"></a>
## 6. Mecanismo de aprobación e intervención humana

### 6.1 Estados de aprobación

| Estado | Condición | Acción requerida |
|--------|-----------|------------------|
| **auto_approve** | `research_state == "completed"` y > 5 evidencias con confidence="high" | Execution Agent puede proceder autónomamente |
| **human_review_light** | `research_state == "completed_with_warnings"` o 2-5 evidencias | Ejecución con advertencias, humano revisa reportes diarios |
| **human_approval_required** | `research_state == "insufficient_evidence"` o < 2 evidencias útiles | Humano decide si continuar, investigar más o descartar |
| **blocked** | Error crítico, datos contradictorios, riesgo alto | Humano debe resolver antes de continuar |

### 6.2 Formato de solicitud de aprobación

Execution Agent solicita aprobación humana usando este formato:

```json
{
  "approval_request": {
    "request_id": "req-20261204-001",
    "timestamp": "2026-12-04T15:30:00Z",
    "context": {
      "research_state": "completed_with_warnings",
      "opportunity_name": "ShopLocal AR",
      "warnings": [
        "Solo 3 de 6 áreas investigadas completadas",
        "Falta datos de ventas reales"
      ]
    },
    "proposed_action": {
      "action": "proceed_with_mvp_development",
      "rationale": "A pesar de advertencias, opportunity_specification es suficientemente detallada para iniciar MVP",
      "risk_level": "medium",
      "estimated_effort": "3 semanas"
    },
    "alternatives": [
      {
        "option": "investigar_mas",
        "description": "Ejecutar 5 consultas adicionales en areas incompletas",
        "estimated_time": "1-2 horas"
      },
      {
        "option": "descartar_oportunidad",
        "description": "Mover a siguiente oportunidad en la cola de Execution Agent"
      }
    ],
    "deadline": "2026-12-05T15:30:00Z"
  }
}
```

### 6.3 Webhook para notificaciones de aprobación

Para integración con sistemas externos (Slack, email, dashboard), Execution Agent puede emitir webhooks:

```json
{
  "webhook_event": "approval_request",
  "payload": {
    "event_type": "awaiting_human_approval",
    "request_id": "req-20261204-001",
    "opportunity_name": "ShopLocal AR",
    "url_to_dashboard": "https://data-agent.app/dashboard/approvals/req-20261204-001"
  }
}
```

### 6.4 Timeout para aprobaciones pendientes

- **Timeout default**: 24 horas
- **Acción al timeout**: Execution Agent pasa a siguiente oportunidad en cola
- **Configurable**: Variable de entorno `EXECUTION_APPROVAL_TIMEOUT_HOURS=24`

---

<a name="sec7"></a>
## 7. Integración con publicación y marketing

### 7.1 Arquitectura extendida multiagente

Propuesta de arquitectura completa con todos los agentes:

```
┌──────────────┐     ┌──────────────┐     ┌──────────────┐     ┌──────────────┐
│   Research    │ →   │  Execution   │ →   │  Publication  │ →   │   Marketing   │
│   Agent       │     │  Agent       │     │  Agent        │     │   Agent       │
└──────────────┘     └──────────────┘     └──────────────┘     └──────────────┘
       ↑                   ↑                     ↑                     ↑
   Research Workflow    MVP Dev +             Landing Pages +         Campaigns +
   (planner→report)     Content Gen            SEO Optimization        Analytics
```

### 7.2 Handoff Research → Execution → Publication

**Research Agent** produce `opportunity_specification` completa  
↓  
**Execution Agent** desarrolla MVP, genera contenido, configura marketing  
↓  
**Publication Agent** (nuevo componente propuesto) publica:
- Landing pages a hosting
- Artículos SEO a CMS
- Repositorios de código del MVP

### 7.3 Handoff Execution → Marketing

Execution Agent entrega a Marketing Agent:

```json
{
  "marketing_package": {
    "product_info": {
      "name": "ShopLocal AR",
      "value_proposition": "...",
      "target_audience": [...]
    },
    "content_assets": [
      {
        "type": "landing_page",
        "url": "https://shoplocal.ar/",
        "status": "deployed"
      },
      {
        "type": "blog_posts",
        "posts": ["Cómo vender online sin conocimientos técnicos", ...]
      }
    ],
    "campaign_config": {
      "channels": ["instagram", "linkedin"],
      "budget_ars": 50000,
      "target_metrics": {
        "cpa_target": 2000,
        "conversion_rate_min": 0.02
      }
    },
    "validation_results": {
      "landing_page_conversions": 15,
      "user_feedback_summary": "...",
      "ready_for_launch": true
    }
  }
}
```

### 7.4 Publicación de productos digitales

Publication Agent gestiona:

- **Hosting**: Despliegue de landing pages y MVP a Vercel/Netlify/Railway
- **CMS**: Publicación de artículos SEO en WordPress/Hugo
- **Versioning**: Etiquetado de repositorios (v0.1.0, v1.0.0)
- **Analytics**: Configuración de Google Analytics, Hotjar

---

<a name="sec8"></a>
## 8. Ciclo de retroalimentación basado en resultados comerciales

### 8.1 Evaluación Agent (nuevo componente propuesto)

Para cerrar el loop, proponemos un **Evaluation Agent** que evalúa productos lanzados y retroalimenta Research Agent:

```
┌──────────────┐     ┌──────────────┐     ┌──────────────┐
│   Marketing   │ →   │  Evaluation  │ →   │    Research   │
│   Agent       │     │   Agent      │     │   Agent        │
└──────────────┘     └──────────────┘     └──────────────┘
```

### 8.2 Datos que Evaluation Agent retroalimenta a Research

| Métrica | Fuente | Cómo afecta investigación futura |
|---------|--------|----------------------------------|
| **Conversion rate** | Analytics de landing page | Si < 2%, Research investiga mejor value proposition |
| **CAC (Customer Acquisition Cost)** | Marketing dashboard | Si > target, Research busca nichos más rentables |
| **LTV (Lifetime Value)** | Base de datos clientes | Si LTV/CAC < 3, Research ajusta targeting |
| **Churn rate** | Producto analytics | Si > 5% mensual, Research investiga causas de abandono |
| **NPS (Net Promoter Score)** | Encuestas a usuarios | Si < 7, Research busca mejoras de UX |

### 8.3 Formato de feedback para Research Agent

```json
{
  "feedback_from_evaluation": {
    "product_name": "ShopLocal AR",
    "launch_date": "2026-11-15",
    "evaluation_period": {
      "start": "2026-11-15",
      "end": "2026-12-04"
    },
    "metrics": {
      "total_users": 127,
      "conversion_rate": 0.034,
      "avg_cac_ars": 3200,
      "ltv_ars": 18500,
      "churn_rate_monthly": 0.08,
      "nps": 42
    },
    "insights": [
      {
        "category": "pricing",
        "finding": "Usuarios sensibles a precio en tier básico",
        "recommendation": "Investigar estrategias de pricing psicológico"
      },
      {
        "category": "features",
        "finding": "Funcionalidad WhatsApp más usada que emails",
        "recommendation": "Priorizar integraciones de mensajería en futuras iteraciones"
      }
    ],
    "research_recommendations": [
      {
        "action": "reinvestigar_nicho",
        "description": "Enfocarse en PYMEs de retail (no servicios)",
        "rationale": "Mejor LTV en segmento retail (25000 ARS vs 18000 ARS servicios)"
      },
      {
        "action": "ajustar_targeting",
        "description": "Excluir usuarios con < 10 empleados",
        "rationale": "Churn más alto en microempresas (15% vs 6% PYMEs)"
      }
    ]
  }
}
```

### 8.4 Cómo Research Agent usa feedback de Evaluation

Research Agent ajusta:

- **Queries de búsqueda**: Enfocarse en nichos con mejor LTV/CAC
- **Áreas prioritarias**: Si churn alto, investigar más en "retención" area
- **Fuentes preferidas**: Priorizar fuentes que mencionan casos de éxito reales

---

<a name="sec9"></a>
## 9. Arquitectura propuesta y justificación

### 9.1 Diagrama de arquitectura multiagente completa

```
┌─────────────────────────────────────────────────────────────────┐
│                    DATA AGENT MULTI-AGENT SYSTEM                  │
└─────────────────────────────────────────────────────────────────┘

┌──────────────┐     ┌──────────────┐     ┌──────────────┐
│  Research    │ →   │  Execution   │ →   │  Publication  │
│  Agent       │     │  Agent       │     │  Agent        │
│  (v1.0)      │     │  (v1.0)      │     │  (v0.1)*      │
└──────────────┘     └──────────────┘     └──────────────┘
       ↑                   ↑                     ↑
   Research Workflow    MVP Dev +             Landing Pages +
   (planner→report)     Content Gen            SEO Optimization        Analytics

       ↓                   ↓                     ↓
┌──────────────┐     ┌──────────────┐     ┌──────────────┐
│  Marketing   │ ←   │  Evaluation  │ ←   │    User       │
│  Agent       │     │   Agent      │     │   Feedback     │
│  (v0.1)*     │     │  (v0.1)*     │     │   Analytics    │
└──────────────┘     └──────────────┘     └──────────────┘

(* = componentes propuestos para futuras iteraciones)
```

### 9.2 Justificación de cada componente

| Componente | Por qué necesario | Estado actual |
|------------|-------------------|---------------|
| **Research Agent** | Identificar oportunidades de mercado mediante investigación estructurada | ✅ Implementado (v1.0) |
| **Execution Agent** | Transformar oportunidades en productos digitales accionables | ❌ Propuesto (diseño conceptual) |
| **Publication Agent** | Publicar landing pages, MVP, contenido SEO a hosting/CMS | ❌ Propuesto (nuevo componente) |
| **Marketing Agent** | Ejecutar campañas de adquisición de usuarios | ❌ Propuesto (integración con Execution) |
| **Evaluation Agent** | Evaluar productos lanzados y retroalimentar investigación | ❌ Propuesto (cierra el loop) |

### 9.3 Alternativas consideradas y descartadas

| Alternativa | Por qué no elegida |
|-------------|-------------------|
| **Monolito único** | No escalable, difícil de mantener, no aprovecha especialización |
| **Microservicios completos** | Overengineering para proyecto experimental, complejidad innecesaria |
| **Solo Research Agent (sin Execution)** | Investigación sin acción = sistema pasivo, no cumple objetivo de Data Agent |
| **Execution como módulo del Research** | Pierde autonomía, difícil de escalar a múltiples oportunidades paralelas |

### 9.4 Stack tecnológico propuesto (sin nuevas dependencias)

- **Research Agent**: Python + LangGraph (existente)
- **Execution Agent**: Python + FastAPI (mismo stack, nuevo workflow en LangGraph)
- **Publication Agent**: Python + scripts de despliegue (Vercel CLI, Railway API)
- **Marketing Agent**: Python + bibliotecas existentes (requests para APIs de ads)
- **Evaluation Agent**: Python + pandas para análisis de métricas

**Nota**: Todos los componentes usan el mismo stack tecnológico actual. No se agregan dependencias nuevas.

---

<a name="sec10"></a>
## 10. Plan de implementación por etapas

### 10.1 Matriz de priorización

| Etapa | Componente | Esfuerzo | Valor | Prioridad | Estado |
|-------|-----------|----------|-------|-----------|--------|
| **1** | Definir contrato JSON extendido | Bajo (2h) | Alto | ✅ Alta | 📄 Documentado en este archivo |
| **1** | Implementar Execution Agent (workflow LangGraph) | Medio (1-2 días) | Alto | ✅ Alta | ⏳ Pendiente de autorización |
| **2** | Integrar Publication Agent | Medio (2-3 días) | Medio | ⏳ Media | ⏳ Futura iteración |
| **2** | Integrar Marketing Agent | Bajo (1 día) | Medio | ⏳ Media | ⏳ Futura iteración |
| **3** | Implementar Evaluation Agent | Medio (2 días) | Alto | ⏳ Baja-Media | ⏳ Futura iteración |
| **3** | Configurar feedback loop Research←Evaluation | Bajo (1 día) | Alto | ⏳ Baja-Media | ⏳ Futura iteración |

### 10.2 Etapa 1: Contrato y Execution Agent (prioridad alta)

**Objetivo**: Definir contrato JSON y prototipar Execution Agent básico.

**Tareas**:

1. ✅ **Definir esquema Pydantic extendido** (completado en este documento)
2. ⏳ **Implementar Execution Agent workflow** en LangGraph:
   - Nodo `validate_opportunity`: Verifica calidad de datos del Research Agent
   - Nodo `prioritize_actions`: Clasifica oportunidades y decide acciones
   - Nodo `execute_task`: Ejecuta tareas (generación de contenido, desarrollo MVP)
   - Nodo `report_progress`: Genera reportes de progreso
3. ⏳ **Crear prompts system** para Execution Agent (incluido en sección 5.5)
4. ⏳ **Implementar mecanismo de aprobación humana** (webhooks, timeout)

**Entregables**:
- Esquema JSON extendido (✅ completado)
- Workflow LangGraph de Execution Agent (⏳ pendiente)
- Prompts system para Execution Agent (✅ diseñados)

**Criterio de éxito**: Execution Agent puede procesar salida del Research Agent y generar landing page básica.

### 10.3 Etapa 2: Publicación y Marketing (prioridad media)

**Objetivo**: Integrar Publication y Marketing Agents.

**Tareas**:

1. ⏳ **Implementar Publication Agent**:
   - Script para desplegar landing pages a Vercel/Netlify
   - Configuración de analytics (Google Analytics, Hotjar)
2. ⏳ **Implementar Marketing Agent**:
   - Integración con APIs de ads (Facebook, LinkedIn)
   - Generación de creatividades para campañas
3. ⏳ **Conectar Execution → Publication/Marketing**: Handoff de artefactos

**Entregables**:
- Publication Agent funcional
- Marketing Agent funcional
- Handoffs definidos entre agentes

**Criterio de éxito**: Execution Agent puede desplegar landing page y configurar campaña de ads básica.

### 10.4 Etapa 3: Evaluación y feedback loop (prioridad media-baja)

**Objetivo**: Implementar Evaluation Agent y cerrar el loop con Research.

**Tareas**:

1. ⏳ **Implementar Evaluation Agent**:
   - Lectura de analytics de productos lanzados
   - Cálculo de métricas (conversion rate, CAC, LTV, churn, NPS)
2. ⏳ **Generar feedback para Research Agent**:
   - Formato JSON de feedback (sección 8.3)
   - Lógica para ajustar queries y áreas prioritarias
3. ⏳ **Configurar pipeline de feedback**: Research ← Evaluation

**Entregables**:
- Evaluation Agent funcional
- Feedback loop configurado
- Métricas de evaluación en dashboard

**Criterio de éxito**: Sistema puede iterar basado en resultados comerciales reales.

### 10.5 Roadmap visual (Gantt simplificado)

```
Semana | Etapa 1 (Contrato + Execution) | Etapa 2 (Publication + Marketing) | Etapa 3 (Evaluation)
-------|--------------------------------|----------------------------------|----------------------
W1     | ████████                       |                                  |
W2     | ████████████                   |                                  |
W3     |                                | ████                             |
W4     |                                | ████████                         |
W5     |                                |                                  | ████████
```

### 10.6 Decisiones para proceder con implementación

Para iniciar la implementación del Execution Agent (Etapa 1), se requiere:

- ✅ **Aprobación de diseño**: Este documento define el contrato y arquitectura conceptual
- ⏳ **Autorización para modificar código fuente**: Necesario implementar Execution Agent workflow
- ⏳ **Recursos de desarrollo**: Tiempo estimado 1-2 días para prototipo funcional

**Siguiente paso recomendado**: Solicitar autorización explícita del usuario para comenzar implementación de Execution Agent.

---

## Apéndices

### A. Referencias a documentación existente

- `docs/ai-context/ARCHITECTURE.md`: Arquitectura técnica actual
- `docs/ai-context/AUDIT_STATUS.md`: Limitaciones conocidas del Research Workflow
- `agent/app/nodes/research/worker.py`: Implementación actual de clasificación de evidencia

### B. Cambios propuestos vs código existente

| Componente | Archivo a modificar | Cambio propuesto |
|------------|---------------------|------------------|
| Research Agent | `agent/app/nodes/research/report.py` | Agregar campos extendidos al JSON de salida |
| Execution Agent | `agent/app/workflows/execution.py` (nuevo) | Nuevo workflow LangGraph |
| Publication Agent | `agent/app/workflows/publication.py` (nuevo) | Nuevo workflow LangGraph |

**Nota**: Estos cambios requieren autorización explícita del usuario (restricción en QWEN.md).

### C. Licencia y uso

Este documento es parte del proyecto Data Agent v1 y está bajo la misma licencia que el código fuente del proyecto.

---

*Documento generado por Qwen Code para BENCHMARK PRUEBA 03: DISEÑO DE ARQUITECTURA MULTIAGENTE*  
*Fecha: 4 de diciembre de 2026*  
*Estado: ENTREGABLE - Listo para revisión y autorización de implementación*
