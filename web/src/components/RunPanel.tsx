import { Check, CircleCheck, Info, Loader, Play, RotateCcw, Send, X, Square } from 'lucide-react'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { SEVERITY_ORDER, locationSpaces, severityOf } from '../plan'
import type { Agent, FloorPlan, ModelIssue, RunState, Violation } from '../types'
import { BUILDING_USES, STABILITY_LEVELS, ruleName, severityLabel, toolList, traceStep, withUnit } from '../wording'
import AgentDefinitionDialog from './AgentDefinition'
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

/** What P118's limits depend on and a drawing doesn't show. */
type BuildingFacts = Pick<FloorPlan, 'building_use' | 'fire_stability_level'>

/** For the Floor Plan Parser, which runs on a drawing instead of a floor plan. */
export interface SourceTarget {
  picker: ReactNode
  name: string | null
  /** Saves the parsed plan as a floor plan; resolves with its name. Absent in the online demo. */
  onSave?: (facts: BuildingFacts) => Promise<string>
}

interface Props {
  agent: Agent
  plan: FloorPlan
  planName: string
  source: SourceTarget | null
  run: RunState | undefined
  chain: Chain
  selectedFinding: string | null
  spaceFilter: string | null
  onRun: () => void
  onRunSource: () => void
  onSend: (text: string) => void
  /** Sends the last follow-up again after the model failed on it. */
  onRetry: () => void
  /** Only for agents the user created. */
  onDelete?: () => Promise<void>
  onStop: () => void
  onSelectFinding: (id: string) => void
  onClearSpaceFilter: () => void
  /** False in the online demo: no follow-up questions. */
  followUps?: boolean
}

type Tab = 'findings' | 'report' | 'ask'

