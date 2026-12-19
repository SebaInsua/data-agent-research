# Research re-display

Volver a mostrar el resultado de investigaciones pasadas al abrir su conversación. Feature separada de `research-continuation` (ya cerrada).

## Specs

- **S1**: El usuario puede volver a ver el resultado de una investigación pasada. Pedido verbatim: «volver a ver investigaciones pasadas» / «Sí, implementalo». Contexto del bug: «hago click en la conversación donde había realizado la anterior investigación y no me aparece nada».
- **S2**: Backend expone un endpoint para listar los research jobs de una conversación (job_id + status + fecha), ordenados por fecha descendente.
- **S3**: El frontend, al seleccionar una conversación, recupera y muestra el resultado de su última investigación terminal reutilizando el display actual; el botón «Profundizar esta investigación» funciona sobre ella (ligando `previous_job_id`).

## Tasks

- **T1** (S2, backend, commit `eb5bdb6`): endpoint `GET /research-jobs?conversation_id=...` para listar research jobs por conversación (route + ownership check 404 `resource_not_found`) + 3 tests (`TestResearchJobListByConversation`) → **161 passed**.
- **T2** (S1, S3, frontend, commit `0e25014`): fetch de research jobs al seleccionar conversación (`restoreLatestResearch` en `selectConversation`, best-effort) + display del último resultado terminal reutilizando el polling/display existente.
- **T3** (verificación, sin commit): tests backend **161 passed** + `npm run build` **exit 0** + `npm run lint` **baseline 6 (5E+1W)** + e2e de re-display por HTTP **5/5 PASS** + confirmación en vivo del usuario.

## Log

- **L1**: «Acabo de entrar, hago click en la conversación donde había realizado la anterior investigación y no me aparece nada, revisa si es un problema de visibilidad o si no está pudiendo recuperar el contenido» → diagnóstico: brecha de recuperación (no de visibilidad); la investigación existe en la base pero no hay endpoint de listado ni el display depende de estado en memoria. Usuario eligió «Sí, implementalo».
- **L2**: «Bien eso esta solucionado, ya aparece la investigacion ahora» → confirmación en vivo de que el re-display funciona. Feature **cerrada**. Commits por slice en `feat/research-continuation`: T1 `eb5bdb6`, T2 `0e25014`. Slice boundary registrado: **20010 authored lines / 16 commits** desde `main` (lock files excluidos); delivery (push/PR) en pausa por decisión del usuario.
- **L3**: problema nuevo detectado al usar «Profundizar esta investigación» sobre el job restaurado → resultado con **0 evidencias** (`report_status: insufficient_evidence`, `evidence_count: 0`) aunque `continuation.prior_evidence_count = 86`. Diagnóstico por evidencia externa: **los motores de SearXNG están suspendidos** (`duckduckgo: timeout`, `google cse: too many requests`), no un bug de continuidad (la lógica de continuidad está correcta). Usuario eligió «Ambas»: ajustar SearXNG (más motores) + endurecer el agent (retry/backoff). Se trackea como feature separada (`search-robustness`).