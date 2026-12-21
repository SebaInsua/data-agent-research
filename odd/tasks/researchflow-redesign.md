# ResearchFlow AI Frontend Redesign + Conversation Lifecycle

Full frontend redesign (dark minimalist direction) plus conversation folders, rename, soft-delete with trash/restore, and approved extras. Backend gains folders + conversation lifecycle endpoints; frontend is rebuilt on the frozen contract below.

## Specs

S1: "rediseña por completo, busca un diseño mas actualizado" — approved direction (user selection): dark modern minimalist. Collapsible dark sidebar with folders, single green accent, clean typography, centered chat, research form moved to a separate panel/drawer, responsive. Fix the existing bug where `.conversation-list` styles live inside the `@media (max-width:650px)` block.

S2: "ordenar por carpeta/proyecto las conversaciones y poder cambiarle el nombre tanto a la conversacion como a la carpeta" — folders group conversations; both folder and conversation titles are renameable.

S3: "poder eliminar la conversacion, implementa una papelera donde vayan las conversaciones eliminadas con la opcion de renovar esa conversacion a la carpeta en donde estaba" — delete is a soft delete (deleted_at); trash view lists deleted conversations; restore returns the conversation to its original folder (folder_id preserved through the soft delete). Manual purge policy (user selection): nothing is auto-purged; permanent delete and empty-trash are explicit user actions with confirmation.

S4: "hace un analisis tambien de que otras cosas pueden faltar y decimelas para ver si apruebo o no" — analysis delivered; approved extras recorded in L2.

S5: "Si tambien agrega que hay que cambiar el nombre de office flow que esta en el front, deberia aparecer ResearchFlow AI" — every user-facing "OfficeFlow AI" string becomes "ResearchFlow AI" (login screen, sidebar brand, assistant role labels, document title).

S6 (approved extras, user selections in L2): conversation search/filter by title in the sidebar; markdown rendering of assistant messages (add `marked` dependency); export current conversation to a .md download; automatic conversation title from the first chat instruction (~60 chars, only when the title is still the default); sidebar badge for conversations with an active research job; "Move to folder" action on each conversation; per-conversation last-activity date and message count.

### Frozen API contract (backend → frontend)

Folders:
- `GET /folders` → `[{id, name, created_at, updated_at}]`
- `POST /folders {name}` → 201 created folder
- `PATCH /folders/{id} {name}` → updated folder
- `DELETE /folders/{id}` → 204; its conversations become uncategorized (`folder_id` NULL, FK ON DELETE SET NULL)

Conversations (all user-scoped, auth required):
- `GET /conversations` → non-deleted only; each item `{id, title, folder_id, created_at, updated_at, message_count}`
- `PATCH /conversations/{id} {title?, folder_id?}` → updated conversation (`folder_id: null` = uncategorized)
- `DELETE /conversations/{id}` → soft delete (`deleted_at = NOW()`), 204
- `GET /conversations/trash` → deleted conversations, same shape plus `deleted_at`
- `POST /conversations/{id}/restore` → `deleted_at = NULL`, 200
- `DELETE /conversations/{id}/permanent` → hard delete incl. messages; resolve dependent jobs/research rows so the FKs allow it, 204
- `POST /conversations/trash/empty` → permanent-delete all deleted conversations, 204

Schema (additive, startup SQL like existing repositories; PostgreSQL):
- new `folders` table `(id UUID PK, user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE, name VARCHAR(255) NOT NULL, created_at, updated_at)`
- `conversations` gains `folder_id UUID REFERENCES folders(id) ON DELETE SET NULL` and `deleted_at TIMESTAMPTZ NULL` via `ADD COLUMN IF NOT EXISTS`

Auto-title (S6): when a chat job is created for a conversation whose title is empty or the default placeholder, the backend sets the title to the first ~60 characters of the instruction.

## Tasks

| ID | Linked Spec | Route | Commit |
|----|-------------|-------|--------|
| T1 | S2 | worker-backend | 07930f7 |
| T2 | S2, S3, S6 | worker-backend | 07930f7 |
| T3 | S1, S2, S5, S6 | worker-frontend | 2ca4856 |
| T4 | S1, S6 | worker-frontend | 2ca4856 |
| T5 | all | inline (parent) | 2ca4856 |

