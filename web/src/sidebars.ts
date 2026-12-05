import { useEffect, useState } from 'react'
import { readSetting, saveSetting } from './storage'

// Side bar widths in px. The agent list folds to an icon strip, then closes;
// the run panel resizes, then closes. Widths are remembered between visits.
export const RAIL = { compact: 60, min: 200, max: 380 }
export const PANEL = { min: 360, max: 720 }

const defaults = () => {
  const roomy = typeof window === 'undefined' || window.innerWidth > 1280
  const rail = roomy ? 252 : 220
  const panel = roomy ? 452 : 400
  return { rail, railLast: rail, panel, panelLast: panel }
}

type Widths = ReturnType<typeof defaults>

/** Where a dragged agent-list width settles: full width, icon strip, or closed. */
export function snapRail(w: number): number {
  if (w < RAIL.compact / 2) return 0
  if (w < (RAIL.compact + RAIL.min) / 2) return RAIL.compact
  return Math.round(Math.min(RAIL.max, Math.max(RAIL.min, w)))
}

/** Where a dragged run-panel width settles: its own range, or closed. */
export function snapPanel(w: number): number {
  if (w < PANEL.min / 2) return 0
  return Math.round(Math.min(PANEL.max, Math.max(PANEL.min, w)))
}

/** One keyboard step on a separator: through closed, icon strip and full width in order. */
export function nudgeRail(w: number, grow: boolean, step: number): number {
  if (grow) return w === 0 ? RAIL.compact : w === RAIL.compact ? RAIL.min : Math.min(RAIL.max, w + step)
  return w <= RAIL.compact ? 0 : w <= RAIL.min ? RAIL.compact : Math.max(RAIL.min, w - step)
}

export function nudgePanel(w: number, grow: boolean, step: number): number {
  if (grow) return w === 0 ? PANEL.min : Math.min(PANEL.max, w + step)
  return w <= PANEL.min ? 0 : Math.max(PANEL.min, w - step)
}

function load(): Widths {
  const base = defaults()
  try {
    const saved = JSON.parse(readSetting('aa-sidebars') ?? '{}')
    const num = (v: unknown, fallback: number) => (typeof v === 'number' && Number.isFinite(v) ? v : fallback)
    return {
      rail: snapRail(num(saved.rail, base.rail)),
      railLast: snapRail(num(saved.railLast, base.railLast)) || base.rail,
      panel: snapPanel(num(saved.panel, base.panel)),
      panelLast: snapPanel(num(saved.panelLast, base.panelLast)) || base.panel,
    }
  } catch {
    return base
  }
}

export function useSidebars() {
  const [w, setW] = useState<Widths>(load)
  useEffect(() => saveSetting('aa-sidebars', JSON.stringify(w)), [w])
  return {
    rail: w.rail,
    panel: w.panel,
    setRail: (rail: number) => setW((x) => ({ ...x, rail, railLast: rail > 0 ? rail : x.railLast })),
    setPanel: (panel: number) => setW((x) => ({ ...x, panel, panelLast: panel > 0 ? panel : x.panelLast })),
    // The toggles close a side bar fully, and reopen it at the width it had (full or icon strip).
    toggleRail: () => setW((x) => ({ ...x, rail: x.rail > 0 ? 0 : x.railLast })),
    togglePanel: () => setW((x) => ({ ...x, panel: x.panel > 0 ? 0 : x.panelLast })),
  }
}

/** True while the window is narrow enough for the stacked (single column) layout. */
export function useStacked(): boolean {
  const query = '(max-width: 1024px)'
  const [stacked, setStacked] = useState(() => window.matchMedia(query).matches)
  useEffect(() => {
    const mq = window.matchMedia(query)
    const on = () => setStacked(mq.matches)
    mq.addEventListener('change', on)
    return () => mq.removeEventListener('change', on)
  }, [])
  return stacked
}
