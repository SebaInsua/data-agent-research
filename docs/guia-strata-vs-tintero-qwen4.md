# Guía: probar Strata con Qwen4 y compararlo con Tintero

**Fecha:** 2026-12-19 · **Máquina objetivo:** PC1 (MUSBON, Windows) — **RTX 3060 12 GB VRAM + 32 GB RAM**

---

## 0. Contexto: qué son estos motores

| | **Strata** (Niko1221/Strata) | **Tintero** (GodGMN/tintero) |
|---|---|---|
| Qué es | Motor de inferencia local, open source (MIT), instalación de un clic en Windows/Linux/Mac | Servidor de inferencia local (chat en navegador + API), corre Qwen4 e Inkling-2-Mini |
| Linaje | Proyecto original | Tintero se construye sobre el motor Maya de Project **Maya**, que **nació de Strata** — comparten la idea de offload de expertos MoE a CPU/RAM |
| Qwen4 | Qwen4-35B-A3B con packs propios: **Compact 11.49 GB (tarjeta 12 GiB)**, Balanced 22.64 GB (24 GiB), Ultra 28.08 GB (32 GiB) | Qwen4-35B-A3B con cuantizaciones GGUF (recomendada: ISTA-DASLab IQ3_XXS "coding preset"); descarga total 33–37 GB |
| Tu hardware | **Compact está hecho a tu medida** (12 GiB) | Tintero dice explícitamente: "RTX 30/40/50 · 12–16 GB VRAM → Qwen4 con 32 GB de RAM" |

El modelo **Qwen4-35B-A3B** es un MoE nativamente multimodal: ~35B parámetros totales, ~3.8B activos por token, contexto hasta 1M. Por eso corre en 12 GB: solo una fracción de los pesos se activa por token, y el resto vive en RAM/disco.

## 1. ¿Hay que cambiar muchas cosas para usar el motor nuevo?

**No. La integración es solo "loguear otro proveedor".** Ambos motores exponen APIs **OpenAI-compatible** (Strata también Anthropic-compatible):

- **Tintero:** `http://127.0.0.1:8085/v1` (Chat Completions, Responses y Anthropic Messages — ver `docs/API.md` del repo). Modelos: `qwen4` o `inkling-2-mini`.
- **Strata:** corre `strata connect` y te muestra las instrucciones para tu herramienta (soportan Claude Code, Codex CLI, OpenCode, **pi.dev**, Hermes, etc.).

Lo "pesado" no es el cambio de proveedor, son dos cosas:

1. **Instalar el motor** (instalador de un clic / script de PowerShell).
2. **Descargar el modelo** (11.5 GB el pack Compact de Strata; 33–37 GB Tintero). Verificá espacio en disco antes.

Para Pi, el cambio real es agregar una entrada de proveedor OpenAI-compatible en `C:\Users\sebas\.gentle-shell\agent\models.json` apuntando a la URL base y API key dummy que pida cada motor. No hay que tocar el harness ni el código del proyecto.

## 2. Instalar Strata (PC1, Windows)