T1: folders schema + CRUD API + tests. T2: conversation rename/move/soft-delete/trash/restore/permanent/empty + message_count + auto-title + tests. T3: frontend redesign shell — sidebar with folder tree, search, context menu (rename/move/delete), trash view, branding, research drawer. T4: chat area — markdown rendering, export, job badge, meta info, responsive polish. T5: verification (backend pytest, frontend tsc build + eslint) and docs touch-up.

## Log

L1: "Buenas, necesito que mejoremos el front, rediseña por completo, busca un diseño mas actualizado y analiza que botones/funciones le hace falta teniendo en cuenta que es solo para que lo use yo, algo que creo que habria que agregar son 2 cosas, ordenar por carpeta/proyecto las conversaciones y poder cambiarle el nombre tanto a la conversacion como a la carpeta, y tambien poder eliminar la conversacion, implementa una papelera donde vayan las conversaciones eliminadas con la opcion de renovar esa conversacion a la carpeta en donde estaba, ademas hace un analisis tambien de que otras cosas pueden faltar y decimelas para ver si apruebo o no." + "Si tambien agrega que hay que cambiar el nombre de office flow que esta en el front, deberia aparecer ResearchFlow AI"

L5 (verification + native review, RDD on): Parent-observed verification: backend 276 passed; frontend build exit 0 + lint exit 0. Independent verifier (gentle-ai-verify, task mxwk34ge-4-gyz9): verdict per S# all covered (S1 structural, S2, S3, S5, S6 + frozen contract), behavior preservation confirmed vs baseline App.tsx, markdown safety probe 13/14 (1 over-strict expectation), 3 advisory findings (dist regeneration self-caused, code-span double-escape cosmetic, api.ts minLength message deviation intentional). Native review of frontend candidate 2ca4856 (base 07930f7, committed-only, untracked excluded): lineage review-0feea319bc48b56a, outcome closed, native-approved-acknowledgement, authority burned; 3 reviewer runs (risk/resilience/reliability, gpt-6-luna); 6 advisory findings non-blocking (R3-001..R3-005, R4-001), no correction opened. Backend candidate 07930f7 assessed medium / under_budget / review not due. Feature COMPLETE; delivery (push/merge) remains a user decision.

L4 (frontend worker handoff + parent verification): T3-T4 completed, committed 2ca4856. Parent-observed verification: backend `python -m pytest tests` → 276 passed in 2.65s; frontend `npm run build` → exit 0 (26 modules, dist emitted) and `npm run lint` → exit 0 clean. Worker notes flagged: localStorage key `officeflow_token` intentionally kept for session continuity; research badge is client-tracked (no global research-jobs list endpoint); `window.prompt/confirm` used for rename/delete flows (upgradeable to custom modals); old footer "Comenzar tarea" button removed (it only set an error message). Review focus: App.tsx polling/badge effects, markdown.ts escape-first strategy, Sidebar context-menu behavior, 900px off-canvas breakpoint.

L3 (backend worker handoff): T1-T2 completed, committed 07930f7 (14 files, +1666/-13 incl. 52 fake-pool tests). Full backend suite 276 passed (baseline 224). Review focus flagged by worker: permanent-delete transaction ordering with to_regclass guards, /trash route ordering before /{id}, create_folders_table before create_tables (FK), PATCH folder_id explicit-null vs absent semantics. Slice note: this commit is 1666 lines (schema+CRUD+lifecycle+tests as one cohesive unit); branch-wide metric (30060 lines/64 commits vs main) is pre-existing history from feat/niche-discovery, not this feature's authored work.

L2 (user decisions via questionnaire): visual direction = "Dark moderno minimalista"; extras approved = búsqueda/filtro, markdown en mensajes, exportar a Markdown, título automático, badge de investigación en curso, mover conversación a otra carpeta, contador y fecha por conversación; NOT approved = tema claro/oscuro con toggle; trash policy = "Borrado manual". Folder-delete policy (agent decision, documented): deleting a folder un-files its conversations (they move to "Sin carpeta"), never deletes them.