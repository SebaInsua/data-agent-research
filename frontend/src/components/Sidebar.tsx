import { useEffect, useState } from 'react'
import type { MouseEvent } from 'react'
import type { Conversation, Folder, TrashedConversation } from '../types'

interface MenuState {
  kind: 'conversation' | 'folder'
  id: string
  x: number
  y: number
}

export interface SidebarProps {
  conversations: Conversation[]
  folders: Folder[]
  trash: TrashedConversation[]
  activeConversationId: string | null
  badgeConversations: ReadonlySet<string>
  searchQuery: string
  trashOpen: boolean
  disabled: boolean
  onSearchChange(query: string): void
  onSelectConversation(id: string): void
  onNewConversation(): void
  onToggleTrash(): void
  onCreateFolder(name: string): void
  onRenameFolder(folderId: string, name: string): void
  onDeleteFolder(folderId: string): void
  onRenameConversation(id: string, title: string): void
  onMoveConversation(id: string, folderId: string | null): void
  onDeleteConversation(id: string): void
  onRestoreConversation(id: string): void
  onPermanentDeleteConversation(id: string): void
  onEmptyTrash(): void
  onLogout(): void
}

function formatDate(iso: string): string {
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return ''
  return date.toLocaleDateString('es-AR', { day: '2-digit', month: 'short' })
}

/**
 * Collapsible dark sidebar: brand, new-chat button, search filter, folder tree
 * with conversation context menus (rename / move / delete), trash view, logout.
 */
