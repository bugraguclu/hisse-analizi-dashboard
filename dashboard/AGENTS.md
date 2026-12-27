<!-- BEGIN:nextjs-agent-rules -->

## This is NOT the Next.js you know

This version has breaking changes — APIs, conventions, and file structure may all differ from your training data. Read the relevant guide in `node_modules/next/dist/docs/` (resolved from this file's directory; in monorepos the `next` package may not be visible from the repo root) before writing any code. Heed deprecation notices.

This block is written and re-added by `next dev` — verify at `node_modules/next/dist/server/lib/generate-agent-files.js`. Removing it from a diff only re-creates the uncommitted change; committing it with your work keeps the tree clean.

<!-- END:nextjs-agent-rules -->

## Design

Build from the shared parts; `src/components/ui/button-usage.test.ts` and `design-usage.test.ts` fail when a second version appears.

- Buttons: `ui/button.tsx` (its comment says which variant is for what). Whole cards that act as one button or link: `OPTION_CARD`, `CARD_LINK` in `ui/card.tsx`.
- Fields: `Input`, `Select`, `Textarea`, `SearchField` in `ui/input.tsx`. Focus shows on the border.
- Cards: `card-surface` with `CardHeader`; small print is `CARD_NOTE`. Failed and empty content: `shared/ErrorState.tsx`.
- Popups: `popover-surface` through `ui/motion-surface.tsx`; an (i) explanation is `ui/info-popover.tsx`. Dialogs: `dialog-surface` with `dialog-backdrop`.
- A row under the pointer is `hover:bg-row-hover`; the focus ring is `FOCUS_RING`, or `FOCUS_RING_INSET` where a scroller would clip it.

## Motion

Use the tokens in `src/lib/motion.ts` for new motion and the shared motion preference for scripted movement. Prefer interruptible transform/opacity transitions. Press feedback starts on contact and activation occurs on release. Under reduced motion, apply spatial changes immediately and use opacity for feedback. Keep repeated data and list updates instant.
