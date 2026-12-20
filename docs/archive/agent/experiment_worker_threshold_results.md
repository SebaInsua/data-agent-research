# Experimento 1a: Umbral de longitud de body en worker.py

## Objetivo
Determinar si el umbral de 100 caracteres es demasiado estricto y qué evidencia se conserva/descarta con distintas combinaciones.

## Configuración del experimento

### Proveedores probados (4 tipos)
| Proveedor | Longitud real del body | Descripción |
|-----------|------------------------|-------------|
| FakeProvider | 22 chars | Body muy corto - caso actual del test |
| FakeProviderShort | 137 chars | Body corto pero más largo |
| FakeProviderMedium | 206 chars | Body mediano |
| FakeProviderLong | 205 chars | Body largo |

### Umbrales probados (5 valores)
- 50, 75, 100, 150, 200 caracteres

## Resultados de la tabla comparativa

```
Proveedor                  Body Length   Umbral   Estado
------------------------------------------------------------------------
FakeProvider               22            50       DISCARD(missing_data)
FakeProvider               22            75       DISCARD(missing_data)
FakeProvider               22            100      DISCARD(missing_data)
FakeProvider               22            150      DISCARD(missing_data)
FakeProvider               22            200      DISCARD(missing_data)
------------------------------------------------------------------------
FakeProviderShort          137           50       KEPT
FakeProviderShort          137           75       KEPT
FakeProviderShort          137           100      KEPT
FakeProviderShort          137           150      DISCARD(missing_data)
FakeProviderShort          137           200      DISCARD(missing_data)
------------------------------------------------------------------------
FakeProviderMedium         206           50       KEPT
FakeProviderMedium         206           75       KEPT
FakeProviderMedium         206           100      KEPT
FakeProviderMedium         206           150      KEPT
FakeProviderMedium         206           200      KEPT
------------------------------------------------------------------------
FakeProviderLong           205           50       KEPT
FakeProviderLong           205           75       KEPT
FakeProviderLong           205           100      KEPT
FakeProviderLong           205           150      KEPT
FakeProviderLong           205           200      KEPT
------------------------------------------------------------------------
```

## Umbral crítico por proveedor

| Proveedor | Body Length | Umbral crítico (mínimo que descarta) |
|-----------|-------------|---------------------------------------|
| FakeProvider | 22 chars | 50 |
| FakeProviderShort | 137 chars | 150 |
| FakeProviderMedium | 206 chars | Ninguno (todos conservan) |
| FakeProviderLong | 205 chars | Ninguno (todos conservan) |

## Análisis del umbral actual (100 caracteres)

### Proveedores CONSERVADOS por umbral 100:
- ✓ FakeProviderShort (137 chars)
- ✓ FakeProviderMedium (206 chars)
- ✓ FakeProviderLong (205 chars)

### Proveedores DESCARTADOS por umbral 100:
- ✗ FakeProvider (22 chars)

## Hallazgo clave

**El umbral de 100 caracteres del worker.py actual DESCARTA:**
- FakeProvider con body de solo 22 caracteres

## Pregunta abierta

¿Los resultados con body < 100 chars representan:
1. **Ruido de búsqueda** que debe filtrarse? → Mantener umbral actual (100)
2. **Datos válidos** que deben conservarse? → Reducir umbral (75 o menos)

## Umbrales alternativos viables

| Umbral | Características | Trade-off |
|--------|-----------------|-----------|
| 50 | Más permisivo, conserva todos los proveedores | Podría incluir más ruido |
| 75 | Conserva FakeProviderShort y superiores | Balance entre sensibilidad y precisión |
| 100 | Umbral actual (descarta body < 100) | Balance conservador |
| 150+ | Más estricto, solo conserva resultados largos | Alta precisión pero baja cobertura |

## Decisión pendiente

Basado exclusivamente en los datos medidos, se debe determinar:

**Recomendación:** Revisar ejemplos reales de resultados con body < 100 chars para evaluar si aportan valor o son irrelevantes.

- Si son **ruido**: mantener umbral actual (100)
- Si son **datos válidos**: reducir umbral a 75 o menos

---
*Análisis generado exclusivamente a partir de datos medidos, sin conclusiones predeterminadas.*
