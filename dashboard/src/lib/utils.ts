import { clsx, type ClassValue } from "clsx"
import { extendTailwindMerge } from "tailwind-merge"

// The steps of the type scale (globals.css) that Tailwind does not ship: without this
// `text-ui` reads as a colour, and merging it with `text-foreground` drops one of them.
const twMerge = extendTailwindMerge({ extend: { theme: { text: ["2xs", "ui", "title"] } } })

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs))
}
