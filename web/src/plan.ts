import type { FloorPlan, Point, Violation } from './types'

export interface Bounds {
  minX: number
  minY: number
  maxX: number
  maxY: number
}

export function planBounds(plan: FloorPlan): Bounds {
  const pts: Point[] = [
    ...plan.rooms.flatMap((r) => r.polygon),
    ...plan.corridors.flatMap((c) => c.polygon),
    ...plan.exits.map((e) => e.position),
  ]
  if (!pts.length) return { minX: 0, minY: 0, maxX: 10, maxY: 10 }
  return {
    minX: Math.min(...pts.map((p) => p[0])),
    minY: Math.min(...pts.map((p) => p[1])),
    maxX: Math.max(...pts.map((p) => p[0])),
    maxY: Math.max(...pts.map((p) => p[1])),
  }
}

export function centroid(polygon: Point[]): Point {
  const n = polygon.length || 1
  return [polygon.reduce((s, p) => s + p[0], 0) / n, polygon.reduce((s, p) => s + p[1], 0) / n]
}

export const toPath = (polygon: Point[]) =>
  polygon.map((p, i) => `${i ? 'L' : 'M'}${p[0]} ${p[1]}`).join(' ') + ' Z'

const ID_RE = /\b([RCDE]\d+)\b/g

/** Space ids (rooms/corridors) a finding refers to, e.g. "D4 (R4 ↔ C2)" → ["R4", "C2"]. */
export function locationSpaces(plan: FloorPlan, location: string): string[] {
  const ids = [...location.matchAll(ID_RE)].map((m) => m[1])
  const spaces = ids.filter((id) => plan.rooms.some((r) => r.id === id) || plan.corridors.some((c) => c.id === id))
  if (spaces.length) return spaces
  for (const id of ids) {
    const door = plan.doors.find((d) => d.id === id)
    if (door) return door.connects
    const exit = plan.exits.find((e) => e.id === id)
    if (exit) return [exit.room_id]
  }
  return []
}

/** Where to draw a finding's marker. Doors and exits win over the spaces they sit in. */
export function locationPoint(plan: FloorPlan, location: string): Point | null {
  const ids = [...location.matchAll(ID_RE)].map((m) => m[1])
  for (const id of ids) {
    const door = plan.doors.find((d) => d.id === id)
    if (door) return door.position
    const exit = plan.exits.find((e) => e.id === id)
    if (exit) return exit.position
  }
  for (const id of ids) {
    const space = plan.rooms.find((r) => r.id === id) ?? plan.corridors.find((c) => c.id === id)
    if (space?.polygon.length) return centroid(space.polygon)
  }
  return null
}

/** Orientation of a door: along the polygon edge it sits on. */
export function doorAngle(plan: FloorPlan, door: { position: Point; connects: string[] }): number {
  const polys = door.connects
    .map((id) => plan.rooms.find((r) => r.id === id)?.polygon ?? plan.corridors.find((c) => c.id === id)?.polygon)
    .filter(Boolean) as Point[][]
  let best = { d: Infinity, angle: 0 }
  for (const poly of polys) {
    for (let i = 0; i < poly.length; i++) {
      const a = poly[i]
      const b = poly[(i + 1) % poly.length]
      const dx = b[0] - a[0]
      const dy = b[1] - a[1]
      const len2 = dx * dx + dy * dy || 1
      const t = Math.max(0, Math.min(1, ((door.position[0] - a[0]) * dx + (door.position[1] - a[1]) * dy) / len2))
      const px = a[0] + t * dx - door.position[0]
      const py = a[1] + t * dy - door.position[1]
      const d = px * px + py * py
      if (d < best.d) best = { d, angle: Math.atan2(dy, dx) }
    }
  }
  return (best.angle * 180) / Math.PI
}

/** The area a finding is about: its door or exit opening, its rooms/corridors, or the whole plan
 *  for building-wide findings. Null when it names spaces that have no outline to draw. */
export function findingArea(plan: FloorPlan, v: Violation, opening: number): Bounds | null {
  const ids = [...v.location.matchAll(ID_RE)].map((m) => m[1])
  for (const id of ids) {
    const o = plan.doors.find((d) => d.id === id) ?? plan.exits.find((e) => e.id === id)
    if (o) {
      const h = opening / 2
      return { minX: o.position[0] - h, minY: o.position[1] - h, maxX: o.position[0] + h, maxY: o.position[1] + h }
    }
  }
  const polys = locationSpaces(plan, v.location)
    .map((id) => plan.rooms.find((r) => r.id === id)?.polygon ?? plan.corridors.find((c) => c.id === id)?.polygon)
    .filter((p): p is Point[] => !!p && p.length >= 3)
  if (!polys.length) return locationSpaces(plan, v.location).length || ids.length ? null : planBounds(plan)
  const pts = polys.flat()
  return {
    minX: Math.min(...pts.map((p) => p[0])),
    minY: Math.min(...pts.map((p) => p[1])),
    maxX: Math.max(...pts.map((p) => p[0])),
    maxY: Math.max(...pts.map((p) => p[1])),
  }
}

/** A revision cloud: scalloped arcs around a rectangle, drawn clockwise so they bulge outwards. */
export function cloudPath(b: Bounds, scallop: number): string {
  const w = b.maxX - b.minX
  const h = b.maxY - b.minY
  const nx = Math.max(2, Math.round(w / scallop))
  const ny = Math.max(2, Math.round(h / scallop))
  const sx = w / nx
  const sy = h / ny
  const arc = (dx: number, dy: number) => {
    const r = (Math.hypot(dx, dy) / 2) * 1.1
    return `a${r} ${r} 0 0 1 ${dx} ${dy}`
  }
  return [
    `M${b.minX} ${b.minY}`,
    ...Array.from({ length: nx }, () => arc(sx, 0)),
    ...Array.from({ length: ny }, () => arc(0, sy)),
    ...Array.from({ length: nx }, () => arc(-sx, 0)),
    ...Array.from({ length: ny }, () => arc(0, -sy)),
    'Z',
  ].join(' ')
}

/** On-screen drawing scale as 1 : N, from CSS pixels per plan metre (1 CSS px = 1/96 in = 0.2646 mm). */
export function screenScale(pxPerMetre: number): number {
  return Math.round(1000 / (pxPerMetre * (25.4 / 96)))
}

export function floorLabel(floor: number | undefined): string {
  if (floor === undefined || floor === null) return 'Not given'
  if (floor === 0) return 'Ground floor'
  return floor > 0 ? `Floor ${floor}` : `Basement ${-floor}`
}

/** dd.mm.yyyy in local time, the format used on Romanian drawings. */
export function sheetDate(iso: string | undefined): string {
  const d = new Date(iso ?? '')
  if (Number.isNaN(d.getTime())) return '–'
  const p = (n: number) => String(n).padStart(2, '0')
  return `${p(d.getDate())}.${p(d.getMonth() + 1)}.${d.getFullYear()}`
}

export const SEVERITY_ORDER = ['critical', 'major', 'minor', 'info'] as const

export function severityOf(v: Violation): (typeof SEVERITY_ORDER)[number] {
  const s = String(v.severity).toLowerCase()
  return (SEVERITY_ORDER as readonly string[]).includes(s) ? (s as (typeof SEVERITY_ORDER)[number]) : 'info'
}

export function worstSeverity(vs: Violation[]) {
  for (const s of SEVERITY_ORDER) if (vs.some((v) => severityOf(v) === s)) return s
  return null
}
