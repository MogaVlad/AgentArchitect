import { Check, ChevronDown, EyeOff, Plus, Trash2 } from 'lucide-react'
import { useEffect, useId, useRef, useState } from 'react'
import type { PlanSummary } from '../types'

interface Props {
  plans: PlanSummary[]
  hiddenExamples: number
  selectedId: string | null
  onSelect: (id: string) => void
  /** Resolves when the file was added (and selected); rejects with a message for the user. */
  onAdd: (file: File) => Promise<void>
  onRemove: (plan: PlanSummary) => Promise<void>
  onRestoreExamples: () => Promise<void>
}

/** The floor plan dropdown: pick a plan, add one from disk, remove plans you don't need. */
export default function PlanPicker({ plans, hiddenExamples, selectedId, onSelect, onAdd, onRemove, onRestoreExamples }: Props) {
  const [open, setOpen] = useState(false)
  const [confirming, setConfirming] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const rootRef = useRef<HTMLDivElement>(null)
  const triggerRef = useRef<HTMLButtonElement>(null)
  const fileRef = useRef<HTMLInputElement>(null)
  const panelId = useId()
  const current = plans.find((p) => p.id === selectedId)

  const close = (focusTrigger = true) => {
    setOpen(false)
    setConfirming(null)
    setError(null)
    if (focusTrigger) triggerRef.current?.focus()
  }

  // Close on Escape or a click outside.
  useEffect(() => {
    if (!open) return
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && close()
    const onDown = (e: MouseEvent) => {
      if (!rootRef.current?.contains(e.target as Node)) close(false)
    }
    document.addEventListener('keydown', onKey)
    document.addEventListener('mousedown', onDown)
    return () => {
      document.removeEventListener('keydown', onKey)
      document.removeEventListener('mousedown', onDown)
    }
  })

  const run = async (fn: () => Promise<void>) => {
    setBusy(true)
    setError(null)
    try {
      await fn()
      return true
    } catch (e) {
      setError((e as Error).message)
      return false
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="plan-picker" ref={rootRef}>
      <span id={`${panelId}-label`}>Floor plan</span>
      <button
        ref={triggerRef}
        className="plan-trigger"
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-controls={panelId}
        aria-labelledby={`${panelId}-label ${panelId}-value`}
        onClick={() => (open ? close() : setOpen(true))}
      >
        <span id={`${panelId}-value`}>{current?.name ?? (plans.length ? 'Choose a floor plan' : 'No floor plans')}</span>
        <ChevronDown size={16} aria-hidden="true" />
      </button>

      {open && (
        <div className="plan-panel" id={panelId} role="dialog" aria-label="Floor plans">
          {plans.length === 0 ? (
            <p className="plan-empty">No floor plans yet. Add one to start a review.</p>
          ) : (
            <ul className="plan-list">
              {plans.map((p) => (
                <li key={p.id} className={p.id === selectedId ? 'current' : ''}>
                  {confirming === p.id ? (
                    <div className="plan-confirm" role="group" aria-label={`Delete ${p.name}`}>
                      <p>
                        Delete your copy of <b>{p.name}</b> from AgentArchitect? The file you added it from stays where it is.
                      </p>
                      <div>
                        <button
                          className="button danger"
                          disabled={busy}
                          onClick={() => run(() => onRemove(p)).then((ok) => ok && setConfirming(null))}
                        >
                          Delete copy
                        </button>
                        {/* Focus lands on Cancel (the safe choice), which also scrolls the question into view. */}
                        <button className="button" autoFocus onClick={() => setConfirming(null)}>
                          Cancel
                        </button>
                      </div>
                    </div>
                  ) : (
                    <>
                      <button
                        className="plan-option"
                        aria-current={p.id === selectedId}
                        onClick={() => {
                          onSelect(p.id)
                          close()
                        }}
                      >
                        <span className="plan-check" aria-hidden="true">
                          {p.id === selectedId && <Check size={15} />}
                        </span>
                        <span>
                          <span className="plan-name">{p.name}</span>
                          <span className="plan-meta">
                            {p.rooms} rooms, {p.occupancy} people
                            <span className="plan-source">{p.source === 'example' ? 'Example' : 'Added by you'}</span>
                          </span>
                        </span>
                      </button>
                      {p.source === 'example' ? (
                        <button
                          className="icon-button"
                          aria-label={`Hide example ${p.name}`}
                          title="Hide this example (you can show it again)"
                          disabled={busy}
                          onClick={() => run(() => onRemove(p))}
                        >
                          <EyeOff size={16} />
                        </button>
                      ) : (
                        <button
                          className="icon-button"
                          aria-label={`Delete ${p.name}`}
                          title="Delete this copy"
                          onClick={() => setConfirming(p.id)}
                        >
                          <Trash2 size={16} />
                        </button>
                      )}
                    </>
                  )}
                </li>
              ))}
            </ul>
          )}

          {error && (
            <p className="plan-error" role="alert">
              {error}
            </p>
          )}

          <div className="plan-footer">
            <button className="button" disabled={busy} onClick={() => fileRef.current?.click()}>
              <Plus size={16} /> Add floor plan…
            </button>
            <p className="plan-hint">
              A floor plan JSON file from your computer. Drawings (DXF, PDF, images) go through the Floor Plan Parser.
            </p>
            {hiddenExamples > 0 && (
              <button className="link" disabled={busy} onClick={() => run(onRestoreExamples)}>
                Show hidden examples ({hiddenExamples})
              </button>
            )}
          </div>

          <input
            ref={fileRef}
            type="file"
            accept=".json,application/json"
            hidden
            onChange={(e) => {
              const file = e.target.files?.[0]
              e.target.value = ''
              if (file) run(() => onAdd(file)).then((ok) => ok && close())
            }}
          />
        </div>
      )}
    </div>
  )
}
