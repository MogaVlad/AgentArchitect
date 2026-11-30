import { useRef } from 'react'

interface Props {
  side: 'left' | 'right'
  label: string
  width: number
  max: number
  /** Where a dragged width settles (snap points, limits, closed). */
  snap: (w: number) => number
  /** One keyboard step. */
  nudge: (w: number, grow: boolean, step: number) => number
  onChange: (w: number) => void
  onToggle: () => void
  onDragging: (dragging: boolean) => void
}

/** The draggable edge of a side bar. Drag it, use the arrow keys, or double-click / Enter to fold it. */
export default function Splitter({ side, label, width, max, snap, nudge, onChange, onToggle, onDragging }: Props) {
  const start = useRef<{ x: number; w: number } | null>(null)
  const end = () => {
    if (!start.current) return
    start.current = null
    onDragging(false)
  }
  return (
    <div
      className={`splitter ${side}`}
      role="separator"
      aria-orientation="vertical"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={max}
      aria-valuenow={width}
      tabIndex={0}
      title={`${label}: drag to resize, double-click to ${width > 0 ? 'hide' : 'show'}`}
      onPointerDown={(e) => {
        if (e.button !== 0) return
        e.currentTarget.setPointerCapture(e.pointerId)
        start.current = { x: e.clientX, w: width }
        onDragging(true)
      }}
      onPointerMove={(e) => {
        if (!start.current) return
        const dx = e.clientX - start.current.x
        onChange(snap(start.current.w + (side === 'left' ? dx : -dx)))
      }}
      onPointerUp={end}
      onPointerCancel={end}
      onLostPointerCapture={end}
      onDoubleClick={onToggle}
      onKeyDown={(e) => {
        if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
          e.preventDefault()
          const grow = (e.key === 'ArrowRight') === (side === 'left')
          onChange(nudge(width, grow, e.shiftKey ? 64 : 16))
        } else if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault()
          onToggle()
        }
      }}
    />
  )
}
