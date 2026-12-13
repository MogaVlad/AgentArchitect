import { ChevronDown, ChevronUp, Maximize, Minus, Plus } from 'lucide-react'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  centroid,
  cloudPath,
  doorAngle,
  findingArea,
  floorLabel,
  locationPoint,
  locationSpaces,
  planBounds,
  screenScale,
  severityOf,
  sheetDate,
  toPath,
  worstSeverity,
} from '../plan'
import type { CheckedBy, FloorPlan, Violation } from '../types'
import { BUILDING_USES, formatNumber, ruleName, withUnit } from '../wording'
import { shapePath } from '../severity'
import { SeverityIcon } from './SeverityShape'
import { readSetting, saveSetting } from '../storage'

interface Props {
  plan: FloorPlan
  distances: Record<string, number | null>
  violations: Violation[]
  checked: CheckedBy | null
  /** A line shown at the top of the sheet, e.g. "Preview … not saved yet". */
  notice?: string
  selectedId: string | null
  selectedSpace: string | null
  onSelectFinding: (id: string) => void
  onSelectSpace: (spaceId: string) => void
}

interface View {
  x: number
  y: number
  w: number
  h: number
}

type Hover =
  | { kind: 'space'; id: string; px: number; py: number }
  | { kind: 'finding'; v: Violation; px: number; py: number }
  | null

/** Largest "round" length (1, 2, 5, 10, 20, 50 m …) that fits in `max` metres. */
function niceLength(max: number): number {
  let best = 1
  for (const base of [1, 2, 5]) {
    for (let p = 1; p <= 1000; p *= 10) if (base * p <= max) best = Math.max(best, base * p)
  }
  return best
}

