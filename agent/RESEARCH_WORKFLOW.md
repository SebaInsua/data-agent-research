# Research Workflow v1

## Alcance

Este primer workflow agrega investigación exploratoria de oportunidades digitales al servicio `agent` sin modificar el grafo existente de procesamiento de archivos.

### Flujo

`ResearchRequest -> research_planner -> Send(research_worker x3) -> aggregate_evidence -> evaluate_opportunity -> generate_report`

Los workers cubren tres áreas: demanda, competidores y problemas. Cada uno consulta la web mediante DuckDuckGo (paquete `ddgs`) y devuelve evidencias estructuradas con URL, título, fragmento, dominio y fecha de recopilación.

## Ejecutar

1. Instalar dependencias del servicio:

   ```bash
   pip install -r requirements.txt
   ```

2. Configurar `DATABASE_URL` como en el servicio actual. El lifespan existente utiliza PostgreSQL y el mismo checkpointer para ambos grafos.
3. Iniciar el servicio con el comando habitual del proyecto.
4. Enviar `POST /research/run`:

   ```json
   {
     "research_id": "bakery-001",
     "thread_id": "research-bakery-001",
     "market": "productos digitales para pequeños negocios de alimentos",
     "target_segment": "emprendimientos de repostería casera",
     "objective": "Identificar problemas que puedan resolverse con plantillas y herramientas digitales",
     "geography": "Argentina",
     "language": "es",
     "max_results_per_query": 5
   }
   ```

## Tests

Desde `agent/`:

```bash

pytest tests/research -q
```

Los tests usan un proveedor de búsqueda simulado para no depender de internet ni de un servicio externo.

## Límites conocidos de v1

- DuckDuckGo proporciona resultados/snippets; todavía no se descarga ni analiza el contenido completo de cada página.
- El planner usa consultas deterministas, no un LLM. Esto hace que el plan sea reproducible y fácil de probar.
- Las puntuaciones son indicadores de cobertura de evidencias, no estimaciones de demanda, ventas, rentabilidad ni probabilidad de éxito.
- Los resultados requieren revisión humana. No se publican productos ni se ejecutan compras o acciones comerciales.
- La investigación no cubre aún tendencias históricas, volúmenes absolutos de búsqueda ni datos privados de marketplaces.
- En v1 se reutiliza el checkpointer PostgreSQL existente; el guardado histórico normalizado de investigaciones en tablas propias queda para una iteración posterior.
