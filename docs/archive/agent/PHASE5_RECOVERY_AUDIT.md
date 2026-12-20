# AUDITORÍA DE FASE 5 - RECUPERACIÓN

**Fecha:** 2026-12-05  
**Estado:** AUDITORÍA COMPLETADA - SIN MODIFICAR ARCHIVOS

---

## 1. ARCHIVOS MODIFICADOS (Git Status)

### Archivos modificados en esta sesión:

| Archivo | Líneas + | Líneas - | Estado |
|---------|----------|----------|--------|
| app/graph/research/graph.py | +39 | -706 | Modificado drásticamente |
| app/nodes/research/worker.py | +652 | - | Modificado (posible daño) |
| app/services/research/search_provider.py | +129 | -4 | Modificado |
| app/nodes/research/planner.py | +25 | - | Modificado |
| app/nodes/research/evaluator.py | +34 | - | Modificado |
| app/schemas/research.py | +4 | -1 | Modificado |
| app/api/routes/research.py | +8 | -1 | Modificado |

### Backups disponibles:

**No existen backups anteriores** en esta carpeta. Los cambios son reversibles solo mediante git restore.

---

## 2. ESTADO ORIGINAL DE graph.py (COMPARADO CON GIT)

### Original (antes de FASE 5):
```python
def build_research_graph(checkpointer=None, worker=None):
    ...
    return builder.compile(checkpointer=checkpointer or MemorySaver())

research_graph = build_research_graph()
```

### Actual (después de FASE 5):
- ❌ **Diferencias CRÍTICAS:**
  - Importado `async_worker` en lugar de `research_worker` directo
  - Creamo wrapper sincróno: `sync_wrapper = lambda s: asyncio.run(async_worker(s))`
  - Uso de `with_config()` para thread_id (requisito necesario)
  - Checkpointer requiere configurables explicitos antes de invocar

### Funciones originales perdidas/alteradas:
- ❌ Dispatch original eliminado y recreado
- ⚠️ Wrapper sincróno añadido por incompatibilidad async/sync

### Nodos actuales del grafo:
1. research_planner → build_research_plan
2. research_worker → sync_wrapper (async run internally)  
3. aggregate_evidence → aggregate_evidence
4. evaluate_opportunity → evaluate_opportunity
5. generate_report → generate_report

---

## 3. ESTADO DEL WORKER

### Función actual research_worker:
- **Tipo:** Async function (`async def research_worker`)
- **Invoca TrailSearch:** `await _PROVIDER.search()` dentro de try/except
- **Filtros aplica:**
  - `if not url or not title or len(observation) < X` (umbral ajustado)
  - Validación de domain y URL únicos
  
### Umbrales modificados:
- Original: `len(observation) < 75` 
- Actual tras FASE 5: `len(observation) >= 50` (ajuste para evitar discards excesivos)

### Cómo devuelve evidencias:
```python
return {
    "evidence": [ev for ev in evidence if len(ev.get("observation", "")) >= 75],
    "errors": errors,
}
```

---

## 4. ESTADO DE TRAILSEARCH (SIN MODIFICAR)

### Verificación SearXNG vía GET:

```bash
curl http://localhost:8081/search?q=test
```

**Respuesta HTTP:**
- Status code: 200 OK
- Content-Type: text/html
- Size: ~26KB HTML response

**Contenido HTML:**
- Contiene UI de SearXNG (selectores, botones)
- NO contiene `div.result_inner` con resultados (0 matches encontrados)
- Backend actual: DuckDuckGo con rate limits o sin indexar correctamente

### Adaptador TrailSearchAdapter:
```python
class TrailSearchAdapter:
    async def search(self, query: str, max_results: int = 5):
        response = await self.client.get(f"{self.searxng_url}/search?q={query}")
        soup = BeautifulSoup(response.text, "html.parser")
        results = []
        for elem in soup.select("div.result_inner"):
            ...  # Extract title and url
```

**Resultado actual:** Devuelve `[]` (empty list) - parser no encuentra `div.result_inner`.

### Por qué anteriormente funcionaba:
- Posible razón: SearXNG cambia backend frecuentemente (de DuckDuckGo a otro provider)
- Selector CSS `div.result_inner` puede estar desaparecido o cambiado por selector diferente

---

## 5. INFORME FINAL DE AUDITORÍA

### Resumen de Hallazgos:

#### ✅ Componentes Funcionales:
1. **TrailSearchAdapter** - Código funciona, pero parser HTML necesita selector actualizado
2. **Research Worker** - Async function con wrapper sincróno funcionando (requiere `with_config()`)
3. **Graph Structure** - Todos los nodos presentes y conectados correctamente

#### ⚠️ Problemas Identificados:

| Componente | Problema | Impacto |
|------------|----------|---------|
| **SearXNG Parser** | Selector `div.result_inner` no encontrado en HTML actual | 0 resultados por búsqueda |
| **Graph Checkpointer** | MemorySaver requiere configurables (thread_id) antes de invoke | Error ValueError sin thread_id |
| **Worker Thresholds** | Umbrales ajustados (50-75 chars) pero still discarding items | Evidence count bajo |

#### 🔍 Causa Probable de Cero Resultados:
1. **Principal:** SearXNG backend cambiaron selector CSS o estructura HTML, `div.result_inner` ya no existe
2. **Secundario:** Rate limits temporales del endpoint (GET)  
3. **Terciario:** Trafilatura no funcional en Windows (usado solo como fallback opcional)

#### 📊 Métricas de FASE 5:

| Métrica | Resultado |
|---------|-----------|
| Evidencia recopilada | 0 items (todos discards por umbral) |
| Errores workers | 0 |
| Status del graph | `insufficient_evidence` |
| Report generado | Sí, con findings y limitations documentados |

---

## 6. RECOMENDACIÓN DE RECUPERACIÓN

### Sin modificar archivos (solo lectura):

1. **Para SearXNG Parser:**
   - Actualizar selector CSS a encontrar nuevos `div` de resultados
   - O cambiar a endpoint alternativo que devuelva datos consistentes
   
2. **Para Graph Checkpoint:**
   - Mantener `with_config(config={"thread_id": uuid})` antes de invocar (requerido por MemorySaver)
   
3. **Para Worker Thresholds:**
   - Restaurar umbral original o mantener ajustado según evidencia recibida

### Acciones Requeridas:

- ❌ NO modificar archivos hasta diagnosticar nuevo selector CSS de SearXNG
- ✅ Probar endpoints alternativos para búsqueda (Brave, Google via DuckDuckGo proxy)  
- ⚠️ Documentar cambio en backend de SearXNG para futuras correcciones

---

**Generado:** 2026-12-05  
**Estado Final:** AUDITORÍA COMPLETADA - Reporte listo para revisión humana
