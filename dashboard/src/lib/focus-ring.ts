const NAVIGATION_KEYS = new Set([
  "ArrowUp",
  "ArrowDown",
  "ArrowLeft",
  "ArrowRight",
  "Home",
  "End",
  "PageUp",
  "PageDown",
]);

/** A widget may move the focus a frame or two after the key (menus, dialogs). */
const MOVE_WINDOW_MS = 150;

/** Space kept around a focused element, enough for its ring. */
const RING_ROOM_PX = 8;

function scrollsWithPage(target: HTMLElement): boolean {
  for (let element: HTMLElement | null = target; element; element = element.parentElement) {
    const { position, top } = getComputedStyle(element);
    // A sticky first column has no `top`: up and down it moves with its rows.
    if (position === "fixed" || (position === "sticky" && top !== "auto")) return false;
  }
  return true;
}

/**
 * The browser leaves a focused element where it is when only a part of it is cut off, and knows nothing
 * of the site header or a sticky column over it. Bring the whole element, ring included, into view (scroll-margin in globals.css).
 */
function revealWhole(target: HTMLElement) {
  if (document.activeElement !== target) return;
  const { width, height } = target.getBoundingClientRect();
  if (width > window.innerWidth || height > window.innerHeight / 2) return;
  target.scrollIntoView({ block: "nearest", inline: "nearest", behavior: "instant" });

  const header = document.querySelector<HTMLElement>(".motion-header");
  if (header && scrollsWithPage(target)) {
    const under = header.offsetHeight + RING_ROOM_PX - target.getBoundingClientRect().top;
    if (under > 0) window.scrollBy({ top: -under, behavior: "instant" });
  }

  const cell = target.closest("th, td");
  const lead = cell?.parentElement?.firstElementChild;
  if (!lead || lead === cell || getComputedStyle(lead).position !== "sticky") return;
  const covered = lead.getBoundingClientRect().right + RING_ROOM_PX - target.getBoundingClientRect().left;
  if (covered > 0) lead.closest('[role="region"]')?.scrollBy({ left: -covered, behavior: "instant" });
}

/**
 * Scope focus rings to keyboard navigation (`html[data-keyboard="true"]`).
 *
 * Tab turns it on. An arrow, Home, End or Page key does so only when it moves the focus (tabs, menus,
 * radio groups): the same keys scroll the page or move the caret, and a ring would then appear on
 * whatever was clicked last. pointerdown turns it off, so mouse clicks and focus handed back when a
 * dialog or menu closes never leave a ring behind.
 */
export function trackKeyboardNavigation(
  root: HTMLElement = document.documentElement,
): () => void {
  if (typeof window === "undefined" || typeof document === "undefined") {
    return () => {};
  }

  let movedAt = -Infinity;

  const onKeyDown = (event: KeyboardEvent) => {
    if (event.metaKey || event.ctrlKey) return;
    if (event.key === "Tab") root.dataset.keyboard = "true";
    // Safari reaches controls with Option+Tab; Option+arrows only move the text cursor.
    else if (NAVIGATION_KEYS.has(event.key) && !event.altKey) movedAt = event.timeStamp;
  };

  const onFocusIn = (event: FocusEvent) => {
    if (event.timeStamp - movedAt < MOVE_WINDOW_MS) root.dataset.keyboard = "true";
    // After the browser's own scroll, which follows this event.
    if (root.dataset.keyboard && event.target instanceof HTMLElement) {
      const target = event.target;
      requestAnimationFrame(() => revealWhole(target));
    }
  };

  const onPointerDown = () => {
    movedAt = -Infinity;
    delete root.dataset.keyboard;
  };

  window.addEventListener("keydown", onKeyDown, true);
  window.addEventListener("focusin", onFocusIn, true);
  window.addEventListener("pointerdown", onPointerDown, true);
  return () => {
    window.removeEventListener("keydown", onKeyDown, true);
    window.removeEventListener("focusin", onFocusIn, true);
    window.removeEventListener("pointerdown", onPointerDown, true);
    delete root.dataset.keyboard;
  };
}
