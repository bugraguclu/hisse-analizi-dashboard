/**
 * Keeps panels from scrolling when all they would scroll is empty space.
 *
 * A fixed-height panel often ends up a few pixels shorter than its content:
 * a list's bottom padding, a trailing border, sub-pixel rounding. The browser
 * then shows a scrollbar and lets the panel move by that sliver, which reads
 * as broken. This watches every vertical scroller marked `.scrollbar-thin`
 * (the app's panel scrollers) or `[data-snug-scroll]`, and while nothing that
 * can be seen — text, icons, images, form controls — lies past its bottom
 * edge it marks the scroller `data-snug`, which turns its scrolling off
 * (globals.css). As soon as real content is cut off, scrolling comes back.
 */

const SCROLLER_SELECTOR = ".scrollbar-thin, [data-snug-scroll]";
const SNUG_ATTRIBUTE = "data-snug";
/** Content cut off by at most this much (px) is rounding, not content. */
const TOLERANCE = 1;
/** Past this overflow the content is real; skip the scan. */
const MAX_SNUG_OVERFLOW = 96;
const INK_TAGS = new Set(["svg", "img", "canvas", "video", "input", "textarea", "select", "button", "picture", "iframe"]);

function scrollsVertically(element: HTMLElement): boolean {
  const { overflowY } = getComputedStyle(element);
  return overflowY === "auto" || overflowY === "scroll" || element.hasAttribute(SNUG_ATTRIBUTE);
}

/** Whether anything visible sits below `limit` (viewport y, as if the scroller were at its top). */
function hasHiddenInk(scroller: HTMLElement, limit: number, shift: number): boolean {
  const range = document.createRange();
  const walker = document.createTreeWalker(scroller, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT, {
    acceptNode(node) {
      if (node.nodeType === Node.TEXT_NODE) {
        return (node as Text).data.trim() ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_REJECT;
      }
      const element = node as Element;
      const box = element.getBoundingClientRect();
      // Nothing rendered (display: contents, empty wrappers): look inside.
      if (box.width === 0 && box.height === 0) return NodeFilter.FILTER_SKIP;
      // Entirely above the edge: the whole subtree shows.
      if (box.bottom + shift <= limit + TOLERANCE) return NodeFilter.FILTER_REJECT;
      if (INK_TAGS.has(element.localName) || element.getAttribute("role") === "img") return NodeFilter.FILTER_ACCEPT;
      return NodeFilter.FILTER_SKIP;
    },
  });
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    if (node.nodeType === Node.TEXT_NODE) {
      range.selectNodeContents(node);
      for (const rect of range.getClientRects()) {
        if (rect.height > 0 && rect.bottom + shift > limit + TOLERANCE) return true;
      }
      continue;
    }
    const style = getComputedStyle(node as Element);
    if (style.visibility !== "hidden" && style.opacity !== "0") return true;
  }
  return false;
}

function update(scroller: HTMLElement): void {
  if (!scroller.isConnected || !scrollsVertically(scroller)) return;
  const overflow = scroller.scrollHeight - scroller.clientHeight;
  const snug = scroller.hasAttribute(SNUG_ATTRIBUTE);
  let fits = overflow <= TOLERANCE;
  if (!fits && overflow <= MAX_SNUG_OVERFLOW) {
    const top = scroller.getBoundingClientRect().top + scroller.clientTop;
    fits = !hasHiddenInk(scroller, top + scroller.clientHeight, scroller.scrollTop);
  }
  // Only a scroller that would move by a sliver is pinned; one that fits needs nothing.
  const pin = fits && overflow > 0;
  if (pin === snug) return;
  if (pin) {
    scroller.setAttribute(SNUG_ATTRIBUTE, "");
    scroller.scrollTop = 0;
  } else {
    scroller.removeAttribute(SNUG_ATTRIBUTE);
  }
}

/** Starts watching the page's scrollers; returns a function that stops it. */
export function installSnugScroll(root: HTMLElement = document.body): () => void {
  const tracked = new Set<HTMLElement>();
  const owner = new WeakMap<Element, HTMLElement>();
  const pending = new Set<HTMLElement>();
  let frame = 0;

  const flush = () => {
    frame = 0;
    const batch = [...pending];
    pending.clear();
    for (const scroller of batch) update(scroller);
  };
  const schedule = (scroller: HTMLElement) => {
    pending.add(scroller);
    if (!frame) frame = requestAnimationFrame(flush);
  };

  const resize = new ResizeObserver((entries) => {
    for (const entry of entries) {
      const scroller = owner.get(entry.target);
      if (scroller) schedule(scroller);
    }
  });

  const observeChildren = (scroller: HTMLElement) => {
    for (const child of scroller.children) {
      owner.set(child, scroller);
      resize.observe(child);
      // A panel body wraps its content in one element as tall as the body; its children are what grow.
      if (child.hasAttribute("data-panel-content")) {
        for (const grandchild of child.children) {
          owner.set(grandchild, scroller);
          resize.observe(grandchild);
        }
      }
    }
  };

  const track = (scroller: HTMLElement) => {
    if (tracked.has(scroller)) return;
    tracked.add(scroller);
    owner.set(scroller, scroller);
    resize.observe(scroller);
    observeChildren(scroller);
    schedule(scroller);
  };

  const scan = (node: Node) => {
    if (!(node instanceof HTMLElement)) return;
    if (node.matches(SCROLLER_SELECTOR)) track(node);
    for (const scroller of node.querySelectorAll<HTMLElement>(SCROLLER_SELECTOR)) track(scroller);
  };

  const forget = () => {
    for (const scroller of tracked) {
      if (scroller.isConnected) continue;
      tracked.delete(scroller);
      pending.delete(scroller);
      resize.unobserve(scroller);
      for (const child of scroller.querySelectorAll(":scope > *, :scope > [data-panel-content] > *")) resize.unobserve(child);
    }
  };

  const mutations = new MutationObserver((records) => {
    let removed = false;
    for (const record of records) {
      if (record.type === "attributes") {
        scan(record.target);
        continue;
      }
      for (const node of record.addedNodes) scan(node);
      if (record.removedNodes.length > 0) removed = true;
      // New rows inside a watched scroller: watch them and look again.
      const target = record.target instanceof HTMLElement ? record.target : null;
      const scroller = target && (tracked.has(target) ? target : owner.get(target));
      if (scroller) {
        observeChildren(scroller);
        schedule(scroller);
      }
    }
    if (removed) forget();
  });

  scan(root);
  mutations.observe(root, { childList: true, subtree: true, attributes: true, attributeFilter: ["class", "data-snug-scroll"] });

  return () => {
    mutations.disconnect();
    resize.disconnect();
    if (frame) cancelAnimationFrame(frame);
    for (const scroller of tracked) scroller.removeAttribute(SNUG_ATTRIBUTE);
    tracked.clear();
  };
}
