# Design system — OfficeFlow AI (data-agent frontend)

Sync read-only de fuentes del proyecto. Solo se registran valores encontrados en las fuentes; nada se inventa.

## Sources

- `frontend/src/index.css` — tokens `:root`: paleta oscura, radios, sombra, tipografía, ancho de sidebar.
- `frontend/src/App.css` — uso de componentes: radios observados, glow, keyframes de motion.
- Sin Tailwind (no está en `package.json`). Sin librería de componentes. Fuente: `Inter` con fallbacks de sistema.

## Colors

| Token | Value | Usage |
| --- | --- | --- |
| `--bg` | `#0e1116` | Fondo de la app |
| `--surface` | `#151a21` | Cards, paneles, drawers |
| `--surface-2` | `#1c232d` | Superficies elevadas, inputs |
| `--surface-3` | `#232c38` | Superficie elevada hover/activa |
| `--border` | `#2a3441` | Hairlines, divisores |
| `--text` | `#e7ebf0` | Texto primario |
| `--text-muted` | `#9aa6b4` | Texto secundario |
| `--text-faint` | `#677484` | Texto terciario / deshabilitado |
| `--accent` | `#22c55e` | Acción primaria, éxito, marca |
| `--accent-strong` | `#16a34a` | Accent hover/pressed |
| `--accent-soft` | `rgba(34, 197, 94, 0.14)` | Tinte de accent, glow |
| `--danger` | `#f87171` | Acción destructiva, error |
| `--danger-soft` | `rgba(248, 113, 113, 0.12)` | Tinte de danger |

Source: `frontend/src/index.css:3-19`.

## Typography

| Token | Value | Usage |
| --- | --- | --- |
| `font-family` | `Inter, system-ui, Arial, sans-serif` | Stack global (`:root`) |
| `font-synthesis` | `none` | Sin síntesis de pesos |
| `-webkit-font-smoothing` | `antialiased` | Render de texto |

Source: `frontend/src/index.css:21-27`. No hay escala tipográfica en las fuentes: los controles usan `font: inherit` (`index.css:30-38`) y los headingsheredan del navegador.

## Radius

| Token | Value | Usage |
| --- | --- | --- |
| `--radius` | `10px` | Botones, cards, items de lista |
| `--radius-lg` | `14px` | Drawers, paneles grandes |
| Radios observados | `5px, 6px, 7px, 8px, 12px, 20px, 50%` | Chips, badges, avatares, pills (App.css) |

Source: `frontend/src/index.css:14-15`; `frontend/src/App.css:42,65,87,122,171,223,272,322,402,623,672,755,1011`.

## Shadows

| Token | Value | Usage |
| --- | --- | --- |
| `--shadow` | `0 10px 30px rgba(0, 0, 0, 0.35)` | Drawers, paneles flotantes |
| Glow | `0 0 12px var(--accent-soft)` | Badge/brand activo |
| Inset bar | `inset 2px 0 0 var(--accent)` | Marker de item activo en listas |

Source: `frontend/src/index.css:16`; `frontend/src/App.css:44,233,316,870,1013`.

## Motion

| Item | Value | Usage |
| --- | --- | --- |
| `badge-pulse` | `1.6s ease-in-out infinite` | Badge de job en curso en el sidebar |
| `progress-spin` | `0.9s linear infinite` | Spinner de carga |

Source: `frontend/src/App.css:253-256,689-692`. No hay tokens de duración/easing más allá de estos; todo motion respeta `prefers-reduced-motion`.

## Spacing

No hay tokens de spacing en las fuentes. Se observan paddings/gaps de 5–20px en `App.css`; se adoptan los valores observados por componente, sin inventar una escala.

## Component rules

- **Botones**: `font: inherit`; radius `var(--radius)`; primario = fondo `--accent` con texto oscuro; destructivo = `--danger` / tinte `--danger-soft`; deshabilitado = `--text-faint`.
- **Cards/paneles**: fondo `--surface`, hairline `--border`, radius `--radius`/`--radius-lg`; superficies flotantes usan `--shadow`.
- **Inputs/textarea/select**: `font: inherit`; fondo `--surface-2`; borde `--border`; radius `--radius`; focus visible con `--accent`.
- **Badges**: circulares; pulso `badge-pulse` mientras hay job en curso.
- **Sidebar**: ancho `--sidebar-width: 280px`.
- **Estados de job**: en curso = accent + spinner/pulso; éxito = accent; error/rechazo = danger; reconciliación = muted (degradación honesta, sin fabricar estado).