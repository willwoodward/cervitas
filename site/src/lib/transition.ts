import { flushSync } from 'react-dom'
import type { NavigateFunction } from 'react-router-dom'

/**
 * Page-to-page animation with the View Transitions API. Elements that share a
 * `view-transition-name` on both pages (like the council map) morph between their two
 * positions; everything else cross-fades. Browsers without the API just navigate.
 */
let arriving = false
export const arrivedByTransition = () => arriving

type VTDocument = Document & { startViewTransition?: (cb: () => Promise<void> | void) => { finished: Promise<void> } }

export function transitionTo(nav: NavigateFunction, to: string) {
  const readySelector = `[data-vt-ready="${CSS.escape(to)}"]`
  const doc = document as VTDocument
  if (!doc.startViewTransition || matchMedia('(prefers-reduced-motion: reduce)').matches) {
    nav(to)
    return
  }
  arriving = true
  const t = doc.startViewTransition(async () => {
    flushSync(() => nav(to))
    // Hold the old picture until the new page has drawn the shared element (lazy pages and
    // map shapes can take a moment), but never for long.
    const start = performance.now()
    while (!document.querySelector(readySelector) && performance.now() - start < 700) {
      await new Promise((r) => setTimeout(r, 16))
    }
    window.scrollTo(0, 0)
  })
  t.finished.finally(() => { arriving = false })
}

/** onClick for a <Link>: animate the navigation instead of jumping. */
export function transitionClick(nav: NavigateFunction, to: string) {
  return (e: React.MouseEvent) => {
    if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return
    e.preventDefault()
    transitionTo(nav, to)
  }
}
