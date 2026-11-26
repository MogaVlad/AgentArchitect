import { Loader, Send } from 'lucide-react'
import { useEffect, useState } from 'react'
import * as api from '../api'
import type { FloorPlan, Template } from '../types'

interface Props {
  plan: FloorPlan | null
}

/** Plain prompting, the way many engineers use AI today: a template, pasted data, raw text back. */
export default function LegacyView({ plan }: Props) {
  const [templates, setTemplates] = useState<Template[]>([])
  const [name, setName] = useState('')
  const [text, setText] = useState('')
  const [data, setData] = useState('')
  const [sending, setSending] = useState(false)
  const [answer, setAnswer] = useState<{ response: string; failed: boolean } | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    api
      .getTemplates()
      .then((t) => {
        setTemplates(t)
        setName((n) => n || t.find((x) => x.name === 'v1_check_egress')?.name || t[0]?.name || '')
      })
      .catch((e) => setError(String(e.message ?? e)))
  }, [])

  useEffect(() => {
    if (!name) return
    setAnswer(null)
    api
      .getTemplate(name)
      .then((t) => setText(t.text))
      .catch((e) => setError(String(e.message ?? e)))
  }, [name])

  const send = async () => {
    setSending(true)
    setError(null)
    setAnswer(null)
    try {
      setAnswer(await api.runTemplate(name, data))
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setSending(false)
    }
  }

  return (
    <section className="learn-view" aria-labelledby="legacy-title">
      <header className="learn-head">
        <h2 id="legacy-title">Plain prompting</h2>
        <p>
          How many engineers use AI today: pick a prompt template, paste the data in, get raw text back. No tool measures
          anything, the answer isn't structured, and a follow-up means sending everything again. Try it, then run the
          matching agent on the same plan to see the difference.
        </p>
      </header>

      <div className="learn-body">
        <label className="field">
          <span>Prompt template</span>
          <select value={name} onChange={(e) => setName(e.target.value)}>
            {templates.map((t) => (
              <option key={t.name} value={t.name}>
                {t.title} ({t.name})
              </option>
            ))}
          </select>
        </label>
        <details className="template-text">
          <summary>Show the template</summary>
          <pre>{text}</pre>
        </details>

        <label className="field">
          <span>Data to paste into the template</span>
          <textarea
            rows={8}
            value={data}
            onChange={(e) => setData(e.target.value)}
            placeholder="Paste floor plan data, violations or notes here"
          />
        </label>
        <div className="row">
          <button className="button" disabled={!plan} onClick={() => plan && setData(JSON.stringify(plan, null, 2))}>
            Paste the current floor plan
          </button>
          <button className="button primary inline" disabled={!data.trim() || !name || sending} onClick={send}>
            {sending ? <Loader size={16} className="spin" /> : <Send size={16} />} {sending ? 'Waiting for the model…' : 'Send to the model'}
          </button>
        </div>

        {error && (
          <p className="error-text" role="alert">
            {error}
          </p>
        )}

        {answer && (
          <section className="raw-answer" aria-live="polite">
            <h3>Raw response</h3>
            {answer.failed ? (
              <p className="error-text">The model couldn't be reached: {answer.response}</p>
            ) : (
              <pre>{answer.response}</pre>
            )}
          </section>
        )}
      </div>
    </section>
  )
}
