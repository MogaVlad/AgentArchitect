import { Loader, Plus, X } from 'lucide-react'
import { useEffect, useState } from 'react'
import * as api from '../api'
import type { Agent, NewAgent, ToolInfo } from '../types'

// Only the types the app fills when the agent runs (api/app.py _build_inputs).
const INPUT_TYPES = ['json', 'string']
const OUTPUT_TYPES = ['string', 'number', 'boolean', 'array', 'object', 'json']

interface Props {
  onCancel: () => void
  /** Called with the saved agent; `run` is true for "Save and run". */
  onSaved: (agent: Agent, run: boolean) => void
}

const blankInput = () => ({ name: '', type: 'string', description: '', required: true })
const blankOutput = () => ({ name: '', type: 'json', description: '' })

/** Build your own agent: what it does, what it takes and returns, its rules and tools. */
export default function AgentBuilder({ onCancel, onSaved }: Props) {
  const [tools, setTools] = useState<ToolInfo[]>([])
  const [form, setForm] = useState<NewAgent>({
    name: '',
    category: 'Custom',
    goal: '',
    conversation_guidelines: '',
    inputs: [{ name: 'parsed_plan', type: 'json', description: 'Structured floor plan JSON (rooms, corridors, doors, exits)', required: true }],
    constraints: [''],
    outputs: [{ name: 'findings', type: 'json', description: '' }],
    tools: [],
  })
  const [saving, setSaving] = useState<'save' | 'run' | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    api.getTools().then(setTools).catch((e) => setError(String(e.message ?? e)))
  }, [])

  const set = <K extends keyof NewAgent>(k: K, v: NewAgent[K]) => setForm((f) => ({ ...f, [k]: v }))
  const setRow = <K extends 'inputs' | 'outputs'>(k: K, i: number, patch: Partial<NewAgent[K][number]>) =>
    setForm((f) => ({ ...f, [k]: f[k].map((row, j) => (j === i ? { ...row, ...patch } : row)) }))

  const save = async (run: boolean) => {
    setSaving(run ? 'run' : 'save')
    setError(null)
    try {
      onSaved(await api.createAgent(form), run)
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setSaving(null)
    }
  }

  return (
    <section className="learn-view builder" aria-labelledby="builder-title">
      <header className="learn-head">
        <h2 id="builder-title">New agent</h2>
        <p>
          Package a check you repeat into an agent: say what it does, what it takes and returns, the rules it must follow
          and which tools do the measuring. It's saved to <code>user_agents/</code> and appears under Your agents.
        </p>
      </header>

      <form
        className="learn-body builder-form"
        onSubmit={(e) => {
          e.preventDefault()
          save(true)
        }}
      >
        <fieldset>
          <legend>About the agent</legend>
          <label className="field">
            <span>Name</span>
            <input value={form.name} onChange={(e) => set('name', e.target.value)} placeholder="Door Width Auditor" required />
          </label>
          <label className="field">
            <span>Category</span>
            <input value={form.category} onChange={(e) => set('category', e.target.value)} />
          </label>
          <label className="field">
            <span>What it does</span>
            <textarea
              rows={2}
              value={form.goal}
              onChange={(e) => set('goal', e.target.value)}
              placeholder="Audit every door and exit in a floor plan against P118 minimum widths."
              required
            />
            <small>Agents must be about civil engineering; off-topic agents are refused.</small>
          </label>
          <label className="field">
            <span>Instructions for the model</span>
            <textarea
              rows={3}
              value={form.conversation_guidelines}
              onChange={(e) => set('conversation_guidelines', e.target.value)}
              placeholder="Use only the P118 validator's results. For each narrow door give its id, measured width, required width and article."
              required
            />
          </label>
        </fieldset>

        <fieldset>
          <legend>Inputs</legend>
          <p className="fieldset-hint">
            Inputs receive the selected floor plan, or the Egress Validator's findings when the input's name contains "violation".
          </p>
          {form.inputs.map((row, i) => (
            <div className="builder-row" key={i}>
              <input aria-label={`Input ${i + 1} name`} value={row.name} placeholder="name" onChange={(e) => setRow('inputs', i, { name: e.target.value })} />
              <select aria-label={`Input ${i + 1} type`} value={row.type} onChange={(e) => setRow('inputs', i, { type: e.target.value })}>
                {INPUT_TYPES.map((t) => (
                  <option key={t}>{t}</option>
                ))}
              </select>
              <input
                aria-label={`Input ${i + 1} description`}
                value={row.description}
                placeholder="description"
                onChange={(e) => setRow('inputs', i, { description: e.target.value })}
              />
              <label className="check">
                <input type="checkbox" checked={row.required} onChange={(e) => setRow('inputs', i, { required: e.target.checked })} /> Required
              </label>
              <button type="button" className="icon-button" aria-label={`Remove input ${i + 1}`} onClick={() => set('inputs', form.inputs.filter((_, j) => j !== i))}>
                <X size={16} />
              </button>
            </div>
          ))}
          <button type="button" className="quiet-link add" onClick={() => set('inputs', [...form.inputs, blankInput()])}>
            <Plus size={14} /> Add input
          </button>
        </fieldset>

        <fieldset>
          <legend>Rules it must follow</legend>
          {form.constraints.map((c, i) => (
            <div className="builder-row single" key={i}>
              <input
                aria-label={`Rule ${i + 1}`}
                value={c}
                placeholder="Minimum door width 0.9 m for rooms and 1.2 m for exits (P118 Art. 3.6.11)"
                onChange={(e) => set('constraints', form.constraints.map((x, j) => (j === i ? e.target.value : x)))}
              />
              <button type="button" className="icon-button" aria-label={`Remove rule ${i + 1}`} onClick={() => set('constraints', form.constraints.filter((_, j) => j !== i))}>
                <X size={16} />
              </button>
            </div>
          ))}
          <button type="button" className="quiet-link add" onClick={() => set('constraints', [...form.constraints, ''])}>
            <Plus size={14} /> Add rule
          </button>
        </fieldset>

        <fieldset>
          <legend>Outputs</legend>
          {form.outputs.map((row, i) => (
            <div className="builder-row outputs" key={i}>
              <input aria-label={`Output ${i + 1} name`} value={row.name} placeholder="name" onChange={(e) => setRow('outputs', i, { name: e.target.value })} />
              <select aria-label={`Output ${i + 1} type`} value={row.type} onChange={(e) => setRow('outputs', i, { type: e.target.value })}>
                {OUTPUT_TYPES.map((t) => (
                  <option key={t}>{t}</option>
                ))}
              </select>
              <input
                aria-label={`Output ${i + 1} description`}
                value={row.description}
                placeholder="description"
                onChange={(e) => setRow('outputs', i, { description: e.target.value })}
              />
              <button type="button" className="icon-button" aria-label={`Remove output ${i + 1}`} onClick={() => set('outputs', form.outputs.filter((_, j) => j !== i))}>
                <X size={16} />
              </button>
            </div>
          ))}
          <button type="button" className="quiet-link add" onClick={() => set('outputs', [...form.outputs, blankOutput()])}>
            <Plus size={14} /> Add output
          </button>
        </fieldset>

        <fieldset>
          <legend>Tools it can use</legend>
          <div className="tool-list">
            {tools.map((t) => (
              <label key={t.id} className="tool-option">
                <input
                  type="checkbox"
                  checked={form.tools.includes(t.id)}
                  onChange={(e) => set('tools', e.target.checked ? [...form.tools, t.id] : form.tools.filter((x) => x !== t.id))}
                />
                <span>
                  <b>{t.name}</b>
                  <span>{t.description}</span>
                </span>
              </label>
            ))}
          </div>
        </fieldset>

        {error && (
          <div className="error-box" role="alert" style={{ margin: '0 0 16px' }}>
            <strong>The agent can't be saved yet</strong>
            {error}
          </div>
        )}

        <div className="row builder-actions">
          <button type="button" className="button" onClick={onCancel}>
            Cancel
          </button>
          <button type="button" className="button" disabled={!!saving} onClick={() => save(false)}>
            {saving === 'save' && <Loader size={16} className="spin" />} Save agent
          </button>
          <button type="submit" className="button primary inline" disabled={!!saving}>
            {saving === 'run' && <Loader size={16} className="spin" />} Save and run
          </button>
        </div>
      </form>
    </section>
  )
}
