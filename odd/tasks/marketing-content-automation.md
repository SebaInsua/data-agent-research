# Feature: marketing-content-automation

**Status: PLAN / backlog — NO autorizado, NO iniciado.** Documento de dirección para retomar en una sesión nueva. Cuando el usuario autorice la implementación, abrir `## Specs`/`## Tasks` propios y ramificar desde `main`/tag `v1.0` (P9 de `odd/tasks/research-quality.md`); este md es solo el plan capturado de esta conversación.

## Contexto del flujo

`research → brief ejecutor → ejecutor construye el producto → humano publica/make marketing`. El usuario quiere agregar **automatización de generación de contenido multimedia/audiovisual** para todo lo que es el marketing de productos digitales.

Preguntas de arquitectura hechas el 2026-12-20 (resueltas como recomendación, pendientes de decisión):
1. ¿Cómo hacer el marketing sabiendo que son productos digitales?
2. ¿La automatización de contenido va dentro del ejecutor o como etapa siguiente?

## Dirección de marketing (recomendación — Q1)

El marketing de un producto digital **no es un asset, es un funnel**: awareness → interés → decisión. La pieza clave ya existe: **R6 `audience_channels`** dice *dónde* está la audiencia. El marketing debe ser **por canal**, con el formato que cada canal premia:

- **TikTok / Reels / Shorts**: video vertical corto → hook (3s) → demo → CTA.
- **YouTube**: demo completo / tutorial ("cómo lo uso", "cómo lo hice").
- **Reddit / foros**: contenido de valor primero, cero hard-sell.
- **X / threads**: tips, hilos, "build in public".
- **Landing / email**: copy de decisión, objeciones, prueba social.

Tipos de contenido que más convierten para producto digital: **demo/"cómo funciona"**, **tutorial de valor**, **prueba social/testimonio**, **build-in-public**, **comparativa**, **lead magnet**, **FAQ/objeciones**.

Regla de oro (coherente con la disciplina de procedencia del proyecto): el contenido se apoya en los **proof points reales** del producto (features reales, precio, diferenciación del brief) — **nada de claims inventados**. El automation no "genera videos" genéricos, sino "el asset específico que cada canal necesita, con los proof points reales".

## Integración: stage de contenido SEPARADO del ejecutor (recomendación — Q2)

**Recomendación: etapa siguiente, separada. No mezclar en el ejecutor.** Razones:

1. **Separación de concerns + acceptance criterion limpio.** Ejecutor = "¿el producto funciona?". Contenido = "¿el contenido convierte / es por canal / on-brand?". Dos criterios de aceptación distintos.
2. **Perfil de costo/latencia/modelo distinto.** Video/audio es caro, lento y suele usar otros providers/modelos. Aislarlo permite tuning, gating/batching y switch de provider sin tocar el ejecutor.
3. **Re-ejecutabilidad.** Si cambia el producto → re-generar contenido sin rebuildar; si cambia la estrategia de canal → re-generar sin rebuildar. El ejecutor es build one-shot; el marketing es actividad continua/repetible → mejor como stage/servicio aparte.
4. **Calza con el patrón del pipeline** (cada etapa = un contrato). El contenido necesita su propio handoff: un **"content brief"** derivado del artefacto del producto + brief ejecutor + canales R6.
5. **Gate humano.** El stage de contenido produce assets revisables antes de que el usuario publique.

Pipeline propuesto:

```
research → executor brief → ejecutor (build)
        → product artifact + content brief
        → agente de contenido (assets por canal)
        → revisión → humano publica / marketing
```

**Handoff "content brief"** (contrato tipo brief ejecutor pero de marketing): value prop, audience, channels (de R6), content types por canal, proof points/features reales, tono de marca, CTA, cost gate.

**Anti-bloat / degradación honesta** (patrón del proyecto): el stage de contenido decide *qué asset vale la pena* generar por canal y degrada honestamente cuando un provider no está disponible — no genera por generar.

## Decisiones abiertas (confirmar al autorizar el feature)

- ¿Qué providers de video/audio están disponibles y con qué presupuesto?
- ¿Contenido **one-shot** por producto o **continuo/programado** (calendario, A/B)?
- ¿Human-in-the-loop antes de publicar? (recomendado: **sí** — el contenido generado es lo que el usuario publica).

## Insumos ya existentes (reutilizar, no reinventar)

- **R6 `audience_channels`** (`agent/app/nodes/research/candidate_scoring.py`) — canales de la audiencia.
- **Executor brief** (Fase 4, `agent/app/services/research/executor_brief.py`) — value prop / audience / differentiation.
- **Disciplina de procedencia honesta** (real/derived/unavailable) — extenderla al contenido (nada fabricado).

## Referencias

- Memoria obs **135** (`architecture/marketing-content-automation`) — recomendación completa.
- Memoria obs **134** — resumen de sesión (Fase 5 cerrada, estado Git).
- `odd/tasks/research-quality.md` — flujo del proyecto, P9 (ramificar desde `main`/`v1.0`).

## Log

- **L1** (2026-12-20): usuario pregunta arquitectura de marketing + integración de contenido; se entrega recomendación (marketing channel-first/funnel; stage de contenido separado del ejecutor con handoff "content brief"). Usuario pide crear este md y guardar la conversación para continuar en sesión nueva. **No autorizado a implementar.**