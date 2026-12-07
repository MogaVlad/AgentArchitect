import { ClipboardPaste, Loader, Play, Send } from 'lucide-react'
import { useEffect, useState } from 'react'
import * as api from '../api'
import type { Comparison, FloorPlan, ModelIssue, Template } from '../types'
import TemplateText from './TemplateText'

interface Props {
  plan: FloorPlan | null
  /** Template to start on, e.g. when coming from "Prompt or agent". */
  initialTemplate?: string | null
  onOpenAgent: (agentId: string) => void
}

type Answer = { response: string; failed: boolean; saved?: boolean; model_issue?: ModelIssue | null }

/** Plain prompting, the way many engineers use AI today: a template, pasted data, raw text back. */
export default function LegacyView({ plan, initialTemplate, onOpenAgent }: Props) {
  const [templates, setTemplates] = useState<Template[]>([])
  const [pairs, setPairs] = useState<Comparison[]>([])
  const [name, setName] = useState(initialTemplate ?? '')
  const [text, setText] = useState('')
  const [data, setData] = useState('')
  const [sending, setSending] = useState(false)
  const [answer, setAnswer] = useState<Answer | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    api
      .getTemplates()
      .then((t) => {
        setTemplates(t)
        setName((n) => n || t.find((x) => x.name === 'v1_check_egress')?.name || t[0]?.name || '')
      })
      .catch((e) => setError(String(e.message ?? e)))
    // Which agent does each template's job; used for "Run the matching agent".
    api.getComparisons().then(setPairs).catch(() => setPairs([]))
  }, [])

  // Switching template clears the previous answer: it belonged to the other template.
  const chooseTemplate = (next: string) => {
    if (next === name) return
    setAnswer(null)
    setName(next)
  }

  useEffect(() => {
    if (!name) return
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

  const matching = pairs.find((p) => p.template.name === name)?.agent
  const current = templates.find((t) => t.name === name)
  // Templates in pipeline order, numbered like the agent that does the same job.
  const stepOf = (t: Template) => pairs.find((p) => p.template.name === t.name)?.agent.pipeline_step ?? null
  const ordered = [...templates].sort((a, b) => (stepOf(a) ?? 99) - (stepOf(b) ?? 99))

  return (
    <section className="learn-view" aria-labelledby="legacy-title">
      <header className="learn-head">
        <div className="learn-head-inner">
          <span className="kicker">Learn the difference</span>
          <h2 id="legacy-title">Plain prompting</h2>
          <p>
            How many engineers use AI today: pick a prompt template, paste the data in, get raw text back. No tool
            measures anything, the answer isn't structured, and a follow-up means sending everything again. Try it, then
            run the matching agent on the same plan to see the difference.
          </p>
          <div className="job-picker" role="group" aria-label="Prompt template">
            {ordered.map((t, i) => (
              <button key={t.name} className="job-button" aria-pressed={t.name === name} onClick={() => chooseTemplate(t.name)}>
                <span className="step" aria-hidden="true">
                  {stepOf(t) ?? i + 1}
                </span>
                {t.title}
              </button>
            ))}
          </div>
        </div>
      </header>

      <div className="learn-body">
        <div className="prompt-steps">
          <section className="prompt-step" aria-labelledby="step-template">
            <h3 id="step-template" className="step-title">
              <span className="step" aria-hidden="true">
                1
              </span>
              The template
              {current && <code className="file-tag">{current.name}.md</code>}
            </h3>
            <p className="step-hint">Written once, reused by copy and paste. Your data replaces the marked slot.</p>
            <TemplateText text={text} className="scroll" />
          </section>

          <section className="prompt-step" aria-labelledby="step-data">
            <h3 id="step-data" className="step-title">
              <span className="step" aria-hidden="true">
                2
              </span>
              <label htmlFor="legacy-data">Your data</label>
            </h3>
            <p className="step-hint">Paste floor plan data, findings or notes, the way you would into a chat window.</p>
            <textarea
              id="legacy-data"
              className="data-box"
              value={data}
              onChange={(e) => setData(e.target.value)}
              placeholder="Paste floor plan data, findings or notes here"
              spellCheck={false}
            />
            <div className="data-actions">
              <button className="button" disabled={!plan} onClick={() => plan && setData(JSON.stringify(plan, null, 2))}>
                <ClipboardPaste size={16} aria-hidden="true" />
                {plan ? `Paste ${plan.name}` : 'Paste the current floor plan'}
              </button>
              <span className="char-count">{data.length ? `${data.length.toLocaleString()} characters` : 'Nothing pasted yet'}</span>
            </div>
          </section>
        </div>

        <section className="prompt-step answer-step" aria-labelledby="step-answer">
          <div className="answer-head">
            <h3 id="step-answer" className="step-title">
              <span className="step" aria-hidden="true">
                3
              </span>
              The answer
            </h3>
            <button className="button primary inline" disabled={!data.trim() || !name || sending} onClick={send}>
              {sending ? <Loader size={16} className="spin" /> : <Send size={16} />}{' '}
              {sending ? 'Waiting for the model…' : 'Send to the model'}
            </button>
          </div>

          {error && (
            <div className="error-box" role="alert">
              <strong>Couldn't send the prompt</strong>
              {error}
            </div>
          )}

          <div aria-live="polite">
            {answer?.failed ? (
              <div className="error-box" role="alert">
                <strong>{answer.model_issue?.title ?? "The model didn't answer"}</strong>
                {answer.model_issue?.detail}
                {answer.model_issue?.fix && <p className="fix">To fix it: {answer.model_issue.fix}</p>}
              </div>
            ) : answer ? (
              <>
                {answer.saved && (
                  <p className="saved-answer-note">
                    {answer.model_issue ? (
                      <>
                        <b>Saved answer, the model wasn't used:</b> {answer.model_issue.title}. {answer.model_issue.detail} This
                        answer was recorded earlier for this example plan.
                      </>
                    ) : (
                      <>
                        <b>Online demo:</b> a saved answer recorded for this example plan. The demo doesn't call the model.
                      </>
                    )}
                  </p>
                )}
                <pre className="raw-text">{answer.response}</pre>
              </>
            ) : (
              !sending && (
                <p className="answer-empty">
                  The answer comes back as plain text: nothing is drawn on the plan, there's no score, and nothing was
                  measured.
                </p>
              )
            )}
          </div>

          {matching && (
            <div className="next-step">
              <p>
                <b>Same job as an agent:</b> {matching.name} measures the plan with its tools, returns findings you can see on
                the drawing and answers follow-up questions.
              </p>
              <button className="button" onClick={() => onOpenAgent(matching.id)}>
                <Play size={16} aria-hidden="true" /> Open {matching.name}
              </button>
            </div>
          )}
        </section>
      </div>
    </section>
  )
}
