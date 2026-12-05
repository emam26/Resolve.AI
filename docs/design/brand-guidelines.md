# ResolveAI visual identity

Version 1.1 · 4 Dec 2026 · Current product direction: **Slate & Indigo**.

This guide documents the theme and mark implemented by the React application. The authoritative theme tokens are in `frontend/src/product-refinement.css`; update this guide when those tokens intentionally change.

## Application theme

Use the existing CSS custom properties rather than introducing page-specific versions of the core palette.

| Token | Value | Use |
|---|---|---|
| `--canvas` | `#f5f6f8` | Main page background |
| `--surface` | `#ffffff` | Cards, panels and controls |
| `--surface-subtle` | `#f8f9fb` | Subtle panel and control backgrounds |
| `--surface-hover` | `#eef1f5` | Hover surface |
| `--nav` | `#e8ecf2` | Slate navigation surface |
| `--nav2` | `#dfe4fa` | Selected navigation surface |
| `--action` | `#4338ca` | Indigo primary action and focus |
| `--action-hover` | `#3730a3` | Primary-action hover |
| `--action-soft` | `#f0f1ff` | Soft indigo emphasis |
| `--ink` | `#1e293b` | Primary text |
| `--slate` | `#526173` | Secondary text |
| `--line` | `#d5dce5` | Borders and dividers |

Semantic status colors are separate from the brand action color: success `#166534` on `#dcfce7`, warning `#854d0e` on `#fef3c7`, danger `#991b1b` on `#fee2e2`, and information `#1e40af` on `#dbeafe`. Keep status meaning consistent and retain readable contrast.

Some legacy component selectors still refer to variables named `--teal`, `--tealDark`, `--mint` or `--mint2`. In the active theme these are compatibility aliases to indigo/slate values, not a direction to restore a teal palette. New or updated styles should use the semantic tokens above.

## Selected ResolveAI mark

The owner-selected mark is the transparent image already used by the application. Preserve its original navy, teal and violet colors; the Slate & Indigo interface theme does not recolor the logo.

| File | Current use |
|---|---|
| `frontend/public/branding/resolveai-mark.png` | Runtime mark used in the staff shell, login, customer chat and browser icon links |
| `docs/design/resolveai-mark.png` | Compact design/README export of the selected mark |

Both files depict the same selected mark at different export sizes. The runtime PNG has an alpha channel; the compact design PNG uses indexed transparency. Keep the image transparent, preserve its proportions, and do not add a white tile, redraw it, or substitute another logo without owner approval. The application controls its crop and display size through the existing brand-mark frame styles in `frontend/src/product-refinement.css`.

## Consistent use

- Apply the Slate & Indigo tokens across the staff console, support inbox, refunds, knowledge management, evaluation views and customer widget.
- Keep the active navigation state visibly distinct without changing the meaning of semantic status colors.
- Use the selected transparent mark as-is wherever the application currently renders it. The adjacent `ResolveAI` wordmark remains application text.
- Preserve responsive behavior and visible keyboard focus when changing colors or brand-mark layout.
- Treat older navy/teal mockups in `references/` and obsolete palette descriptions in historical milestone notes as historical context, not current implementation guidance.

## Verification

Check the rendered application at desktop and mobile widths after a visual change. Run the frontend typecheck and production build, and inspect `frontend/index.html` plus the `DesignShell` and login/chat components if changing logo references. Documentation must describe only assets and token values present in the current source.
