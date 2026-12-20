# Experimento #1: Nuevas Consultas para Área "Problems"

## Fecha
4 de diciembre de 2026

## Objetivo
Reemplazar las consultas del área `problems` que apuntaban casi exclusivamente a Reddit (rendimiento: 1/8 = 12.5%) por una estrategia híbrida con fuentes más activas en 2026.

## Hipótesis
Cambiar las consultas de Reddit a Twitter/X, Instagram y foros locales aumentará la cobertura de problemas desde 1/8 a ≥5/8 evidencias relevantes.

---

## Cambios Implementados

### Archivo Modificado
`agent/app/nodes/research/planner.py`

### Consultas Anteriores (8 queries - Reddit-focused)
```python
"microemprendedores Argentina problemas administrar negocio",
"emprendedores Argentina dificultades controlar ventas y gastos",
"vendedores Instagram Argentina problemas gestionar pedidos",
"pequeños negocios Argentina control de stock inventario",
"emprendedores Argentina Excel planillas ventas administración",
"site:reddit.com/r/NegociosArgentina emprendimiento problemas ventas",
"site:reddit.com/r/Argentina emprendedores vender administrar negocio",
"site:reddit.com/r/smallbusiness inventory sales tracking small business problems",
```

**Problema**: 7/8 consultas apuntaban a Reddit, que tiene baja actividad en Argentina y requiere login para ver comentarios completos.

### Consultas Nuevas (10 queries - Híbridas)

#### Categoría 1: Twitter/X (Fuentes principales)
```python
"site:twitter.com/x emprendedor Argentina problemas negocio dificultades",
"site:thread/twitter.com/x microemprendedor Argentina dificultad vender gestionar pedidos",
```

**Razón**: Twitter/X tiene alta actividad de emprendedores reportando problemas en tiempo real. El filtro `site:twitter.com/x` asegura capturar tweets públicos.

#### Categoría 2: Instagram (Posts públicos)
```python
"site:instagram.com microemprendedor Argentina dificultad vender gestionar pedidos",
"site:instagram.com emprendedor Argentina problema administrar negocio 2026",
```

**Razón**: Muchos microemprendedores en Argentina usan Instagram para mostrar sus productos y a veces mencionan dificultades. Los posts públicos son indexables por Google.

#### Categoría 3: Foros y Comunidades Locales
```python
"site:emprendedores.com foro problemas administrar negocio Argentina",
"site:facebook.com grupos emprendedores Argentina problemas comunes 2026",
```

**Razón**: Estos sitios tienen discusiones más profundas sobre problemas específicos del mercado local.

#### Categoría 4: Pain Points Específicos (Frases de dolor)
```python
"\"no sé cómo\" vender online Argentina emprendedor",
"\"dificultad para\" gestionar pedidos Instagram microemprendimiento",
"\"problema con\" cobrar clientes emprendimiento Argentina",
```

**Razón**: Estas frases capturan expresiones naturales de frustración que indican problemas reales vs. contenido genérico.

#### Categoría 5: Reddit (Backup - baja prioridad)
```python
"site:reddit.com/r/NegociosArgentina emprendimiento problemas ventas",
```

**Razón**: Se mantiene como consulta de respaldo, pero ya no es la fuente principal.

---

## Métricas Esperadas

| Métrica | Antes | Después (esperado) |
|---------|-------|-------------------|
| Consultas totales | 8 | 10 (+25%) |
| Fuentes principales | Reddit (87.5%) | Twitter/X (40%), Instagram (20%), Foros (20%), Reddit (20%) |
| Cobertura esperada | 1/8 = 12.5% | ≥5/10 = 50%+ |
| Relevance score esperado | ~1.5 | ~3.0-4.0 |

---

## Próximos Pasos

1. **Ejecutar nueva investigación** con las consultas actualizadas
2. **Medir impacto** en:
   - Número de evidencias encontradas para "problems"
   - Score de relevancia promedio
   - Diversidad de fuentes (Twitter, Instagram, foros vs Reddit)
3. **Iterar** con ajustes basados en resultados

---

## Notas Adicionales

- Las consultas con `site:` aseguran que el scraper busque específicamente en esos dominios
- Las frases entre comillas (`"no sé cómo"`) buscan coincidencias exactas de dolor real
- El año "2026" en algunas consultas ayuda a filtrar contenido reciente y relevante