export function Sidebar(props: SidebarProps) {
  const { conversations, folders, trash, activeConversationId, badgeConversations, searchQuery, trashOpen, disabled } = props
  const [menu, setMenu] = useState<MenuState | null>(null)
  const [moveOpen, setMoveOpen] = useState(false)
  const [collapsedFolders, setCollapsedFolders] = useState<Set<string>>(new Set())

  useEffect(() => {
    if (!menu) return
    const close = () => setMenu(null)
    const onKey = (event: KeyboardEvent) => { if (event.key === 'Escape') setMenu(null) }
    document.addEventListener('click', close)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('click', close)
      document.removeEventListener('keydown', onKey)
    }
  }, [menu])

  function openMenu(kind: MenuState['kind'], id: string, event: MouseEvent) {
    event.preventDefault()
    event.stopPropagation()
    setMoveOpen(false)
    setMenu({
      kind,
      id,
      x: Math.min(event.clientX, Math.max(window.innerWidth - 220, 0)),
      y: Math.min(event.clientY, Math.max(window.innerHeight - 220, 0)),
    })
  }

  function toggleFolder(folderId: string) {
    setCollapsedFolders(previous => {
      const next = new Set(previous)
      if (next.has(folderId)) next.delete(folderId)
      else next.add(folderId)
      return next
    })
  }

  function handleCreateFolder() {
    const name = window.prompt('Nombre de la nueva carpeta:')
    if (name !== null) props.onCreateFolder(name)
  }

  function handleRenameFolder(folder: Folder) {
    setMenu(null)
    const next = window.prompt('Nuevo nombre de la carpeta:', folder.name)
    if (next !== null) props.onRenameFolder(folder.id, next)
  }

  function handleDeleteFolder(folder: Folder) {
    setMenu(null)
    if (!window.confirm(`Eliminar la carpeta "${folder.name}"? Sus conversaciones pasarán a "Sin carpeta" (no se eliminan).`)) return
    props.onDeleteFolder(folder.id)
  }

  function handleRenameConversation(conversation: Conversation) {
    setMenu(null)
    const next = window.prompt('Nuevo título de la conversación:', conversation.title)
    if (next !== null) props.onRenameConversation(conversation.id, next)
  }

  function handleMoveConversation(id: string, folderId: string | null) {
    setMenu(null)
    props.onMoveConversation(id, folderId)
  }

  function handleDeleteConversation(conversation: Conversation) {
    setMenu(null)
    if (!window.confirm(`Eliminar la conversación "${conversation.title}"? Se moverá a la papelera.`)) return
    props.onDeleteConversation(conversation.id)
  }

  function renderConversation(conversation: Conversation) {
    const isActive = activeConversationId === conversation.id
    return (
      <div
        key={conversation.id}
        className={`conversation-item ${isActive ? 'active' : ''}`}
        onClick={() => { if (!disabled) props.onSelectConversation(conversation.id) }}
        onContextMenu={event => openMenu('conversation', conversation.id, event)}
      >
        <span className="conversation-title" title={conversation.title}>
          {conversation.title}
          {badgeConversations.has(conversation.id) && (
            <span className="research-badge" title="Investigación en curso" aria-label="Investigación en curso" />
          )}
        </span>
        <span className="conversation-meta">
          {conversation.message_count} {conversation.message_count === 1 ? 'mensaje' : 'mensajes'} · {formatDate(conversation.updated_at)}
        </span>
        <button
          type="button"
          className="conversation-menu-button"
          aria-label={`Opciones de ${conversation.title}`}
          onClick={event => openMenu('conversation', conversation.id, event)}
        >
          ⋯
        </button>
      </div>
    )
  }

  const query = searchQuery.trim().toLowerCase()
  const filtered = query
    ? conversations.filter(conversation => conversation.title.toLowerCase().includes(query))
    : conversations
  const folderIds = new Set(folders.map(folder => folder.id))
  const uncategorized = filtered.filter(
    conversation => conversation.folder_id === null || !folderIds.has(conversation.folder_id),
  )

  const menuConversation = menu?.kind === 'conversation' ? conversations.find(item => item.id === menu.id) : undefined
  const menuFolder = menu?.kind === 'folder' ? folders.find(item => item.id === menu.id) : undefined

  return (
    <aside className="sidebar">
      <div className="sidebar-brand">
        <span className="brand-dot" aria-hidden="true" />
        <div>
          <h2>ResearchFlow AI</h2>
          <span>Asistente de investigación</span>
        </div>
      </div>

      <button type="button" className="new-chat-button" onClick={props.onNewConversation} disabled={disabled}>
        + Nueva conversación
      </button>

      {trashOpen ? (
        <div className="trash-panel">
          <div className="trash-header">
            <h4>Papelera</h4>
            {trash.length > 0 && (
              <button
                type="button"
                className="text-button danger-text"
                onClick={() => {
                  if (window.confirm('¿Vaciar la papelera? Las conversaciones desaparecerán de la lista y no volverán a verse en la app, pero sus datos de investigación se conservan.')) {
                    props.onEmptyTrash()
                  }
                }}
              >
                Vaciar papelera
              </button>
            )}
          </div>
          {trash.length === 0 ? (
            <p className="empty-note">No hay conversaciones eliminadas.</p>
          ) : (
            trash.map(item => (
              <div className="trash-item" key={item.id}>
                <span className="conversation-title" title={item.title}>{item.title}</span>
                <small className="conversation-meta">Eliminada el {formatDate(item.deleted_at)}</small>
                <div className="trash-actions">
                  <button type="button" onClick={() => props.onRestoreConversation(item.id)}>Restaurar</button>
                  <button
                    type="button"
                    className="danger-text"
                    onClick={() => {
                      if (window.confirm(`¿Eliminar "${item.title}"? Desaparecerá de la papelera y no volverá a verse en la app, pero sus datos de investigación se conservan.`)) {
                        props.onPermanentDeleteConversation(item.id)
                      }
                    }}
                  >
                    Eliminar
                  </button>
                </div>
              </div>
            ))
          )}
        </div>
      ) : (
        <div className="conversation-list">
          <div className="sidebar-search">
            <input
              type="search"
              value={searchQuery}
              placeholder="Buscar conversación…"
              aria-label="Buscar conversación por título"
              onChange={event => props.onSearchChange(event.target.value)}
            />
          </div>

          <div className="folder-toolbar">
            <h4>Carpetas</h4>
            <button type="button" className="icon-button folder-create" aria-label="Nueva carpeta" title="Nueva carpeta" onClick={handleCreateFolder}>
              +
            </button>
          </div>

          {conversations.length === 0 && <p className="empty-note">Todavía no hay conversaciones.</p>}
          {conversations.length > 0 && filtered.length === 0 && <p className="empty-note">Ninguna conversación coincide con la búsqueda.</p>}

          {folders.map(folder => {
            const items = filtered.filter(conversation => conversation.folder_id === folder.id)
            const collapsed = collapsedFolders.has(folder.id)
            return (
              <div className="folder-group" key={folder.id}>
                <div
                  className="folder-header"
                  onClick={() => toggleFolder(folder.id)}
                  onContextMenu={event => openMenu('folder', folder.id, event)}
                >
                  <span className="folder-chevron" aria-hidden="true">{collapsed ? '▸' : '▾'}</span>
                  <span className="folder-name" title={folder.name}>{folder.name}</span>
                  <span className="folder-count">{items.length}</span>
                  <button
                    type="button"
                    className="conversation-menu-button"
                    aria-label={`Opciones de la carpeta ${folder.name}`}
                    onClick={event => openMenu('folder', folder.id, event)}
                  >
                    ⋯
                  </button>
                </div>
                {!collapsed && <div className="folder-conversations">{items.map(renderConversation)}</div>}
              </div>
            )
          })}

          <div className="folder-group">
            <div className="folder-header static">
              <span className="folder-name">Sin carpeta</span>
              <span className="folder-count">{uncategorized.length}</span>
            </div>
            <div className="folder-conversations">{uncategorized.map(renderConversation)}</div>
          </div>
        </div>
      )}

      <div className="sidebar-footer">
        <button type="button" className={`trash-toggle ${trashOpen ? 'active' : ''}`} onClick={props.onToggleTrash}>
          Papelera
        </button>
        <button type="button" className="text-button" onClick={props.onLogout}>Cerrar sesión</button>
      </div>

      {menu && (
        <div className="context-backdrop" onClick={() => setMenu(null)}>
          <div
            className="context-menu"
            style={{ left: menu.x, top: menu.y }}
            onClick={event => event.stopPropagation()}
            onContextMenu={event => { event.preventDefault(); event.stopPropagation(); setMenu(null) }}
          >
            {menu.kind === 'folder' && menuFolder && (
              <>
                <button type="button" onClick={() => handleRenameFolder(menuFolder)}>Renombrar</button>
                <button type="button" className="danger-text" onClick={() => handleDeleteFolder(menuFolder)}>Eliminar carpeta</button>
              </>
            )}
            {menu.kind === 'conversation' && menuConversation && (
              <>
                <button type="button" onClick={() => handleRenameConversation(menuConversation)}>Renombrar</button>
                <button type="button" onClick={() => setMoveOpen(previous => !previous)}>Mover a…</button>
                {moveOpen && (
                  <>
                    {folders.map(folder => (
                      <button
                        type="button"
                        className="menu-subitem"
                        key={folder.id}
                        onClick={() => handleMoveConversation(menuConversation.id, folder.id)}
                      >
                        ↳ {folder.name}
                      </button>
                    ))}
                    <button type="button" className="menu-subitem" onClick={() => handleMoveConversation(menuConversation.id, null)}>
                      ↳ Sin carpeta
                    </button>
                  </>
                )}
                <button type="button" className="danger-text" onClick={() => handleDeleteConversation(menuConversation)}>Eliminar</button>
              </>
            )}
          </div>
        </div>
      )}
    </aside>
  )
}