/** Says plainly that the written answer is a saved demo answer, why, what is still live, and how to fix it. */
function DemoNotice({
  issue,
  place,
  source,
}: {
  issue: ModelIssue | null | undefined
  place: 'findings' | 'report'
  source: 'saved' | 'tools'
}) {
  if (issue?.kind === 'demo') {
    return (
      <div className="demo-notice" role="note">
        <strong>{source === 'tools' ? 'Online demo: report from the tools' : 'Online demo: a saved answer'}</strong>
        <p>
          {source === 'tools'
            ? "This demo doesn't call the model, and this plan has no saved answer, so the report was written by the app from the tool results alone. Everything in it was measured just now."
            : place === 'findings'
              ? "This demo doesn't call the model. The findings below were measured just now by the tools. The written report is a saved answer recorded for this example plan."
              : "This demo doesn't call the model. The report below is a saved answer recorded for this example plan. The findings were measured just now by the tools."}
        </p>
      </div>
    )
  }
  const text =
    source === 'tools'
      ? 'There is no saved answer for this plan, so the report was written by the app from the tool results alone. The findings and the report are current and measured, but there is no analysis by the model this time, and no follow-up questions.'
      : place === 'findings'
        ? 'The findings below were measured just now by the tools and are current. The written report is a saved answer recorded for this demo plan, not a new analysis.'
        : 'The report below is a saved answer recorded for this demo plan, not a new analysis. The findings were measured just now by the tools and are current.'
  return (
    <div className="demo-notice" role="note">
      <strong>{source === 'tools' ? "Report from the tools: the model wasn't used" : "Saved demo answer: the model wasn't used"}</strong>
      <p>
        {issue ? `${issue.title}. ${issue.detail} ` : ''}
        {text}
      </p>
      {issue?.fix && <p className="fix">To get a live answer: {issue.fix}</p>}
    </div>
  )
}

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
  const toolsOnly = run.result?.answer_source === 'tools'
  return (
    <details className="trace">
      <summary>
        <Check size={15} />
        {run.status === 'stopped'
          ? `You stopped it after ${seconds} s`
          : run.status === 'error'
          ? `Stopped after ${seconds} s`
          : toolsOnly
            ? `Ran ${tools} ${tools === 1 ? 'tool' : 'tools'} in ${seconds} s; the model wasn't reached`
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
                Measured <b>{withUnit(v.measured_value, v.rule)}</b>, limit {withUnit(v.threshold_value, v.rule)}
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
  const { agent, plan, run, chain, selectedFinding, spaceFilter, source } = props
  const result = run?.result
  const violations = result?.violations ?? []
  // Agents that find problems open on Findings; agents that build on findings open on their report.
  const findsProblems = !chain.needed && agent.tools.some((t) => t === 'p118_validator' || t === 'structural_checker')
  // The parser converts drawings; it has no findings to list.
  const hasFindings = findsProblems || chain.needed
  const [showDefinition, setShowDefinition] = useState(false)
  const [confirmDelete, setConfirmDelete] = useState(false)
  const [deleteError, setDeleteError] = useState<string | null>(null)
  const [saved, setSaved] = useState<{ name: string } | { error: string } | null>(null)
  const [saving, setSaving] = useState(false)
  const [facts, setFacts] = useState<BuildingFacts>({})
  const [draft, setDraft] = useState('')
  const endRef = useRef<HTMLDivElement>(null)

  // Which tab fits: after a run, the most useful one for this kind of agent; a selected
  // finding or a room filter shows the findings.
  const tabAfterRun = (): Tab => (run?.status === 'done' && findsProblems && violations.length ? 'findings' : 'report')
  const selectionShowsFindings = () =>
    (!!selectedFinding && !!result?.violations.some((v) => v.id === selectedFinding)) || !!spaceFilter
  const [tab, setTab] = useState<Tab>(() => (selectionShowsFindings() ? 'findings' : tabAfterRun()))

  // When the agent, the run or the selection changes, reset or switch this panel's state.
  // Done while rendering (React's "adjusting state when a prop changes"), so it takes
  // effect in the same render instead of a second one from an effect.
  const watched = { agentId: agent.id, status: run?.status, result, selectedFinding, spaceFilter }
  const [seen, setSeen] = useState(watched)
  if (
    seen.agentId !== watched.agentId ||
    seen.status !== watched.status ||
    seen.result !== watched.result ||
    seen.selectedFinding !== watched.selectedFinding ||
    seen.spaceFilter !== watched.spaceFilter
  ) {
    setSeen(watched)
    if (seen.agentId !== agent.id) {
      setConfirmDelete(false)
      setDeleteError(null)
    }
    if (seen.result !== result) setSaved(null)
    let next: Tab | null = null
    if (seen.agentId !== agent.id || seen.status !== run?.status) {
      if (run?.status === 'done') next = tabAfterRun()
      else if (!hasFindings) next = 'report'
    }
    if ((seen.selectedFinding !== selectedFinding || seen.result !== result) && selectedFinding && result?.violations.some((v) => v.id === selectedFinding)) next = 'findings'
    if (seen.spaceFilter !== spaceFilter && spaceFilter) next = 'findings'
    if (next && next !== tab) setTab(next)
  }

  useEffect(() => {
    if (tab === 'ask' && run?.messages.length) endRef.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
  }, [tab, run?.messages.length])

  const running = run?.status === 'running'
  const blocked = chain.needed && chain.available === null
  const shown = spaceFilter ? violations.filter((v) => locationSpaces(plan, v.location).includes(spaceFilter)) : violations
  const spaceName = spaceFilter
    ? plan.rooms.find((r) => r.id === spaceFilter)?.name ?? plan.corridors.find((c) => c.id === spaceFilter)?.name
    : null
  // Failed follow-ups don't use up a turn, so they aren't counted.
  const answered = run?.messages.filter((m) => m.role === 'agent' && !m.failed).length ?? 0

  const send = (text: string) => {
    const t = text.trim()
    if (!t || run?.sending) return
    props.onSend(t)
    setDraft('')
  }

  return (
    <section className="panel" id="run-panel" aria-label={`${agent.name} run`}>
      <div className="panel-head">
        <h2>{agent.name}</h2>
        <p className="goal">{agent.goal}</p>
        {agent.tools.length > 0 && <p className="uses">Uses {toolList(agent.tools)}.</p>}
        <div className="head-links">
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
          <button className="quiet-link" onClick={() => setShowDefinition(true)}>
            View definition
          </button>
          {props.onDelete && !confirmDelete && (
            <button className="quiet-link" onClick={() => setConfirmDelete(true)}>
              Delete agent
            </button>
          )}
        </div>
        {props.onDelete && confirmDelete && (
          <div className="plan-confirm agent-confirm" role="group" aria-label={`Delete ${agent.name}`}>
            <p>
              Delete <b>{agent.name}</b>? Its definition file in user_agents/ is removed. This can't be undone.
            </p>
            <div>
              <button
                className="button danger"
                onClick={() => props.onDelete!().catch((e) => setDeleteError((e as Error).message))}
              >
                Delete agent
              </button>
              <button className="button" autoFocus onClick={() => setConfirmDelete(false)}>
                Cancel
              </button>
            </div>
            {deleteError && (
              <p className="error-text" role="alert">
                {deleteError}
              </p>
            )}
          </div>
        )}
        {showDefinition && <AgentDefinitionDialog agent={agent} onClose={() => setShowDefinition(false)} />}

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

        {source && <div className="source-row">{source.picker}</div>}

        {running ? (
          <div className="run-row">
            <button className="button primary" disabled>
              <Loader size={17} className="spin" /> Running…
            </button>
            <button className="button" onClick={props.onStop}>
              <Square size={14} /> Stop
            </button>
          </div>
        ) : (
        <button className="button primary" onClick={props.onRun} disabled={blocked || (!!source && !source.name)}>
          {run ? <RotateCcw size={17} /> : <Play size={17} />}
          {source
              ? source.name
                ? `${run ? 'Parse again' : 'Parse'} ${source.name}`
                : 'Add a drawing to parse'
              : `${run ? 'Run again on' : 'Run on'} ${shortPlan(props.planName)}`}
        </button>
        )}
      </div>

      <div className="panel-body">
        {!run && (
          <div className="empty">
            {source ? (
              <>
                <h3>Nothing parsed yet</h3>
                <p>When you parse a drawing:</p>
                <ol>
                  <li>A DXF is read exactly by the DXF parser. PDFs and images are described by the vision model.</li>
                  <li>The result is drawn on the sheet as a preview.</li>
                  {source.onSave && <li>You can save it as a floor plan for the other agents to review.</li>}
                </ol>
              </>
            ) : (
              <>
                <h3>Nothing run yet on this plan</h3>
                <p>When you run {agent.name}:</p>
                <ol>
                  {agent.tools.length > 0 && <li>It measures the plan with {toolList(agent.tools)}.</li>}
                  <li>The model writes a report grounded in those measurements.</li>
                  {agent.conversational && props.followUps !== false && <li>You can ask follow-up questions about the result.</li>}
                </ol>
              </>
            )}
          </div>
        )}

        {run && <Trace run={run} />}

        {run?.status === 'stopped' && (
          <p className="stopped-note" role="status">
            You stopped this run. Nothing from it is shown. Run the agent again when you're ready.
          </p>
        )}

        {run?.status === 'error' && (
          <div className="error-box" role="alert">
            <strong>The run failed</strong>
            {result?.error || 'The agent returned no result.'}{' '}
            {result?.model_issue ? result.model_issue.fix : 'Check that the API server is running, then run again.'}
          </div>
        )}

        {source && run?.status === 'done' && result && (
          <div className="parsed">
            {result.parsed_plan ? (
              <>
                <h3>
                  Read {result.parsed_plan.rooms.length} rooms, {result.parsed_plan.corridors?.length ?? 0} corridors,{' '}
                  {result.parsed_plan.doors?.length ?? 0} doors and {result.parsed_plan.exits?.length ?? 0} exits
                </h3>
                <p>
                  {result.parsed_by === 'dxf_parser'
                    ? 'Exact geometry from the DXF file, shown on the sheet.'
                    : result.parsed_by === 'json'
                      ? 'The JSON file is already a floor plan, so it is shown on the sheet as it is.'
                      : 'Read by the model from the drawing, so check it on the sheet before relying on it.'}
                </p>
                {!source.onSave ? null : saved && 'name' in saved ? (
                  <p className="saved" role="status">
                    <CircleCheck size={16} /> Saved as <b>{saved.name}</b>. It is selected in the Floor plan menu.
                  </p>
                ) : (
                  <>
                    <p>P118's limits depend on the building, and a drawing doesn't say what it is.</p>
                    <div className="building-facts">
                      <label className="field">
                        <span>Building type</span>
                        <select
                          value={facts.building_use ?? result.parsed_plan.building_use ?? ''}
                          onChange={(e) => setFacts({ ...facts, building_use: e.target.value })}
                        >
                          <option value="">Not known</option>
                          {Object.entries(BUILDING_USES).map(([id, label]) => (
                            <option key={id} value={id}>
                              {label}
                            </option>
                          ))}
                        </select>
                      </label>
                      <label className="field">
                        <span>Fire stability level</span>
                        <select
                          value={facts.fire_stability_level ?? result.parsed_plan.fire_stability_level ?? ''}
                          onChange={(e) => setFacts({ ...facts, fire_stability_level: e.target.value })}
                        >
                          <option value="">Not known</option>
                          {STABILITY_LEVELS.map((level) => (
                            <option key={level}>{level}</option>
                          ))}
                        </select>
                      </label>
                    </div>
                    <button
                      className="button"
                      disabled={saving}
                      onClick={async () => {
                        setSaving(true)
                        try {
                          setSaved({ name: await source.onSave!(facts) })
                        } catch (e) {
                          setSaved({ error: (e as Error).message })
                        } finally {
                          setSaving(false)
                        }
                      }}
                    >
                      Save as floor plan
                    </button>
                  </>
                )}
                {saved && 'error' in saved && (
                  <p className="error-text" role="alert">
                    {saved.error}
                  </p>
                )}
              </>
            ) : (
              <div className="error-box" role="alert" style={{ margin: 0 }}>
                <strong>No usable floor plan</strong>
                {result.parse_error ?? 'The parser produced no floor plan.'}
              </div>
            )}
          </div>
        )}

        {run && result?.success && (
          <>
            <div className="tabs" role="tablist">
              {hasFindings && (
                <button role="tab" aria-selected={tab === 'findings'} onClick={() => setTab('findings')}>
                  Findings<span className="count">{violations.length}</span>
                </button>
              )}
              <button role="tab" aria-selected={tab === 'report'} onClick={() => setTab('report')}>
                Report
              </button>
              {agent.conversational && result.session_id && (
                <button role="tab" aria-selected={tab === 'ask'} onClick={() => setTab('ask')}>
                  Follow-up{answered > 0 && <span className="count">{answered}</span>}
                </button>
              )}
            </div>

            {tab === 'findings' && hasFindings && (
              <div role="tabpanel">
                {(result.cached || result.answer_source === 'tools') && (
                  <DemoNotice issue={result.model_issue} place="findings" source={result.cached ? 'saved' : 'tools'} />
                )}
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
                {(result.cached || result.answer_source === 'tools') && (
                  <DemoNotice issue={result.model_issue} place="report" source={result.cached ? 'saved' : 'tools'} />
                )}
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
                      {m.note && <p className="saved-answer-note">{m.note}</p>}
                      {m.role === 'agent' ? <Markdown text={m.text} /> : m.text}
                      {m.retry && i === run.messages.length - 1 && !run.sending && (
                        <button className="button retry" onClick={props.onRetry}>
                          <RotateCcw size={16} /> Retry
                        </button>
                      )}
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
