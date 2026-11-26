import { Maximize, Minus, Plus } from 'lucide-react'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { centroid, doorAngle, locationPoint, locationSpaces, planBounds, severityOf, toPath, worstSeverity } from '../plan'
import type { FloorPlan, Violation } from '../types'
import { formatNumber, ruleName } from '../wording'
import { SeverityIcon, shapePath } from './SeverityShape'

interface Props {
  plan: FloorPlan
  distances: Record<string, number | null>
  violations: Violation[]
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

const MAX_TRAVEL = 30

export default function PlanView({ plan, distances, violations, selectedId, selectedSpace, onSelectFinding, onSelectSpace }: Props) {
  const svgRef = useRef<SVGSVGElement>(null)
  const wrapRef = useRef<HTMLDivElement>(null)
  const [layers, setLayers] = useState({ labels: true, occupancy: true, distances: true, findings: true })
  const [hover, setHover] = useState<Hover>(null)
  const [dragging, setDragging] = useState(false)
  const drag = useRef<{ x: number; y: number; moved: boolean } | null>(null)

  const bounds = useMemo(() => planBounds(plan), [plan])
  const span = Math.max(bounds.maxX - bounds.minX, bounds.maxY - bounds.minY)
  const unit = span / 42 // base text size in plan metres

  const fitView = useCallback((): View => {
    const pad = span * 0.08
    return {
      x: bounds.minX - pad,
      y: bounds.minY - pad * 2.2, // room for the sheet title
      w: bounds.maxX - bounds.minX + pad * 2,
      h: bounds.maxY - bounds.minY + pad * 4.2, // room for title and the layer bar
    }
  }, [bounds, span])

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
  const undrawn = allSpaces.filter((s) => s.polygon.length < 3)

  const findingsBySpace = useMemo(() => {
    const map = new Map<string, Violation[]>()
    for (const v of violations) {
      for (const id of locationSpaces(plan, v.location)) map.set(id, [...(map.get(id) ?? []), v])
    }
    return map
  }, [plan, violations])

  const r = unit * 0.62
  const gap = r * 2.5

  // Marker placement keeps labels readable: room/corridor findings line up along the
  // bottom edge of the space, door/exit findings sit on the opening, and findings about
  // the whole building get their own row above the drawing.
  const markers = useMemo(() => {
    type Group = { x: number; y: number; vertical: boolean; items: Violation[] }
    const groups = new Map<string, Group>()
    const building: Violation[] = []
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
        building.push(v)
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
    building.forEach((v, i) => placed.push({ v, x: bounds.minX + r + i * gap, y: bounds.minY - unit * 1.4 }))
    return { placed, hasBuilding: building.length > 0 }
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

  const selected = violations.find((v) => v.id === selectedId)
  const selectedSpaces = selected ? locationSpaces(plan, selected.location) : selectedSpace ? [selectedSpace] : []
  const fs = unit

  const hoveredSpace = hover?.kind === 'space' ? spaces.find((s) => s.id === hover.id) : undefined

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
        {spaces.map((s) => {
          const sev = layers.findings ? worstSeverity(findingsBySpace.get(s.id) ?? []) : null
          const cls = [
            'space',
            s.kind === 'corridor' && 'corridor',
            sev && `sev-${sev}`,
            hover?.kind === 'space' && hover.id === s.id && 'hovered',
            selectedSpaces.includes(s.id) && 'selected',
          ]
            .filter(Boolean)
            .join(' ')
          return <path key={s.id} d={toPath(s.polygon)} className={cls} data-space={s.id} />
        })}

        {plan.doors.map((d) => {
          const angle = doorAngle(plan, d)
          const w = d.width
          const room = plan.rooms.find((r) => r.id === d.connects[0]) ?? plan.corridors.find((c) => c.id === d.connects[0])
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

        {layers.labels &&
          spaces.map((s) => {
            const [cx, cy] = centroid(s.polygon)
            const xs = s.polygon.map((p) => p[0])
            const ys = s.polygon.map((p) => p[1])
            const width = Math.max(...xs) - Math.min(...xs)
            const height = Math.max(...ys) - Math.min(...ys)
            const vertical = height > width * 1.8 // narrow corridors: run the label along them
            const run = vertical ? height : width
            const size = Math.min(fs, (run * 0.92) / Math.max(4, s.name.length * 0.5), vertical ? width * 0.7 : Infinity)
            const dist = distances[s.id]
            const lines: { text: string; cls: string }[] = []
            if (layers.occupancy && s.kind === 'room') lines.push({ text: `${s.occupancy} people`, cls: 'sub' })
            if (layers.distances && dist !== undefined && s.kind === 'room')
              lines.push(
                dist === null
                  ? { text: 'no path to an exit', cls: 'sub blocked' }
                  : { text: dist === 0 ? 'at exit' : `${formatNumber(dist)} m to exit`, cls: dist > MAX_TRAVEL ? 'sub far' : 'sub' },
              )
            const top = cy - ((lines.length * size * 0.95) / 2) + (lines.length ? 0 : size * 0.35)
            return (
              <g key={`l-${s.id}`} transform={vertical ? `rotate(-90 ${cx} ${cy})` : undefined}>
                <text className="plan-label" x={cx} y={top} fontSize={size}>
                  {s.name}
                </text>
                {lines.map((l, i) => (
                  <text key={i} className={`plan-label ${l.cls}`} x={cx} y={top + (i + 1) * size * 1.05} fontSize={size * 0.85}>
                    {l.text}
                  </text>
                ))}
              </g>
            )
          })}

        {plan.exits.map((e) => (
          <g key={e.id} className="exit-sign" transform={`translate(${e.position[0]} ${e.position[1]})`}>
            <title>{`Exit ${e.id}, ${formatNumber(e.width)} m wide`}</title>
            <rect x={-fs * 1.5} y={-fs * 0.62} width={fs * 3} height={fs * 1.24} rx={fs * 0.2} />
            <text y={fs * 0.32} fontSize={fs * 0.9}>
              EXIT
            </text>
          </g>
        ))}

        {layers.findings && markers.hasBuilding && (
          <text className="plan-label sub" x={bounds.minX} y={bounds.minY - unit * 2.6} fontSize={unit * 0.85} textAnchor="start" style={{ textAnchor: 'start' }}>
            Whole building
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
                {v.id === selectedId && <circle className="ring" r={r * 1.5} />}
                <path className="shape" d={shapePath(sev, r)} />
              </g>
            )
          })}
      </svg>

      <div className="sheet-title">
        <h1>{plan.name}</h1>
        <p>
          {plan.rooms.length} rooms, {plan.rooms.reduce((s, r) => s + r.occupancy, 0)} people, {plan.exits.length}{' '}
          {plan.exits.length === 1 ? 'exit' : 'exits'}
        </p>
        {undrawn.length > 0 && (
          <p className="undrawn">
            Not drawn, no outline in the plan data: {undrawn.map((s) => `${s.name} (${s.id})`).join(', ')}
          </p>
        )}
      </div>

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
            <input
              type="checkbox"
              checked={layers[key]}
              onChange={(e) => setLayers((l) => ({ ...l, [key]: e.target.checked }))}
            />
            {label}
          </label>
        ))}
      </fieldset>

      {violations.length > 0 && layers.findings && (
        <div className="legend" aria-hidden="true">
          <span>
            <SeverityIcon severity="critical" /> Critical
          </span>
          <span>
            <SeverityIcon severity="major" /> Major
          </span>
          <span>
            <SeverityIcon severity="minor" /> Minor
          </span>
        </div>
      )}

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
