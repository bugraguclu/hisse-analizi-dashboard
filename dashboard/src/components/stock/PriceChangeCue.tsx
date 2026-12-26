"use client";

import { useEffect, useRef } from "react";
import { prefersReducedMotion } from "@/hooks/use-motion-allowed";
import { TREND_COLOR } from "@/lib/format";
import { cubicBezier, motionCurve, motionDuration } from "@/lib/motion";
import { priceCueTone } from "./price-cue";

const TINT_OPACITY = 0.2;

/**
 * Faint up/down tint behind the headline price, fading out after a refresh changed it.
 * Only for that one figure: tables and strips update without a cue. Key it by ticker so
 * another stock starts fresh. The parent must be `relative isolate`.
 */
export function PriceChangeCue({ price }: { price: number }) {
  const tintRef = useRef<HTMLSpanElement>(null);
  const shownRef = useRef(price);

  useEffect(() => {
    const tone = priceCueTone(shownRef.current, price);
    shownRef.current = price;
    const tint = tintRef.current;
    if (!tone || !tint || prefersReducedMotion() || document.visibilityState !== "visible") return;
    tint.style.backgroundColor = TREND_COLOR[tone];
    const fade = tint.animate([{ opacity: TINT_OPACITY }, { opacity: 0 }], {
      duration: motionDuration.pulse,
      easing: cubicBezier(motionCurve.easeOut),
    });
    return () => fade.cancel();
  }, [price]);

  return <span ref={tintRef} aria-hidden="true" className="pointer-events-none absolute -inset-x-1.5 -inset-y-1 -z-10 rounded-md opacity-0" />;
}
