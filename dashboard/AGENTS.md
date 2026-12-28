<!-- BEGIN:nextjs-agent-rules -->

## This is NOT the Next.js you know

This version has breaking changes — APIs, conventions, and file structure may all differ from your training data. Read the relevant guide in `node_modules/next/dist/docs/` (resolved from this file's directory; in monorepos the `next` package may not be visible from the repo root) before writing any code. Heed deprecation notices.

This block is written and re-added by `next dev` — verify at `node_modules/next/dist/server/lib/generate-agent-files.js`. Removing it from a diff only re-creates the uncommitted change; committing it with your work keeps the tree clean.

<!-- END:nextjs-agent-rules -->

## Design

Build from the shared parts; `src/components/ui/button-usage.test.ts` and `design-usage.test.ts` fail when a second version appears.

- Buttons: `ui/button.tsx` (its comment says which variant is for what). Whole cards that act as one button or link: `OPTION_CARD`, `CARD_LINK` in `ui/card.tsx`.
- Fields: `Input`, `Select`, `Textarea`, `Checkbox`, `SearchField` in `ui/input.tsx`. Focus shows on the border; the keyboard's ring lies over it.
- Cards: `card-surface` with `CardHeader`; small print is `CARD_NOTE`. Failed and empty content: `shared/ErrorState.tsx`.
- Popups: `popover-surface` through `ui/motion-surface.tsx`; an (i) explanation is `ui/info-popover.tsx`. Dialogs: `dialog-surface` with `dialog-backdrop`.
- A hairline stands between two items: not under a heading, not after the last row, not next to another line or a tinted band. A body that scrolls under a fixed title (card, panel, dialog) gets `scroll-edge`, which shows the line only while content passes under it. Lines that stay: between rows, under a table's column names, between two untitled sections of one card, above `CARD_NOTE` and pinned action bars, and the page frame (header, footer, tabs, filter bar). The iPhone app (`mobile/`) follows the same rule; `mobile/lib/hairlines.test.ts` checks its rows.
- A row under the pointer is `hover:bg-row-hover`.
- Focus: every element already has the ring (2px, `--ring`, 2px away; "The one focus ring" in `globals.css`), shown only for the keyboard. Write no outline classes; say only where it goes: `focus-inset` for rows, tabs and cells that a card or scroller would clip, `focus-host`, `focus-stretched`, `focus-over`, `focus-field` for the cases listed there. A box that scrolls by itself is `ui/scroll-region.tsx`. `e2e/focus.spec.ts` walks the pages with Tab.

## Motion

Use the tokens in `src/lib/motion.ts` for new motion and the shared motion preference for scripted movement. Prefer interruptible transform/opacity transitions. Press feedback starts on contact and activation occurs on release. Under reduced motion, apply spatial changes immediately and use opacity for feedback. Keep repeated data and list updates instant.
