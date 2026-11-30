import { Check, ChevronDown, EyeOff, Plus, Trash2 } from 'lucide-react'
import { useEffect, useId, useRef, useState, type ReactNode } from 'react'

export interface PickerItem {
  id: string
  name: string
  meta: string
  tag: string
  /** "delete" removes the app's copy (asks first); "hide" is reversible and needs no question. */
  removal: 'delete' | 'hide'
}

interface Props {
  label: string
  items: PickerItem[]
  selectedId: string | null
  placeholder: string
  emptyText: string
  addLabel: string
  hint: string
  accept: string
  deleteQuestion: (item: PickerItem) => ReactNode
  onSelect: (id: string) => void
  /** Resolves when the file was added; rejects with a message for the user. */
  onAdd: (file: File) => Promise<void>
  onRemove: (item: PickerItem) => Promise<void>
  /** Extra controls under the add button (e.g. "Show hidden examples"). */
  footer?: (run: (fn: () => Promise<void>) => void, busy: boolean) => ReactNode
  className?: string
  /** The online demo: pick only; no adding or removing. */
  readOnlyNote?: string
}

/** A dropdown of files the app keeps: pick one, add one from disk, remove ones you don't need. */
export default function FilePicker(props: Props) {
  const { label, items, selectedId, placeholder, emptyText } = props
  const [open, setOpen] = useState(false)
  const [confirming, setConfirming] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const rootRef = useRef<HTMLDivElement>(null)
  const triggerRef = useRef<HTMLButtonElement>(null)
  const fileRef = useRef<HTMLInputElement>(null)
  const panelId = useId()
  const current = items.find((p) => p.id === selectedId)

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
    <div className={`plan-picker ${props.className ?? ''}`} ref={rootRef}>
      <span id={`${panelId}-label`}>{label}</span>
      <button
        ref={triggerRef}
        className="plan-trigger"
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-controls={panelId}
        aria-labelledby={`${panelId}-label ${panelId}-value`}
        onClick={() => (open ? close() : setOpen(true))}
      >
        <span id={`${panelId}-value`}>{current?.name ?? (items.length ? placeholder : emptyText)}</span>
        <ChevronDown size={16} aria-hidden="true" />
      </button>

      {open && (
        <div className="plan-panel" id={panelId} role="dialog" aria-label={label}>
          {items.length === 0 ? (
            <p className="plan-empty">{emptyText}</p>
          ) : (
            <ul className="plan-list">
              {items.map((p) => (
                <li key={p.id} className={p.id === selectedId ? 'current' : ''}>
                  {confirming === p.id ? (
                    <div className="plan-confirm" role="group" aria-label={`Delete ${p.name}`}>
                      <p>{props.deleteQuestion(p)}</p>
                      <div>
                        <button
                          className="button danger"
                          disabled={busy}
                          onClick={() => run(() => props.onRemove(p)).then((ok) => ok && setConfirming(null))}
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
                          props.onSelect(p.id)
                          close()
                        }}
                      >
                        <span className="plan-check" aria-hidden="true">
                          {p.id === selectedId && <Check size={15} />}
                        </span>
                        <span>
                          <span className="plan-name">{p.name}</span>
                          <span className="plan-meta">
                            {p.meta}
                            <span className="plan-source">{p.tag}</span>
                          </span>
                        </span>
                      </button>
                      {props.readOnlyNote ? null : p.removal === 'hide' ? (
                        <button
                          className="icon-button"
                          aria-label={`Hide ${p.name}`}
                          title="Hide (you can show it again)"
                          disabled={busy}
                          onClick={() => run(() => props.onRemove(p))}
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

          {props.readOnlyNote ? (
            <div className="plan-footer">
              <p className="plan-hint">{props.readOnlyNote}</p>
            </div>
          ) : (
            <div className="plan-footer">
              <button className="button" disabled={busy} onClick={() => fileRef.current?.click()}>
                <Plus size={16} /> {props.addLabel}
              </button>
              <p className="plan-hint">{props.hint}</p>
              {props.footer?.((fn) => void run(fn), busy)}
            </div>
          )}

          <input
            ref={fileRef}
            type="file"
            accept={props.accept}
            hidden
            onChange={(e) => {
              const file = e.target.files?.[0]
              e.target.value = ''
              if (file) run(() => props.onAdd(file)).then((ok) => ok && close())
            }}
          />
        </div>
      )}
    </div>
  )
}