### Opción A — App de escritorio (la más simple)
1. Descargar `Strata-0.2.34-windows-x64-setup.exe` desde [Releases](https://github.com/Niko1221/Strata/releases/latest).
2. Instalar y abrir; en el primer arranque baja el motor para tu GPU (NVIDIA RTX 30).
3. Elegir modelo: **Qwen4-35B-A3B → pack Compact** (11.49 GB, hecho para 12 GiB).

### Opción B — Terminal (recomendada para benchmarking)
```powershell
irm -TimeoutSec 120 https://github.com/Niko1221/Strata/releases/latest/download/install.ps1 | iex
```
Abrir una **terminal nueva** después, y luego:
```powershell
strata launch
```
Seguir los prompts para descargar el modelo (elegir Qwen4 → Compact). Para ver cómo conectar herramientas (incluida Pi):
```powershell
strata connect
```

Requisitos: GPU NVIDIA RTX 20/30/40/50 soportada oficialmente; driver vigente (el tuyo, 616.92, está bien).

## 3. Instalar Tintero (PC1, Windows)

1. Descargar el ZIP de [GodGMN/tintero](https://github.com/GodGMN/tintero) (o una [Release](https://github.com/GodGMN/tintero/releases)), descomprimir y abrir la carpeta.
2. Requisitos: **Python 3.10+** y driver GPU compatible.
3. Doble clic en **`INSTALL-TINTERO-WEB.bat`**.
4. En el instalador, elegir **Qwen4** (no "Automatic", que prefiere Inkling). Verificar el tamaño de descarga (**33–37 GB**) y clic en Install.
5. **Open Tintero → Chat**: `http://127.0.0.1:8085/#chat`. Dejar el terminal abierto mientras se usa.
6. En Monitor (`http://127.0.0.1:8085/#monitor`) ves velocidad y memoria en vivo.

Para conectar clientes OpenAI-compatible: base URL `http://127.0.0.1:8085/v1`, modelo `qwen4`.

## 4. Optimización personalizada para tu hardware (RTX 3060 12 GB + 32 GB RAM)

### Strata
- **Pack Compact (11.49 GB)**: es el que corresponde a 12 GiB de VRAM. No pruebes Balanced/Ultra: están hechos para 24/32 GiB y en tu tarjeta irían con más offload a CPU (más lento).
- La RAM (32 GB) es tu recurso de offload: los expertos MoE que no entran en VRAM los calcula la CPU. **Cerrá todo lo que consuma RAM** antes de correr (ver punto 7: hoy tenés solo ~2.4 GB disponibles de 32 GB).
- Empezá con la config por defecto del launcher; recién después tocás opciones de contexto/batch.

### Tintero
- **Coding preset** (`docs/qwen4/README.md` → ISTA-DASLab GSQ-RCO IQ3_XXS on CUDA): es el preset medido en RTX 4070 12 GB con **190.6 tok/s** de media (incluye reasoning tokens). Es el punto de partida recomendado para tu 3060 (la 3060 es más lenta que la 4070 en memoria, esperá proporcionalmente menos).
- Hay presets por hardware en `docs/PRESETS.md` y settings en `docs/SETTINGS.md`; el benchmark de tu GPU se corre con `serve/doctor.py` (ver `docs/DOCTOR.md`).
- Ojo: el repositorio incluye `data/qwen4-draft/` (drafters para speculative decoding MTP/DFlash2) — es una optimización opcional de decode, para probar después de tener la baseline.

### Reglas comunes a ambos
- **Un modelo a la vez**: ambos corren "one model at a time" y tu VRAM es 12 GB; Strata y Tintero nunca corriendo simultáneos.
- Los motores hacen offload CPU↔GPU: el cuello de botella suele ser el PCIe + RAM. Cerrá navegador, juegos y cualquier cosa con VRAM antes de medir.
- Anotá siempre: contexto usado, temperatura, thinking on/off — cambian mucho el tok/s medido.

## 5. Versión optimizada de Qwen4 en Hugging Face (qué vale la pena probar)

Tu baseline actual es **Qwen3.5-35B en Q4** (vía Ollama en PC2). La pregunta: ¿hay alguna cuantización de Qwen4-35B-A3B que no pierda calidad frente a eso? **Sí, y está medida: ISTA-DASLab GSQ-RCO IQ3_XXS**.

### Recomendación principal: GSQ-RCO IQ3_XXS (3.25 bpw)

- **Recupera el 100.2% del promedio de tareas del modelo base BF16** en 5 benchmarks (AIME25 ×10 corridas, GPQA-Diamond, LiveCodeBench v6, Terminal-Bench 2.1, DeepSWE 1.1; reasoning `xhigh`). O sea: no solo no pierde, sino que está dentro del ruido del BF16 completo.
- Archivo de 15.54 GB (14.03 GB de pesos "on GPU" + 1.02 GB de embedding BF16) + tabla n-gram separada.
- **Strata soporta oficialmente estos GGUF** y es el proveedor recomendado en esa repo ("ISTA-DASLab first").
- Evidencia comunitaria en tarjetas de 12 GB: un usuario de RTX 4070 reportó **218 tok/s con IQ3_XXS + DFlash 2 y sin degradación de calidad** vs su baseline Q4 en una batería A/B de 16 prompts (prosa, código, JSON, contextos 8k/16k).

### Tabla comparativa de builds (números de la model card oficial)

| Build | bpw | Tamaño archivo | On GPU | Recuperación vs BF16 | Comentario |
|---|---:|---:|---:|---:|---|
| IQ2_S | 2.75 | 13.39 GB | 11.88 GB | 95.3% | el más chico |
| Q2_K_XL | 3.00 | 14.46 GB | 12.96 GB | 96.0% | |
| **IQ3_XXS** | **3.25** | **15.54 GB** | **14.03 GB** | **100.2%** | ← recomendado |
| IQ3_S | 3.50 | 16.61 GB | 15.11 GB | 98.4% | misma calidad que IQ3_XXS (ruido) |
| Q3_K | 3.50 | 16.61 GB | 15.11 GB | 99.8% | build escalar; ISTA lo recomienda por balance velocidad/calidad |
| Q3_K_XL | 4.00 | 18.77 GB | 17.27 GB | 99.6% | |
| Q4_K_S | 4.50 | 20.92 GB | 19.42 GB | 100.6% | el más preciso, el más pesado |

"On GPU" es lo que llama.cpp pondría en VRAM sin embedding; Strata hace offload híbrido a RAM, así que en tu máquina el criterio real es **pesos ≤ VRAM + RAM libre**.

### Otras opciones descartadas (y por qué)

- **Unsloth UD-Q4_K_XL**: 95.0% en GSM8K/MATH-500/CRUXEval-O/MMLU-Pro (mejor que IQ3_XXS en esos tests, que son distintos), pero 35.6 GB → en 12 GB VRAM + 32 GB RAM los expertos se leen del SSD (mucho más lento). Solo si priorizás precisión bruta y aceptás lentitud.
- **NVFP4 (NVIDIA oficial)**: requiere ~80 GB de RAM para todos los expertos y los tensor cores FP4 son de la serie RTX 50 (tu 3060 lo correría a precisión 8-bit). **No vale la pena en esta máquina**.
- **Pack Strata Compact (11.49 GB)**: la opción nativa de Strata para tarjetas de 12 GiB; buen baseline de velocidad, pero sin tabla de calidad publicada como la de GSQ-RCO. Sirve como primera corrida rápida.

### Opción B: Swift-Qwen4-35B-A3B GSQ-RCO IQ3_XXS (UkisAI)

**Existe una versión Swift derivada de Qwen4** (lanzada a mediados de diciembre de 2026), con cuantización GSQ-RCO propia. No es el mismo modelo cuantizado: es un **fine-tune de Qwen4-35B-A3B** entrenado para pensar con menos tokens.

- **54.2% menos tokens de thinking** (mediana en Terminal-Bench 2.1) y aun así **gana al base** en la mayoría de benchmarks (números reportados por el autor, 5 seeds): Terminal-Bench 2.1 **~77.1% vs 70.1%**, LiveCodeBench **72.2% vs 65.0%**, AIME 2026 **95.3% vs 94.0%**, DeepSWE v1.1 53.4% vs 52.2%, GPQA-Diamond 87.2% vs 87.1%. Única baja: MMLU-Pro 84.5% vs 84.9%.
- **Por qué te importa en tu máquina**: en hardware decode-limited como el tuyo, el tokens de thinking son tiempo real. Menos thinking = respuestas percibidas mucho más rápidas en tareas agénticas y de código, que es tu caso de uso.
- **La cuantización es la misma de ISTA**: 4 tiers (IQ3_S, IQ3_XXS, Q2_K_XL, IQ2_S) con los mismos tamaños (IQ3_XXS = 15.54 GB shard 1). Reutilizan la asignación por tensor de ISTA y **811 de 911 tensores son copia byte a byte de los archivos de ISTA** (solo difieren los 100 tensores de atención, que es donde vive el fine-tune). KLD vs Swift BF16: IQ3_XXS 0.145 (WikiText-2), IQ3_S 0.116. Licencia Apache 2.0.
- **Caveats**: resultados reportados por el maintenedor (sin evaluaciones independientes todavía), modelo muy nuevo (días), y fue entrenado/evaluado en `xhigh`; en `low` el GPQA queda levemente por debajo del base. La tabla n-gram sigue siendo obligatoria (misma: BF16 41 GB o Q8_0 21.76 GB).

Instalación (ruta documentada = llama.cpp; el menú de Strata lista Swift solo para Qwen3.8-Flash-Next, así que para Qwen4 probá primero `strata models import` y si no, llama-server):

```powershell
# Ruta rápida con llama.cpp (descarga shard 1 + tabla n-gram BF16 de 41 GB):
llama-server -hf ukisai/Swift-Qwen4-35B-A3B-GSQ-RCO-GGUF:IQ3_XXS --jinja -fa on -ngl 99 -c 32768 --reasoning-effort xhigh --port 8000

# Versión con disco más chico (solo shard 1 + tabla n-gram Q8_0 de 21.76 GB):
hf download ukisai/Swift-Qwen4-35B-A3B-GSQ-RCO-GGUF --include "*IQ3_XXS-00001-of-00002.gguf" "ngram/*Q8_0*" --local-dir .
llama-server -m Swift-Qwen4-35B-A3B-GSQ-RCO-IQ3_XXS-00001-of-00002.gguf --ple ngram/Qwen4-35B-A3B-ngram-Q8_0.gguf_file --jinja -fa on -ngl 99 -c 32768 --reasoning-effort xhigh --port 8000

# En Strata, probá importar la carpeta:
strata models import . --plan
```

**Mi sugerencia**: probá **los dos** (ISTA IQ3_XXS y Swift IQ3_XXS) con los mismos prompts. El de ISTA es el más probado; Swift debería sentirse más rápido en tareas agénticas por el thinking más corto, pero es demasiado nuevo para confiarse a ciegas.

### ¿Entra en tu hardware (RTX 3060 12 GB + 32 GB RAM)?

Sí, en **modo híbrido**: los ~14 GB de pesos no entran completos en la VRAM, pero sí entran holgados en la RAM de 32 GB (quedan ~18 GB para el SO), así que Strata mantiene los expertos en RAM y la atención en la GPU, **sin streams del SSD**. Ese es exactamente el modo para el que Strata está diseñado. Referencia de magnitud: Strata decodificó Qwen3.6 Q4_K_XL a **~60 tok/s en una RTX 3060 12 GB con la mayoría de expertos en CPU**; IQ3_XXS debería andar en ese rango o mejor (pesos más chicos = menos tráfico PCIe/RAM).

### Instalación en Strata (ruta recomendada)

1. **Vista previa sin descargar nada** (imprime el plan):
   ```powershell
   strata launch --plan
   ```
   En el menú: familia **Qwen4** → proveedor **ISTA-DASLab** → build **IQ3_XXS** (si el menú lo ofrece; el orden de proveedores ya recomienda ISTA primero).
2. **Ruta manual con el archivo chico** (si querés elegir la tabla n-gram para ahorrar disco):
   ```powershell
   pip install -U "huggingface_hub[cli]"
   hf download ISTA-DASLab/Qwen4-35B-A3B-GSQ-RCO-GGUF --include "*IQ3_XXS*.gguf" "ngram/*Q8_0*" --local-dir .
   strata models import . --plan
   ```
   - La **tabla n-gram es obligatoria** (es el segundo archivo del build): BF16 = 41 GB (con la que se midieron todos los números de calidad) o **Q8_0 = 21.76 GB** (no benchmarked, pero no cambia velocidad ni VRAM: se lee del SSD con un lookup por token). Para tu disco, la Q8_0 es la elección sensata.
3. **Correr y comparar**: usá los mismos prompts contra tu Qwen3.5 Q4 actual (Ollama PC2) y contra el pack Compact de Strata. Medí calidad percibida + tok/s.

### Datos finos que conviene saber

- **MTP / speculative decoding**: cada build incluye la capa MTP (0.49 GB) como draft; los archivos descargados antes del 2026-12-07 necesitan el parche `mtp-patch/patch_mtp.py`. En un H200 con IQ3_XXS, la aceptación de drafts fue 42–76% (0.9–1.5× de velocidad). En tu máquina, Strata mide solo si vale la pena.
- **Sampling recomendado por Unsloth para Qwen4**: modo thinking `temperature=1.0, top_p=0.95, top_k=20`; sin thinking `temperature=0.7, top_p=0.80, top_k=20`. `reasoning_effort`: `high` por defecto; `low` u `off` para corridas rápidas (ojo: en tareas agénticas, bajar el thinking puede subir el tiempo total).
- **Visión**: el proyector `mmproj-Qwen4-35B-A3B-BF16.gguf` (0.90 GB) habilita imágenes; en tarjetas <24 GB el reader corre en CPU (segundos por imagen, sin VRAM).

## 6. Metodología de comparación sugerida

1. **Baseline primero**: instalá un motor, dejalo correr con su config por defecto recomendada, y medí.
2. **Métricas**: prefill (tok/s con prompt largo), decode (tok/s), tiempo al primer token, pico de VRAM y de RAM.
3. **Prompts fijos**: usá los mismos prompts en los dos motores (uno de código, uno de prosa, uno largo ~4–8k tokens). Tintero trae corpus de bench en `data/bench-corpus/` (prompt_4k/8k/32k).
4. **Herramientas**: Tintero tiene su propio doctor/monitor; Strata tiene benchmarks de comunidad (`docs/COMMUNITY_BENCHMARKS.md`) y sus propios timings. Para medición externa y pareja, un script simple que haga streaming contra `/v1/chat/completions` de ambos y cuente tokens/segundo del lado del cliente.
5. **3 corridas por test, mediana** (así hacen los benchmarks comunitarios de Strata).
6. Referencia pública útil: en RTX 5090, Strata vs llama.cpp da prefills ~3100 tok/s (44k) vs 3520; en 3080 Ti 12 GB, Qwen4 en Strata llegó a ~95 tok/s con contexto 152k — tu 3060 va a estar entre medias.

## 7. Advertencias específicas de tu máquina (verificadas hoy)

- **RAM casi llena**: de 32 GB, solo ~2.4 GB disponibles ahora mismo. Con el offload de Strata/Tintero eso es insuficiente → cerrá aplicaciones antes de instalar/correr.
- **PC1 no tenía Ollama respondiendo** (según registros): no hay conflicto de puertos con 11434, pero verificá que nada más use el **8085** (Tintero) ni el puerto que asigne Strata.
- Descargas grandes: Compact 11.5 GB + Tintero 33–37 GB = ~48 GB de disco. Confirá espacio antes.
- El driver NVIDIA (616.92) es reciente y compatible con CUDA para ambos motores.

## 8. Integración en Pi (cuando ambos estén corriendo)

En `C:\Users\sebas\.gentle-shell\agent\models.json`, agregar un proveedor OpenAI-compatible por motor:

- **Tintero:** base URL `http://127.0.0.1:8085/v1`, modelo `qwen4`.
- **Strata:** usar la salida de `strata connect` (documenta pi.dev entre las herramientas soportadas) para obtener URL y formato exactos.

No hace falta tocar `run_dev.py`, el backend ni el agente: Pi solo necesita el endpoint. La API key es dummy salvo que el motor pida otra cosa.

## 9. Orden sugerido de trabajo

1. Liberar RAM y verificar disco (~50 GB libres; ~65 GB si sumás la tabla n-gram Q8_0 de la sección 5).
2. Instalar y medir **Strata** con **GSQ-RCO IQ3_XXS** (sección 5) — es la combinación calidad/velocidad recomendada; opcionalmente primero el pack Compact como corrida rápida de referencia, y probar también **Swift-Qwen4 IQ3_XXS** (sección 5, opción B) para comparar velocidad percibida en tareas agénticas.
3. Instalar y medir **Tintero** (Qwen4 + coding preset).
4. Correr la batería de prompts fijos en ambos (3 corridas, mediana) y comparar también contra tu Qwen3.5 Q4 actual para validar que la calidad percibida no baja.
5. Integrar el ganador en `models.json` y probarlo con Pi.
6. Recién después: optimizaciones finas (speculative decoding de Tintero/MTP en Strata, contexto/batch).

---

### Enlaces
- Strata: https://github.com/Niko1221/Strata · packs Qwen4: https://huggingface.co/strata-engine/Qwen4-35B-A3B-Strata
- Tintero: https://github.com/GodGMN/tintero · API: `docs/API.md` · presets: `docs/PRESETS.md` · doctor: `docs/DOCTOR.md`
- Modelo base: https://huggingface.co/Qwen/Qwen4-35B-A3B
- **GSQ-RCO (recomendado)**: https://huggingface.co/ISTA-DASLab/Qwen4-35B-A3B-GSQ-RCO-GGUF
- **Swift Qwen4 (opción B)**: https://huggingface.co/ukisai/Swift-Qwen4-35B-A3B · https://huggingface.co/ukisai/Swift-Qwen4-35B-A3B-GSQ-RCO-GGUF
- Unsloth GGUF: https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF · guía: https://unsloth.ai/docs/models/qwen4
- Packs Strata: https://huggingface.co/strata-engine/Qwen4-35B-A3B-Strata