export default function PlanView({
  plan,
  distances,
  violations,
  checked,
  notice,
  selectedId,
  selectedSpace,
  onSelectFinding,
  onSelectSpace,
}: Props) {
  const svgRef = useRef<SVGSVGElement>(null)
  const wrapRef = useRef<HTMLDivElement>(null)
  // Size of the drawing on screen, for the live scale in the title block.
  const [box, setBox] = useState({ w: 0, h: 0 })
  useEffect(() => {
    const svg = svgRef.current
    if (!svg) return
    const ro = new ResizeObserver(([entry]) => setBox({ w: entry.contentRect.width, h: entry.contentRect.height }))
    ro.observe(svg)
    return () => ro.disconnect()
  }, [])
  type Layers = Record<'labels' | 'occupancy' | 'distances' | 'findings', boolean>
  // Which layers are shown; remembered between visits.
  const [layers, setLayers] = useState<Layers>(() => {
    const base = { labels: true, occupancy: true, distances: true, findings: true }
    try {
      const saved = JSON.parse(readSetting('aa-layers') ?? '{}')
      return Object.fromEntries(Object.keys(base).map((k) => [k, saved[k] ?? base[k as keyof Layers]])) as Layers
    } catch {
      return base
    }
  })
  useEffect(() => saveSetting('aa-layers', JSON.stringify(layers)), [layers])
  // The title block can shrink to one line; remembered between visits.
  const [tbCollapsed, setTbCollapsed] = useState(() => readSetting('aa-title-block') === 'collapsed')
  useEffect(() => saveSetting('aa-title-block', tbCollapsed ? 'collapsed' : 'full'), [tbCollapsed])
  const [hover, setHover] = useState<Hover>(null)
  const [dragging, setDragging] = useState(false)
  const drag = useRef<{ x: number; y: number; moved: boolean } | null>(null)

  const bounds = useMemo(() => planBounds(plan), [plan])
  const planW = bounds.maxX - bounds.minX
  const planH = bounds.maxY - bounds.minY
  const span = Math.max(planW, planH)
  const unit = span / 42 // base text size, in plan metres

  // The fitted view leaves room for the exit arrows (left), the dimension
  // line (right), the title and whole-building findings (top), and the
  // dimension line, scale bar and layer bar (bottom).
  // Exit arrows reach past the walls; dimension lines and the fitted view keep clear of them.
  const exitReach = useMemo(() => {
    let right = bounds.maxX
    let bottom = bounds.maxY
    for (const e of plan.exits) {
      const space = plan.rooms.find((x) => x.id === e.room_id) ?? plan.corridors.find((x) => x.id === e.room_id)
      if (!space?.polygon.length) continue
      const [cx, cy] = centroid(space.polygon)
      // Exits on the right or bottom walls point right or down, past the drawing.
      if (e.position[0] >= bounds.maxX - 0.01 && cx < e.position[0]) right = Math.max(right, e.position[0] + unit * 3.2)
      if (e.position[1] >= bounds.maxY - 0.01 && cy < e.position[1]) bottom = Math.max(bottom, e.position[1] + unit * 4.2)
    }
    return { right, bottom }
  }, [plan, bounds, unit])
  const dimX = Math.max(bounds.maxX + unit * 2, exitReach.right + unit * 1.4)
  const dimY = Math.max(bounds.maxY + unit * 2, exitReach.bottom + unit * 1.4)

  const fitView = useCallback(
    (): View => ({
      x: bounds.minX - unit * 4.5,
      y: bounds.minY - unit * 6,
      w: dimX + unit * 2.5 - (bounds.minX - unit * 4.5),
      h: dimY + unit * 12 - (bounds.minY - unit * 6),
    }),
    [bounds, unit, dimX, dimY],
  )

  // Starts fitted; App remounts this component (key = plan id) when the plan changes.
  const [view, setView] = useState<View>(fitView)

  const allSpaces = useMemo(
    () => [
      ...plan.corridors.map((c) => ({ ...c, kind: 'corridor' as const, occupancy: 0 })),
      ...plan.rooms.map((r) => ({ ...r, kind: 'room' as const })),
    ],
    [plan],
  )
  // Spaces without an outline can't be drawn; they're named under the title instead.
  const spaces = useMemo(() => allSpaces.filter((s) => s.polygon.length >= 3), [allSpaces])

  const findingsBySpace = useMemo(() => {
    const map = new Map<string, Violation[]>()
    for (const v of violations) {
      for (const id of locationSpaces(plan, v.location)) map.set(id, [...(map.get(id) ?? []), v])
    }
    return map
  }, [plan, violations])

  // A room's distance is drawn in red only when the validator reported a
  // travel-distance violation for that room.
  const flaggedDistance = (id: string) => (findingsBySpace.get(id) ?? []).some((v) => v.rule === 'travel_distance')

  const r = unit * 0.62
  const gap = r * 2.5

  // Marker placement keeps labels readable: room/corridor findings line up along the
  // bottom edge of the space, door/exit findings sit on the opening, and findings about
  // the whole building get their own row above the drawing.
  const markers = useMemo(() => {
    type Group = { x: number; y: number; vertical: boolean; items: Violation[] }
    const groups = new Map<string, Group>()
    const building: Violation[] = []
    // Findings about spaces that can't be drawn (no outline) are grouped apart, not passed off as building-wide.
    const offSheet: Violation[] = []
    for (const v of violations) {
      if (v.location.trim().toLowerCase() === 'building') {
        building.push(v)
        continue
      }
      const ids = [...v.location.matchAll(/\b([RCDE]\d+)\b/g)].map((m) => m[1])
      const opening = ids.find((id) => plan.doors.some((d) => d.id === id) || plan.exits.some((e) => e.id === id))
      let g: Omit<Group, 'items'> | null = null
      let key = ''
      if (opening) {
        const at = locationPoint(plan, opening)!
        key = opening
        g = { x: at[0], y: at[1] + r * 1.8, vertical: false }
      } else {
        const space = spaces.find((s) => ids.includes(s.id))
        if (space) {
          const xs = space.polygon.map((p) => p[0])
          const ys = space.polygon.map((p) => p[1])
          const w = Math.max(...xs) - Math.min(...xs)
          key = space.id
          g = { x: (Math.max(...xs) + Math.min(...xs)) / 2, y: Math.max(...ys) - r * 1.7, vertical: w < gap * 2.2 }
        }
      }
      if (!g) {
        offSheet.push(v)
        continue
      }
      const existing = groups.get(key)
      if (existing) existing.items.push(v)
      else groups.set(key, { ...g, items: [v] })
    }

    const placed: { v: Violation; x: number; y: number }[] = []
    for (const g of groups.values()) {
      g.items.forEach((v, i) => {
        if (g.vertical) placed.push({ v, x: g.x, y: g.y - i * gap })
        else placed.push({ v, x: g.x + (i - (g.items.length - 1) / 2) * gap, y: g.y })
      })
    }
    // One row above the drawing: building-wide findings, then findings that aren't on the drawing.
    const rowY = bounds.minY - unit * 1.4
    building.forEach((v, i) => placed.push({ v, x: bounds.minX + r + i * gap, y: rowY }))
    const buildingLabelX = bounds.minX + r + gap * (building.length - 0.4)
    const offStart = building.length ? buildingLabelX + unit * 7 : bounds.minX + r
    offSheet.forEach((v, i) => placed.push({ v, x: offStart + i * gap, y: rowY }))
    return {
      placed,
      hasBuilding: building.length > 0,
      buildingLabelX,
      hasOffSheet: offSheet.length > 0,
      offLabelX: offStart + gap * (offSheet.length - 0.4),
    }
  }, [plan, violations, spaces, bounds, unit, r, gap])

  // ── Pan and zoom ──
  const toPlan = (clientX: number, clientY: number) => {
    const svg = svgRef.current!
    const pt = svg.createSVGPoint()
    pt.x = clientX
    pt.y = clientY
    const p = pt.matrixTransform(svg.getScreenCTM()!.inverse())
    return { x: p.x, y: p.y }
  }

  const zoomBy = (factor: number, clientX?: number, clientY?: number) => {
    setView((v) => {
      const rect = svgRef.current!.getBoundingClientRect()
      const c = toPlan(clientX ?? rect.left + rect.width / 2, clientY ?? rect.top + rect.height / 2)
      const w = Math.min(Math.max(v.w * factor, span * 0.15), span * 6)
      const k = w / v.w
      return { x: c.x - (c.x - v.x) * k, y: c.y - (c.y - v.y) * k, w, h: v.h * k }
    })
  }

  useEffect(() => {
    const svg = svgRef.current
    if (!svg) return
    const onWheel = (e: WheelEvent) => {
      e.preventDefault()
      zoomBy(e.deltaY > 0 ? 1.12 : 1 / 1.12, e.clientX, e.clientY)
    }
    svg.addEventListener('wheel', onWheel, { passive: false })
    return () => svg.removeEventListener('wheel', onWheel)
  })

  const onPointerDown = (e: React.PointerEvent) => {
    if (e.button !== 0) return
    drag.current = { x: e.clientX, y: e.clientY, moved: false }
  }

  const onPointerMove = (e: React.PointerEvent) => {
    const wrap = wrapRef.current!.getBoundingClientRect()
    if (drag.current) {
      const dx = e.clientX - drag.current.x
      const dy = e.clientY - drag.current.y
      if (!drag.current.moved && Math.hypot(dx, dy) < 4) return
      if (!drag.current.moved) {
        drag.current.moved = true
        setDragging(true)
        svgRef.current!.setPointerCapture(e.pointerId)
      }
      const rect = svgRef.current!.getBoundingClientRect()
      setView((v) => {
        const scale = Math.max(v.w / rect.width, v.h / rect.height)
        return { ...v, x: v.x - dx * scale, y: v.y - dy * scale }
      })
      drag.current.x = e.clientX
      drag.current.y = e.clientY
      setHover(null)
      return
    }
    const target = (e.target as Element).closest('[data-space],[data-finding]')
    if (!target) return setHover(null)
    const px = e.clientX - wrap.left
    const py = e.clientY - wrap.top
    const fid = target.getAttribute('data-finding')
    if (fid) {
      const v = violations.find((x) => x.id === fid)
      if (v) return setHover({ kind: 'finding', v, px, py })
    }
    const sid = target.getAttribute('data-space')
    if (sid) setHover({ kind: 'space', id: sid, px, py })
  }

  const onPointerUp = (e: React.PointerEvent) => {
    const wasDrag = drag.current?.moved
    drag.current = null
    setDragging(false)
    if (wasDrag) return
    const target = (e.target as Element).closest('[data-space],[data-finding]')
    const fid = target?.getAttribute('data-finding')
    if (fid) return onSelectFinding(fid)
    const sid = target?.getAttribute('data-space')
    if (sid) onSelectSpace(sid)
  }

  const pxPerMetre = box.w > 0 ? Math.min(box.w / view.w, box.h / view.h) : 0
  const selected = violations.find((v) => v.id === selectedId)
  // A clicked room is outlined; a selected finding gets a revision cloud instead (drawn below).
  const selectedSpaces = !selected && selectedSpace ? [selectedSpace] : []
  const hoveredSpace = hover?.kind === 'space' ? spaces.find((s) => s.id === hover.id) : undefined

  // Hatch spacing and dimension offsets are in plan metres, so they scale with the drawing.
  const hatch = unit * 0.45
  const tick = unit * 0.35
  const scaleLen = niceLength(span / 3)
  const scaleY = dimY + unit * 2.4

  return (
    <div className="sheet" ref={wrapRef}>
      <svg
        ref={svgRef}
        className={`plan${dragging ? ' dragging' : ''}`}
        viewBox={`${view.x} ${view.y} ${view.w} ${view.h}`}
        preserveAspectRatio="xMidYMid meet"
        role="img"
        aria-label={`Floor plan of ${plan.name}: ${plan.rooms.length} rooms, ${plan.exits.length} exits, ${violations.length} findings`}
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        onPointerLeave={() => setHover(null)}
      >
        <defs>
          {/* Grid in real units: a line every metre, a heavier one every 5 m, aligned to the plan origin. */}
          <pattern id="grid-1m" width={1} height={1} patternUnits="userSpaceOnUse">
            <path className="grid-minor" d="M1 0H0V1" />
          </pattern>
          <pattern id="grid-5m" width={5} height={5} patternUnits="userSpaceOnUse">
            <rect width={5} height={5} fill="url(#grid-1m)" />
            <path className="grid-major" d="M5 0H0V5" />
          </pattern>
          {(['critical', 'major', 'minor'] as const).map((s, i) => (
            <pattern
              key={s}
              id={`hatch-${s}`}
              width={hatch}
              height={hatch}
              patternUnits="userSpaceOnUse"
              patternTransform={`rotate(${i === 1 ? -45 : 45})`}
            >
              <line className={`hatch-${s}`} x1={0} y1={0} x2={0} y2={hatch} />
            </pattern>
          ))}
        </defs>

        <rect x={view.x} y={view.y} width={view.w} height={view.h} fill="url(#grid-5m)" pointerEvents="none" />

        {spaces.map((s) => {
          const sev = layers.findings ? worstSeverity(findingsBySpace.get(s.id) ?? []) : null
          const cls = ['space', s.kind === 'corridor' && 'corridor', sev && `sev-${sev}`, selectedSpaces.includes(s.id) && 'selected']
            .filter(Boolean)
            .join(' ')
          return <path key={s.id} d={toPath(s.polygon)} className={cls} data-space={s.id} />
        })}

        {hoveredSpace && <path className="space-hover" d={toPath(hoveredSpace.polygon)} />}

        {plan.doors.map((d) => {
          const angle = doorAngle(plan, d)
          const w = d.width
          const room = plan.rooms.find((x) => x.id === d.connects[0]) ?? plan.corridors.find((c) => c.id === d.connects[0])
          let side = 1
          if (room?.polygon.length) {
            const [cx, cy] = centroid(room.polygon)
            const a = (-angle * Math.PI) / 180
            const ly = (cx - d.position[0]) * Math.sin(a) + (cy - d.position[1]) * Math.cos(a)
            side = ly >= 0 ? 1 : -1
          }
          return (
            <g key={d.id} transform={`translate(${d.position[0]} ${d.position[1]}) rotate(${angle})`}>
              <line className="door" x1={-w / 2} y1={0} x2={w / 2} y2={0} />
              <path
                className="door-mark"
                fill="none"
                d={`M${-w / 2} 0 L${-w / 2} ${side * w} A${w} ${w} 0 0 ${side > 0 ? 0 : 1} ${w / 2} 0`}
              />
            </g>
          )
        })}

        {/* Exits: the opening in the wall, an arrow pointing out of the building, and the exit id. */}
        {plan.exits.map((e) => {
          const angle = doorAngle(plan, { position: e.position, connects: [e.room_id] })
          const rad = (angle * Math.PI) / 180
          let nx = -Math.sin(rad)
          let ny = Math.cos(rad)
          // An exit can belong to a room or a corridor; the arrow points away from that space.
          const room = plan.rooms.find((x) => x.id === e.room_id) ?? plan.corridors.find((x) => x.id === e.room_id)
          if (room?.polygon.length) {
            const [cx, cy] = centroid(room.polygon)
            if (nx * (cx - e.position[0]) + ny * (cy - e.position[1]) > 0) {
              nx = -nx
              ny = -ny
            }
          }
          const [px, py] = e.position
          const tipX = px + nx * unit * 3.2
          const tipY = py + ny * unit * 3.2
          const head = unit * 0.45
          const horizontal = Math.abs(nx) >= Math.abs(ny)
          return (
            <g key={e.id}>
              <title>{`Exit ${e.id}, ${formatNumber(e.width)} m wide`}</title>
              <line
                className="door"
                transform={`translate(${px} ${py}) rotate(${angle})`}
                x1={-e.width / 2}
                y1={0}
                x2={e.width / 2}
                y2={0}
              />
              <path
                className="exit-arrow"
                d={`M${px + nx * unit * 0.4} ${py + ny * unit * 0.4} L${tipX} ${tipY}
                    M${tipX - nx * head - ny * head * 0.8} ${tipY - ny * head + nx * head * 0.8}
                    L${tipX} ${tipY}
                    L${tipX - nx * head + ny * head * 0.8} ${tipY - ny * head - nx * head * 0.8}`}
              />
              <text
                className="exit-label"
                x={horizontal ? tipX : tipX + unit * 0.5}
                y={horizontal ? tipY - unit * 0.6 : tipY + ny * unit * 0.9}
                fontSize={unit * 0.7}
                textAnchor={horizontal ? (nx < 0 ? 'start' : 'end') : 'start'}
              >
                EXIT {e.id}
              </text>
            </g>
          )
        })}

        {/* Room tags: name, room number in a box, then occupancy and distance to the nearest exit. */}
        {layers.labels &&
          spaces.map((s) => {
            const [cx, cy] = centroid(s.polygon)
            const xs = s.polygon.map((p) => p[0])
            const ys = s.polygon.map((p) => p[1])
            const width = Math.max(...xs) - Math.min(...xs)
            const height = Math.max(...ys) - Math.min(...ys)
            const name = s.name.toUpperCase()

            if (s.kind === 'corridor') {
              const vertical = height > width * 1.8
              const run = vertical ? height : width
              const label = `${name}  ${formatNumber((s as { width: number }).width)} m`
              const size = Math.min(unit * 0.8, (run * 0.9) / (label.length * 0.5), (vertical ? width : height) * 0.6)
              return (
                <text
                  key={`l-${s.id}`}
                  className="plan-label sub"
                  x={cx}
                  y={cy + size * 0.35}
                  fontSize={size}
                  transform={vertical ? `rotate(-90 ${cx} ${cy})` : undefined}
                  style={{ letterSpacing: '0.08em', fontWeight: 600 }}
                >
                  {label}
                </text>
              )
            }

            const dist = distances[s.id]
            const people = layers.occupancy ? `${s.occupancy} people` : ''
            const distText =
              !layers.distances || dist === undefined
                ? ''
                : dist === null
                  ? 'no path to an exit'
                  : dist === 0
                    ? 'at exit'
                    : `${dist.toFixed(1)} m to exit`
            const distClass = dist === null || flaggedDistance(s.id) ? 'flagged' : ''
            // Text widths are estimated from character counts (condensed face, ~0.5 em per character).
            const fitsWidth = (chars: number, scale: number) => (width * 0.9) / (chars * 0.5 * scale)
            const oneLine = people && distText ? `${people}, ${distText}` : people || distText
            let size = Math.min(unit * 0.95, fitsWidth(name.length, 1.04))
            // Occupancy and distance share a line when it fits, otherwise they get one line each.
            let split = false
            if (oneLine && fitsWidth(oneLine.length, 0.82) < size * 0.85 && people && distText) split = true
            const infoLines = !oneLine ? 0 : split ? 2 : 1
            if (oneLine) size = Math.min(size, fitsWidth(split ? Math.max(people.length, distText.length) : oneLine.length, 0.82))
            const lineCount = 2.3 + infoLines * 1.1
            size = Math.min(size, (height * 0.85) / lineCount)
            const boxW = size * (s.id.length * 0.55 + 0.9)
            const boxH = size * 1.05
            const top = cy - (lineCount * size) / 2 + size * 0.8
            const infoY = top + size * 2.45
            return (
              <g key={`l-${s.id}`}>
                <text className="plan-label" x={cx} y={top} fontSize={size}>
                  {name}
                </text>
                <rect className="tag-box" x={cx - boxW / 2} y={top + size * 0.3} width={boxW} height={boxH} />
                <text className="plan-label sub" x={cx} y={top + size * 1.08} fontSize={size * 0.75}>
                  {s.id}
                </text>
                {infoLines === 1 && (
                  <text className="plan-label sub" x={cx} y={infoY} fontSize={size * 0.82}>
                    {people}
                    {people && distText ? ', ' : ''}
                    {distText && <tspan className={distClass}>{distText}</tspan>}
                  </text>
                )}
                {infoLines === 2 && (
                  <>
                    <text className="plan-label sub" x={cx} y={infoY} fontSize={size * 0.82}>
                      {people}
                    </text>
                    <text className={`plan-label sub ${distClass}`} x={cx} y={infoY + size * 1.0} fontSize={size * 0.82}>
                      {distText}
                    </text>
                  </>
                )}
              </g>
            )
          })}

        {/* Overall dimensions of the drawing, measured from the plan's outline. */}
        <g>
          <line className="dim" x1={bounds.minX} y1={dimY} x2={bounds.maxX} y2={dimY} />
          <line className="dim" x1={bounds.minX} y1={dimY - tick * 1.6} x2={bounds.minX} y2={dimY + tick * 1.6} />
          <line className="dim" x1={bounds.maxX} y1={dimY - tick * 1.6} x2={bounds.maxX} y2={dimY + tick * 1.6} />
          <line className="dim" x1={bounds.minX - tick} y1={dimY + tick} x2={bounds.minX + tick} y2={dimY - tick} />
          <line className="dim" x1={bounds.maxX - tick} y1={dimY + tick} x2={bounds.maxX + tick} y2={dimY - tick} />
          <rect className="dim-gap" x={(bounds.minX + bounds.maxX) / 2 - unit * 2} y={dimY - unit * 0.5} width={unit * 4} height={unit} />
          <text className="dim-label" x={(bounds.minX + bounds.maxX) / 2} y={dimY + unit * 0.3} fontSize={unit * 0.78}>
            {planW.toFixed(2)} m
          </text>

          <line className="dim" x1={dimX} y1={bounds.minY} x2={dimX} y2={bounds.maxY} />
          <line className="dim" x1={dimX - tick * 1.6} y1={bounds.minY} x2={dimX + tick * 1.6} y2={bounds.minY} />
          <line className="dim" x1={dimX - tick * 1.6} y1={bounds.maxY} x2={dimX + tick * 1.6} y2={bounds.maxY} />
          <line className="dim" x1={dimX - tick} y1={bounds.minY + tick} x2={dimX + tick} y2={bounds.minY - tick} />
          <line className="dim" x1={dimX - tick} y1={bounds.maxY + tick} x2={dimX + tick} y2={bounds.maxY - tick} />
          <rect className="dim-gap" x={dimX - unit * 0.5} y={(bounds.minY + bounds.maxY) / 2 - unit * 2} width={unit} height={unit * 4} />
          <text
            className="dim-label"
            x={dimX}
            y={(bounds.minY + bounds.maxY) / 2 + unit * 0.3}
            fontSize={unit * 0.78}
            transform={`rotate(-90 ${dimX} ${(bounds.minY + bounds.maxY) / 2})`}
          >
            {planH.toFixed(2)} m
          </text>
        </g>

        {/* Scale bar, drawn in plan metres so it stays true at every zoom level. */}
        <g>
          <rect className="scalebar-fill" x={bounds.minX} y={scaleY} width={scaleLen / 2} height={unit * 0.35} />
          <rect className="scalebar-box" x={bounds.minX} y={scaleY} width={scaleLen} height={unit * 0.35} />
          <text className="dim-label" x={bounds.minX} y={scaleY + unit * 1.3} fontSize={unit * 0.72}>
            0
          </text>
          <text className="dim-label" x={bounds.minX + scaleLen / 2} y={scaleY + unit * 1.3} fontSize={unit * 0.72}>
            {formatNumber(scaleLen / 2)}
          </text>
          <text className="dim-label" x={bounds.minX + scaleLen} y={scaleY + unit * 1.3} fontSize={unit * 0.72}>
            {formatNumber(scaleLen)} m
          </text>
        </g>

        {layers.findings && markers.hasBuilding && (
          <text className="plan-label sub" x={markers.buildingLabelX} y={bounds.minY - unit * 1.1} fontSize={unit * 0.8} style={{ textAnchor: 'start' }}>
            Whole building
          </text>
        )}
        {layers.findings && markers.hasOffSheet && (
          <text className="plan-label sub" x={markers.offLabelX} y={bounds.minY - unit * 1.1} fontSize={unit * 0.8} style={{ textAnchor: 'start' }}>
            Not on the drawing
          </text>
        )}

        {layers.findings &&
          markers.placed.map(({ v, x, y }) => {
            const sev = severityOf(v)
            return (
              <g
                key={`${v.id}-${v.rule}`}
                className={`marker sev-${sev}${v.id === selectedId ? ' selected' : ''}`}
                transform={`translate(${x} ${y})`}
                data-finding={v.id}
              >
                <circle r={r * 1.6} fill="transparent" />
                <path className="shape" d={shapePath(sev, r)} />
              </g>
            )
          })}

        {/* Revision cloud around the selected finding, in its severity's colour, with a leader note
            giving the measured value against the limit straight from the finding. */}
        {selected &&
          (() => {
            const sev = severityOf(selected)
            const area = findingArea(plan, selected, unit * 2.2)
            if (!area) {
              // Nothing to circle: say so, and point at the finding's marker.
              const names = locationSpaces(plan, selected.location)
                .map((id) => allSpaces.find((s) => s.id === id))
                .filter(Boolean)
                .map((s) => `${s!.name} (${s!.id})`)
              const where = names.length ? names.join(', ') : selected.location
              const note = `${selected.id} ${ruleName(selected.rule)}: ${where} isn't on the drawing (no outline in the plan data)`
              const fs = unit * 0.78
              const noteW = note.length * fs * 0.5
              const half = noteW / 2 + fs * 0.4
              const noteX = Math.max(bounds.minX + half, (bounds.minX + bounds.maxX) / 2)
              const noteY = bounds.minY - unit * 3.2
              const mark = markers.placed.find((p) => p.v.id === selected.id)
              return (
                <g className={`cloud sev-${sev}`} pointerEvents="none">
                  {mark && <line className="cloud-leader" x1={mark.x} y1={mark.y - r * 1.4} x2={noteX} y2={noteY + fs * 0.4} />}
                  <rect className="cloud-note-bg" x={noteX - half} y={noteY - fs * 1.05} width={noteW + fs * 0.8} height={fs * 1.45} />
                  <text className="cloud-note" x={noteX} y={noteY} fontSize={fs}>
                    {note}
                  </text>
                </g>
              )
            }
            const m = unit * 0.6
            const b = { minX: area.minX - m, minY: area.minY - m, maxX: area.maxX + m, maxY: area.maxY + m }
            const figures =
              selected.measured_value !== undefined && selected.measured_value !== null &&
              selected.threshold_value !== undefined && selected.threshold_value !== null
                ? `: ${withUnit(selected.measured_value, selected.rule)}, limit ${withUnit(selected.threshold_value, selected.rule)}`
                : ''
            const note = `${selected.id} ${ruleName(selected.rule)}${figures}`
            const fs = unit * 0.78
            const cx = (b.minX + b.maxX) / 2
            const noteY = b.minY - unit * 2.1
            const noteW = note.length * fs * 0.5
            // Keep the note over the drawing; the leader runs from the cloud to wherever the note lands.
            const half = noteW / 2 + fs * 0.4
            const noteX = Math.min(Math.max(cx, bounds.minX + half), Math.max(bounds.minX + half, bounds.maxX - half))
            return (
              <g className={`cloud sev-${sev}`} pointerEvents="none">
                <path className="cloud-line" d={cloudPath(b, unit * 1.1)} />
                <line className="cloud-leader" x1={cx} y1={b.minY - unit * 0.55} x2={noteX} y2={noteY + fs * 0.4} />
                <rect className="cloud-note-bg" x={noteX - half} y={noteY - fs * 1.05} width={noteW + fs * 0.8} height={fs * 1.45} />
                <text className="cloud-note" x={noteX} y={noteY} fontSize={fs}>
                  {note}
                </text>
              </g>
            )
          })()}
      </svg>

      {notice && <p className="sheet-notice">{notice}</p>}

      {/* Title block. Every cell comes from the plan, the current zoom, or the run whose findings are shown. */}
      {tbCollapsed ? (
        <section className="title-block collapsed" aria-label="Title block">
          <h1 className="tb-value">{plan.name}</h1>
          {checked?.metrics && (
            <span className={`tb-value${checked.metrics.pass_fail === 'FAIL' ? ' tb-fail' : ''}`}>
              {checked.metrics.pass_fail}, {formatNumber(checked.metrics.compliance_score)}/100
            </span>
          )}
          <button
            className="icon-button tb-toggle"
            aria-expanded={false}
            aria-label="Show the full title block"
            title="Show the full title block"
            onClick={() => setTbCollapsed(false)}
          >
            <ChevronUp size={16} />
          </button>
        </section>
      ) : (
      <section className="title-block" aria-label="Title block">
        <div className="tb-cell tb-project">
          <span className="tb-label">Project</span>
          <button
            className="icon-button tb-toggle"
            aria-expanded={true}
            aria-label="Shrink the title block to one line"
            title="Shrink the title block to one line"
            onClick={() => setTbCollapsed(true)}
          >
            <ChevronDown size={16} />
          </button>
          <h1 className="tb-value">{plan.name}</h1>
          <span className="tb-sub">
            {plan.rooms.length} rooms, {plan.rooms.reduce((s, x) => s + x.occupancy, 0)} people, {plan.exits.length}{' '}
            {plan.exits.length === 1 ? 'exit' : 'exits'}
          </span>
          {plan.building_use && plan.fire_stability_level && (
            <span className="tb-sub">
              {BUILDING_USES[plan.building_use] ?? plan.building_use}, fire stability level {plan.fire_stability_level}
            </span>
          )}
        </div>
        <div className="tb-cell">
          <span className="tb-label">Floor</span>
          <span className="tb-value">{floorLabel(plan.floor)}</span>
        </div>
        <div className="tb-cell">
          <span className="tb-label">Scale on screen</span>
          <span className="tb-value">{pxPerMetre > 0 ? `1 : ${screenScale(pxPerMetre)}` : '–'}</span>
        </div>
        <div className="tb-cell">
          <span className="tb-label">Checked on</span>
          <span className="tb-value">{checked ? sheetDate(checked.finishedAt) : 'Not checked yet'}</span>
        </div>
        <div className="tb-cell">
          <span className="tb-label">Checked by</span>
          <span className="tb-value">{checked ? checked.agentName : 'Not checked yet'}</span>
        </div>
        <div className="tb-cell">
          <span className="tb-label">Findings</span>
          <span className="tb-value">
            {!checked?.metrics
              ? '–'
              : checked.metrics.total_violations === 0
                ? 'None'
                : [
                    checked.metrics.critical_count && `${checked.metrics.critical_count} critical`,
                    checked.metrics.major_count && `${checked.metrics.major_count} major`,
                    checked.metrics.minor_count && `${checked.metrics.minor_count} minor`,
                    checked.metrics.info_count && `${checked.metrics.info_count} info`,
                  ]
                    .filter(Boolean)
                    .join(', ')}
          </span>
        </div>
        <div className="tb-cell">
          <span className="tb-label">Status</span>
          <span className={`tb-value${checked?.metrics?.pass_fail === 'FAIL' ? ' tb-fail' : ''}`}>
            {checked?.metrics ? `${checked.metrics.pass_fail}, ${formatNumber(checked.metrics.compliance_score)}/100` : '–'}
          </span>
        </div>
      </section>
      )}

      <div className="sheet-tools">
        <button className="icon-button" onClick={() => zoomBy(1 / 1.25)} aria-label="Zoom in" title="Zoom in">
          <Plus size={18} />
        </button>
        <button className="icon-button" onClick={() => zoomBy(1.25)} aria-label="Zoom out" title="Zoom out">
          <Minus size={18} />
        </button>
        <button className="icon-button" onClick={() => setView(fitView())} aria-label="Fit plan to view" title="Fit plan to view">
          <Maximize size={17} />
        </button>
      </div>

      <fieldset className="layers">
        <legend className="visually-hidden">Show on plan</legend>
        {(
          [
            ['labels', 'Names'],
            ['occupancy', 'Occupancy'],
            ['distances', 'Travel distance'],
            ['findings', 'Findings'],
          ] as const
        ).map(([key, label]) => (
          <label key={key}>
            <input type="checkbox" checked={layers[key]} onChange={(e) => setLayers((l) => ({ ...l, [key]: e.target.checked }))} />
            {label}
          </label>
        ))}
        {violations.length > 0 && layers.findings && (
          <span className="legend" aria-hidden="true">
            <span>
              <SeverityIcon severity="critical" /> Critical
            </span>
            <span>
              <SeverityIcon severity="major" /> Major
            </span>
            <span>
              <SeverityIcon severity="minor" /> Minor
            </span>
          </span>
        )}
      </fieldset>

      {hover && (
        <div className="tooltip" style={{ left: hover.px + 14, top: hover.py + 14 }}>
          {hover.kind === 'finding' ? (
            <>
              <strong>
                {hover.v.id} {ruleName(hover.v.rule)}
              </strong>
              <span className="muted">{hover.v.description}</span>
            </>
          ) : (
            hoveredSpace && (
              <>
                <strong>
                  {hoveredSpace.name} <span className="muted">{hoveredSpace.id}</span>
                </strong>
                <span className="muted">
                  {hoveredSpace.kind === 'room'
                    ? `${hoveredSpace.occupancy} people, ${formatNumber((hoveredSpace as { area: number }).area)} m²`
                    : `Corridor, ${formatNumber((hoveredSpace as { width: number }).width)} m wide`}
                  {hoveredSpace.kind === 'room' && distances[hoveredSpace.id] === null && ', no path to any exit'}
                  {hoveredSpace.kind === 'room' && typeof distances[hoveredSpace.id] === 'number'
                    ? `, ${formatNumber(distances[hoveredSpace.id] as number)} m to the nearest exit`
                    : ''}
                </span>
                {(findingsBySpace.get(hoveredSpace.id)?.length ?? 0) > 0 && (
                  <span className="muted">
                    <br />
                    {findingsBySpace.get(hoveredSpace.id)!.length} findings. Click to list them.
                  </span>
                )}
              </>
            )
          )}
        </div>
      )}
    </div>
  )
}
