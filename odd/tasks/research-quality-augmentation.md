# Research quality augmentation (Idea 1 IMPLEMENTADA — Idea 2 en propuesta)

Estado: **Idea 1 (human-in-the-loop de research) AUTHORIZED e IMPLEMENTADA + VERIFICADA** (usuario 2026-12-24, verbatim en L2 del doc formal `odd/tasks/research-human-in-the-loop.md`; commits T1 `22f4c4b`, T2 `9b81e89`, T3 `113ee4f`). **Idea 2 (experimento GPT-6 Luna para síntesis) sigue PROPUESTA, fuera de alcance.** Capturada el 2026-12-23 para la reestructuración de `.md` planificada al día siguiente.

## Problema

La calidad del producto está bounded por **dos cuellos de botella separados**:

1. **Input (research)**: el research con tier gratuito no llega a material completo/preciso → faltan datos, hay vacíos.
2. **Síntesis (modelo actual qwen4)**: techo bajo de coherencia/redacción → duplicados, contradicciones y typos en el ebook.

Mejorar solo uno no basta. Hay que atacar los dos.

## Idea 1 — Human-in-the-loop de research (mejora de input)

El agente de research deja de intentar llenar todos los vacíos solo y emite un **`resource_request` estructurado**: lista concreta de qué falta (qué + por qué + formato sugerido). El usuario reúne ese material y se lo devuelve.

- **Decisión de formato**: el agente pide el material **en texto** (pegado, o `.txt`/`.md` en un zip). **Sin OCR en el pipeline.**
- Las capturas se resuelven **afuera**: el usuario las pasa por GPT/Luna y entrega el texto. (GPT-6 Luna acepta input de imagen, así que también podrían procesarse directo si se cablea después.)
- **Flujo**: research emite `resource_request` → usuario aporta material → un paso de ingesta/complemento lo integra y regenera el informe. Dos fases (pausa/resume o job de complemento).
- **MVP**: arrancar con el chat de research existente (pegar texto) antes de construir el flujo con zip.

## Idea 2 — Evaluar GPT-6 Luna para la síntesis (mejora de calidad)

GPT-6 Luna (`gpt-6-luna`, OpenAI) es el modelo barato/rápido de la familia GPT-6, especializado en redacción cotidiana. Precio ~$0,10 input / $0,50 output por 1M tokens (caché −90%), input de texto + imagen. **El costo es negligible (centavos por producto), así que el costo deja de ser el criterio; el criterio es el fit de capacidad.**

- La fortaleza de Luna (redacción) apunta justo al cuello de síntesis; su debilidad (inteligencia bajo promedio) se compensa con mejor input (Idea 1).
- **Plan**: experimento barato → generar **un producto** con Luna como generador, y/o una **pasada de refinamiento con Luna** sobre el draft de qwen4; comparar contra el baseline qwen4; decidir con evidencia si Luna pasa a ser el generador o queda como pasada. No se asume, se mide.

## Combo ganador probable

Human-in-the-loop de research (buen input) + **Luna como escritor** (mejor redacción, barato). Ataca los dos cuellos a la vez.

## Pendientes / diferido

- **Config de modelos**: cómo cablear Luna (`model-router` / `Modelfile-9b`) — **diferido por el usuario** ("no te preocupes de momento").
- Luna como generador vs pasada de refinamiento → lo decide el experimento.
- `resource_request` como pausa/resume vs job de complemento → decidir al implementar.

## Estado

Idea 1 implementada y verificada en `odd/tasks/research-human-in-the-loop.md` (feature doc formal con Specs/Tasks/Log; suites backend 569 / agent research 256 / frontend build+lint green). Idea 2 (Luna) sigue siendo propuesta — se decide cuando el usuario la autorice.