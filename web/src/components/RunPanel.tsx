import { Check, CircleCheck, Info, Loader, Play, RotateCcw, Send, X } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { SEVERITY_ORDER, locationSpaces, severityOf } from '../plan'
import type { Agent, FloorPlan, RunState, Violation } from '../types'
import { formatNumber, ruleName, ruleUnit, severityLabel, toolList, traceStep } from '../wording'
import Markdown from './Markdown'
import { SeverityIcon } from './SeverityShape'

// Starter questions for the built-in agents.
const SUGGESTIONS: Record<string, string[]> = {
  floor_plan_parser: ['How confident are you in the occupancy estimates?'],
  egress_validator: ['Which violation is the most critical and why?', 'Are there any borderline cases I should know about?'],
  evacuation_diagnoser: ['What would happen in a real fire scenario?'],
  exit_placement_advisor: ["What's the estimated cost for proposal 1?"],
}

export interface Chain {
  needed: boolean
  sourceName: string
  available: number | null // findings available from the source run, null when it hasn't run
}

interface Props {
  agent: Agent
  plan: FloorPlan
  run: RunState | undefined
  chain: Chain
  selectedFinding: string | null
  spaceFilter: string | null
  onRun: () => void
  onRunSource: () => void
  onSend: (text: string) => void
  onSelectFinding: (id: string) => void
  onClearSpaceFilter: () => void
}

type Tab = 'findings' | 'report' | 'ask'

function Trace({ run }: { run: RunState }) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    if (run.status !== 'running') return
    const t = setInterval(() => setNow(Date.now()), 250)
    return () => clearInterval(t)
  }, [run.status])
  const seconds = (((run.finishedAt ?? now) - run.startedAt) / 1000).toFixed(1)
  const steps = run.trace.filter((s) => s !== 'Done').map(traceStep)
  const list = (
    <ol>
      {steps.map((s, i) => {
        const current = run.status === 'running' && i === steps.length - 1
        return (
          <li key={i} className={current ? 'current' : ''}>
            {current ? <Loader size={15} /> : <Check size={15} />}
            {s}
            {current && <span className="elapsed">{seconds} s</span>}
          </li>
        )
      })}
      {run.status === 'running' && steps.length === 0 && (
        <li className="current">
          <Loader size={15} /> Starting
        </li>
      )}
    </ol>
  )
  if (run.status === 'running') {
    return (
      <div className="trace" aria-live="polite">
        {list}
      </div>
    )
  }
  // Finished: one summary line, details on demand.
  const tools = run.trace.filter((s) => s.startsWith('Running tool:')).length
  const usedModel = run.trace.some((s) => s.startsWith('Calling LLM'))
  const cached = run.trace.some((s) => s.startsWith('Loaded cached'))
  return (
    <details className="trace">
      <summary>
        <Check size={15} />
        {run.status === 'error'
          ? `Stopped after ${seconds} s`
          : `Ran ${tools} ${tools === 1 ? 'tool' : 'tools'}${usedModel ? ' and the model' : ''} in ${seconds} s`}
        {cached && ', using a saved answer'}
      </summary>
      {list}
    </details>
  )
}

function Finding({ v, plan, pressed, onSelect }: { v: Violation; plan: FloorPlan; pressed: boolean; onSelect: () => void }) {
  const ref = useRef<HTMLButtonElement>(null)
  useEffect(() => {
    if (pressed) ref.current?.scrollIntoView({ block: 'nearest', behavior: 'smooth' })
  }, [pressed])
  const sev = severityOf(v)
  const spaces = locationSpaces(plan, v.location)
  const spaceName = spaces
    .map((id) => plan.rooms.find((r) => r.id === id)?.name ?? plan.corridors.find((c) => c.id === id)?.name)
    .filter(Boolean)
    .join(', ')
  const unit = ruleUnit(v.rule)
  return (
    <li>
      <button ref={ref} className="finding" aria-pressed={pressed} onClick={onSelect}>
        <SeverityIcon severity={sev} />
        <span>
          <span className="title">
            {ruleName(v.rule)}
            <span className="where">{spaceName || (v.location === 'building' ? 'Whole building' : v.location)}</span>
          </span>
          <span className="desc">{v.description}</span>
          <span className="figures">
            {v.measured_value !== undefined && v.threshold_value !== undefined && (
              <span>
                Measured <b>{formatNumber(v.measured_value)}{unit && ` ${unit}`}</b>, limit {formatNumber(v.threshold_value)}
                {unit && ` ${unit}`}
              </span>
            )}
            {v.article && <span>{v.article}</span>}
            <span>{v.id}</span>
          </span>
        </span>
      </button>
    </li>
  )
}

