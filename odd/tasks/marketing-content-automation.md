# Feature: marketing-content-automation

**Status: DECISIONES TOMADAS / implementación NO autorizada.** El usuario decidió (2026-12-20) la dirección (modelos locales, contrato de content brief, estrategia de un solo canal por nicho) pero **no autorizó implementar**: primero debe cerrar los otros agentes. Cuando autorice, abrir `## Specs`/`## Tasks` propios y ramificar desde `main`/tag `v1.0` (P9 de `odd/tasks/research-quality.md`); este md es el plan + decisiones capturadas de la conversación.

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

## Decisión Q1: modelos locales de video/audio (decidido 2026-12-20)

El usuario quiere generación **local** (no APIs de pago), con calidad objetivo **6-7/10**. Hardware verificado en su PC: **RTX 3060 12GB VRAM, i5-14400F, 32GB RAM** (Windows).

**Stack elegido (investigación web dic 2026, pendiente de benchmark local):**
- **Video principal: Wan 2.2 5B Turbo (GGUF Q4-Q6)** — 720p 24fps, ~8GB VRAM, medido ~3-5 min por clip de 5s en ComfyUI. Acepta **texto+imagen → video** (I2V): clave para partir de screenshots reales del producto.
- **Video fallback/draft: Wan 2.1 1.3B GGUF** (480p, ~9 min/clip en la 3060) y **LTX-Video 2B** (~30s/clip, calidad menor — solo prototipos).
- **Runner: WanGP o ComfyUI** (VRAM desde 6GB).
- **Audio/voz: F5-TTS** (~1.3GB, conversacional natural, clonación, multilingüe) o Kokoro 82M (rápido, entrega plana).

**Advertencias honestas:**
- Las cifras son de benchmarks/comunidad, **no probadas en esta máquina**; el paso siguiente natural es un **benchmark local** (Wan 2.2 5B Turbo + F5-TTS con 3-5 prompts reales) para validar el 6-7/10 antes de implementar.
- **Soporte de español** de las voces: pendiente de prueba local, no dar por dado.
- Estrategia honesta: **I2V partiendo de screenshots/proof points reales** del producto > T2V puro (coherente con la disciplina de procedencia del proyecto). 6-7/10 es alcanzable para B-roll/demos con voz; el salto de calidad real viene de esa estrategia.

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

**Handoff "content brief"** — contrato DEFINIDO por el asistente (usuario: "esta parte te la dejo a vos"), tipo brief ejecutor pero de marketing:

```
content_brief:
  product:        { nombre, artifact_path, resumen_que_hace }
  value_prop:     del brief ejecutor
  audience:       de R6 audience_channels
  channels:       [{ canal, formato, content_type, hook_3s, guion_outline, cta }]
  proof_points:   [{ claim, fuente, provenance: real|derived }]   ← nada sin fuente
  brand:          { tono, idioma, estilo_visual }
  cost_gate:      { presupuesto_por_asset, regla_de_degradacion }
  human_gate:     review obligatorio antes de publicar
```

Invariantes: **todo proof point lleva provenance** (si no es real ni derivable, no entra) y **el stage decide qué asset vale la pena por canal** — no genera por generar; provider degradado → se marca, no se inventa.

**Anti-bloat / degradación honesta** (patrón del proyecto): el stage de contenido decide *qué asset vale la pena* generar por canal y degrada honestamente cuando un provider no está disponible — no genera por generar.

## Decisión estrategia de canales: UN canal por nicho/marca (decidido 2026-12-20)

El usuario preguntó si mantener un canal por producto o uno solo por nicho. **Decisión: un solo canal por nicho/marca**, productos como temas/episodios del canal (build in public), no como identidades.

Razones: (1) el algoritmo premia la consistencia de nicho; canales por producto arrancan de cero siempre; (2) una persona sola no puede mantener varios canales activos — se mueren por abandono; (3) los productos digitales son episodios del funnel, la marca paraguas acumula confianza.

**Única excepción:** dos productos con audiencias/nichos genuinamente distintos → ahí segmentá. El propio **R6 `audience_channels`** puede decidirlo: si los canales de dos candidatos no se solapan, son nichos distintos.

## Decisiones abiertas (confirmar al autorizar el feature)

- ~~¿Qué providers de video/audio están disponibles y con qué presupuesto?~~ → **Resuelto: local** (Wan 2.2 5B Turbo + F5-TTS/Kokoro), sujeto a benchmark local.
- ¿Contenido **one-shot** por producto o **continuo/programado** (calendario, A/B)? → **sigue abierto**.
- ~~¿Human-in-the-loop antes de publicar?~~ → **Sí**, incluido como `human_gate` en el content brief (usuario delegó el contrato al asistente).
- **Cuándo implementar**: diferido — el usuario primero debe cerrar los otros agentes.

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
- **L2** (2026-12-20): sesión nueva retoma la conversación. Tres decisiones del usuario: (1) generación **local** de video/audio, objetivo calidad 6-7/10 — se investiga hardware (RTX 3060 12GB) y modelos (Wan 2.2 5B Turbo / F5-TTS); (2) contrato de content brief "te la dejo a vos" → definido por el asistente; (3) pregunta de estrategia → decisión: un canal por nicho/marca. Verbatim del cierre: "Perfecto, guarda todo esto en el .md, de momento solo estoy tomando decisiones no voy a implementar nada porque primero tengo que cerrar los otros agentes". **Implementación NO autorizada.** Memoria obs **136** (`marketing/local-media-models`).