export default function RunPanel(props: Props) {
  const { agent, plan, run, chain, selectedFinding, spaceFilter } = props
  const result = run?.result
  const violations = result?.violations ?? []
  // Agents that find problems open on Findings; agents that build on findings open on their report.
  const findsProblems = !chain.needed && agent.tools.some((t) => t === 'p118_validator' || t === 'structural_checker')
  const [tab, setTab] = useState<Tab>('report')
  const [draft, setDraft] = useState('')
  const endRef = useRef<HTMLDivElement>(null)

  // After a run finishes, open the most useful tab for this kind of agent.
  useEffect(() => {
    if (run?.status === 'done') setTab(findsProblems && violations.length ? 'findings' : 'report')
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [run?.status, agent.id])

  useEffect(() => {
    if (selectedFinding && result?.violations.some((v) => v.id === selectedFinding)) setTab('findings')
  }, [selectedFinding, result])

  useEffect(() => {
    if (spaceFilter) setTab('findings')
  }, [spaceFilter])

  useEffect(() => {
    if (tab === 'ask' && run?.messages.length) endRef.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
  }, [tab, run?.messages.length])

  const running = run?.status === 'running'
  const blocked = chain.needed && chain.available === null
  const shown = spaceFilter ? violations.filter((v) => locationSpaces(plan, v.location).includes(spaceFilter)) : violations
  const spaceName = spaceFilter
    ? plan.rooms.find((r) => r.id === spaceFilter)?.name ?? plan.corridors.find((c) => c.id === spaceFilter)?.name
    : null

  const send = (text: string) => {
    const t = text.trim()
    if (!t || run?.sending) return
    props.onSend(t)
    setDraft('')
  }

  return (
    <section className="panel" aria-label={`${agent.name} run`}>
      <div className="panel-head">
        <h2>{agent.name}</h2>
        <p className="goal">{agent.goal}</p>
        {agent.tools.length > 0 && <p className="uses">Uses {toolList(agent.tools)}.</p>}
        {agent.constraints.length > 0 && (
          <details className="rules">
            <summary>Rules it follows ({agent.constraints.length})</summary>
            <ul>
              {agent.constraints.map((c, i) => (
                <li key={i}>{c}</li>
              ))}
            </ul>
          </details>
        )}

        {chain.needed && (
          <div className={`needs${blocked ? '' : ' ready'}`}>
            {blocked ? <Info size={16} /> : <CircleCheck size={16} color="var(--action)" />}
            <span>
              {blocked ? (
                <>
                  Works from the findings of {chain.sourceName}.{' '}
                  <button className="link" onClick={props.onRunSource}>
                    Run {chain.sourceName} first
                  </button>
                </>
              ) : (
                <>
                  Uses the {chain.available} findings from your {chain.sourceName} run.
                </>
              )}
            </span>
          </div>
        )}

        <button className="button primary" onClick={props.onRun} disabled={running || blocked}>
          {running ? <Loader size={17} className="spin" /> : run ? <RotateCcw size={17} /> : <Play size={17} />}
          {running ? 'Running…' : run ? `Run again on ${shortPlan(plan.name)}` : `Run on ${shortPlan(plan.name)}`}
        </button>
      </div>

      <div className="panel-body">
        {!run && (
          <div className="empty">
            <h3>Nothing run yet on this plan</h3>
            <p>When you run {agent.name}:</p>
            <ol>
              {agent.tools.length > 0 && <li>It measures the plan with {toolList(agent.tools)}.</li>}
              <li>The model writes a report grounded in those measurements.</li>
              {agent.conversational && <li>You can ask follow-up questions about the result.</li>}
            </ol>
          </div>
        )}

        {run && <Trace run={run} />}

        {run?.status === 'error' && (
          <div className="error-box" role="alert">
            <strong>The run failed</strong>
            {result?.error || 'The agent returned no result.'} Check that the API server is running, then run again.
          </div>
        )}

        {run && result?.success && (
          <>
            <div className="tabs" role="tablist">
              <button role="tab" aria-selected={tab === 'findings'} onClick={() => setTab('findings')}>
                Findings<span className="count">{violations.length}</span>
              </button>
              <button role="tab" aria-selected={tab === 'report'} onClick={() => setTab('report')}>
                Report
              </button>
              {agent.conversational && result.session_id && (
                <button role="tab" aria-selected={tab === 'ask'} onClick={() => setTab('ask')}>
                  Follow-up{run.messages.length > 0 && <span className="count">{run.messages.length / 2 | 0}</span>}
                </button>
              )}
            </div>

            {tab === 'findings' && (
              <div role="tabpanel">
                {violations.length === 0 ? (
                  <div className="empty">
                    <h3>No findings</h3>
                    <p>The tools found nothing that breaks P118 on this plan.</p>
                  </div>
                ) : (
                  <>
                    <div className="tally">
                      {SEVERITY_ORDER.map((s) => {
                        const n = violations.filter((v) => severityOf(v) === s).length
                        return n ? (
                          <span key={s}>
                            <SeverityIcon severity={s} /> <b>{n}</b> {severityLabel[s].toLowerCase()}
                          </span>
                        ) : null
                      })}
                    </div>
                    {spaceFilter && (
                      <div className="needs ready" style={{ margin: '12px 20px' }}>
                        <span style={{ flex: 1 }}>
                          {shown.length ? `${shown.length} in ${spaceName}` : `No findings in ${spaceName}`}
                        </span>
                        <button className="link" onClick={props.onClearSpaceFilter} aria-label="Show all findings">
                          <X size={15} /> Show all
                        </button>
                      </div>
                    )}
                    <ul className="findings">
                      {shown.map((v) => (
                        <Finding
                          key={`${v.id}-${v.rule}`}
                          v={v}
                          plan={plan}
                          pressed={v.id === selectedFinding}
                          onSelect={() => props.onSelectFinding(v.id)}
                        />
                      ))}
                    </ul>
                  </>
                )}
              </div>
            )}

            {tab === 'report' && (
              <div role="tabpanel">
                <Markdown text={result.response} />
              </div>
            )}

            {tab === 'ask' && (
              <div role="tabpanel" className="chat">
                <div className="messages" aria-live="polite">
                  {run.messages.length === 0 && (
                    <p className="empty" style={{ padding: '12px 0' }}>
                      Ask about this result. The agent keeps the plan, the tool measurements and its report in mind.
                    </p>
                  )}
                  {run.messages.map((m, i) => (
                    <div key={i} className={`msg ${m.role}${m.failed ? ' failed' : ''}`}>
                      <span className="who">{m.role === 'user' ? 'You' : agent.name}</span>
                      {m.role === 'agent' ? <Markdown text={m.text} /> : m.text}
                    </div>
                  ))}
                  {run.sending && (
                    <div className="msg agent">
                      <span className="who">{agent.name}</span>
                      <Loader size={15} className="spin" /> Thinking
                    </div>
                  )}
                  <div ref={endRef} />
                </div>
                {run.messages.length === 0 && (SUGGESTIONS[agent.id] ?? []).length > 0 && (
                  <div className="suggestions">
                    {SUGGESTIONS[agent.id].map((q) => (
                      <button key={q} onClick={() => send(q)}>
                        {q}
                      </button>
                    ))}
                  </div>
                )}
                <form
                  className="composer"
                  onSubmit={(e) => {
                    e.preventDefault()
                    send(draft)
                  }}
                >
                  <label className="visually-hidden" htmlFor="followup">
                    Follow-up question
                  </label>
                  <textarea
                    id="followup"
                    rows={1}
                    value={draft}
                    placeholder="Ask about a finding, a room or a fix"
                    disabled={run.sending || run.turnsLeft === 0}
                    onChange={(e) => setDraft(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter' && !e.shiftKey) {
                        e.preventDefault()
                        send(draft)
                      }
                    }}
                  />
                  <button className="button" type="submit" disabled={!draft.trim() || run.sending || run.turnsLeft === 0}>
                    <Send size={16} /> Send
                  </button>
                  <span className="hint">
                    {run.turnsLeft === 0
                      ? 'This conversation is full. Run the agent again to start a new one.'
                      : `${run.turnsLeft} follow-ups left. Enter sends, Shift+Enter adds a line.`}
                  </span>
                </form>
              </div>
            )}
          </>
        )}
      </div>
    </section>
  )
}

const shortPlan = (name: string) => name.split(/\s+[—–-]\s+/)[0]
