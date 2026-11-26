import { Moon, Sun } from 'lucide-react'
import { useCallback, useEffect, useMemo, useState } from 'react'
import * as api from './api'
import AgentRail from './components/AgentRail'
import PlanPicker from './components/PlanPicker'
import PlanView from './components/PlanView'
import RunPanel, { type Chain } from './components/RunPanel'
import type { Agent, CheckedBy, PlanDetail, PlanSummary, RunState } from './types'

const SOURCE_AGENT = 'egress_validator' // its findings feed the agents that take a violations input
const MAX_TURNS = 10

type Theme = 'blueprint' | 'drafting'

function Brand() {
  return (
    <div className="brand">
      <svg viewBox="0 0 32 32" aria-hidden="true">
        <path d="M5 5h22v22H5z" fill="none" stroke="currentColor" strokeWidth="2.4" />
        <path d="M16 5v9h11" fill="none" stroke="currentColor" strokeWidth="2.4" />
        <path d="M5 19h6" fill="none" stroke="var(--action)" strokeWidth="3.4" />
      </svg>
      AgentArchitect
    </div>
  )
}

export default function App() {
  const [theme, setTheme] = useState<Theme>(() => (localStorage.getItem('aa-theme') as Theme) || 'blueprint')
  const [plans, setPlans] = useState<PlanSummary[]>([])
  const [hiddenExamples, setHiddenExamples] = useState(0)
  const [agents, setAgents] = useState<Agent[]>([])
  const [planId, setPlanId] = useState<string | null>(() => localStorage.getItem('aa-plan'))
  const [planDetail, setPlanDetail] = useState<PlanDetail | null>(null)
  const [agentId, setAgentId] = useState<string>('egress_validator')
  const [runs, setRuns] = useState<Record<string, RunState>>({}) // key: `${planId}:${agentId}`
  const [selectedFinding, setSelectedFinding] = useState<string | null>(null)
  const [spaceFilter, setSpaceFilter] = useState<string | null>(null)
  const [loadError, setLoadError] = useState<string | null>(null)

  useEffect(() => {
    document.documentElement.dataset.theme = theme
    localStorage.setItem('aa-theme', theme)
  }, [theme])

  const [attempt, setAttempt] = useState(0)
  useEffect(() => {
    Promise.all([api.getPlans(), api.getAgents()])
      .then(([p, a]) => {
        setLoadError(null)
        setPlans(p.plans)
        setHiddenExamples(p.hidden_examples)
        setAgents(a)
        setPlanId((current) => (current && p.plans.some((x) => x.id === current) ? current : p.plans[0]?.id ?? null))
      })
      .catch((e) => setLoadError(String(e.message ?? e)))
  }, [attempt])

  useEffect(() => {
    if (!planId) {
      setPlanDetail(null)
      return
    }
    localStorage.setItem('aa-plan', planId)
    setPlanDetail(null)
    setSelectedFinding(null)
    setSpaceFilter(null)
    api.getPlan(planId).then(setPlanDetail).catch((e) => setLoadError(String(e.message ?? e)))
  }, [planId])

  // ── Floor plan list: add, remove, restore ──
  const refreshPlans = async (select?: string) => {
    const list = await api.getPlans()
    setPlans(list.plans)
    setHiddenExamples(list.hidden_examples)
    setPlanId((current) => {
      const want = select ?? current
      return want && list.plans.some((p) => p.id === want) ? want : list.plans[0]?.id ?? null
    })
  }

  const addPlanFile = async (file: File) => {
    const added = await api.addPlan(file.name, await file.text())
    await refreshPlans(added.id)
  }

  const removePlanEntry = async (plan: PlanSummary) => {
    await api.removePlan(plan.id)
    // Runs on a removed plan can't be continued; drop them.
    setRuns((all) => Object.fromEntries(Object.entries(all).filter(([k]) => !k.startsWith(`${plan.id}:`))))
    await refreshPlans()
  }

  const restoreExamples = async () => {
    await api.restoreExamples()
    await refreshPlans()
  }

  const key = (a: string) => `${planId}:${a}`
  const agent = agents.find((a) => a.id === agentId) ?? agents[0]
  const run = agent ? runs[key(agent.id)] : undefined
  const sourceRun = runs[key(SOURCE_AGENT)]
  const sourceAgent = agents.find((a) => a.id === SOURCE_AGENT)

  const chain: Chain = useMemo(() => {
    const needed = !!agent && agent.id !== SOURCE_AGENT && agent.inputs.some((i) => /violation/i.test(i.name))
    const available = sourceRun?.status === 'done' ? sourceRun.result?.violations.length ?? 0 : null
    return { needed, sourceName: sourceAgent?.name ?? 'Egress Validator', available }
  }, [agent, sourceRun, sourceAgent])

  // The plan shows this agent's findings, or the validator's while this agent hasn't run.
  // The title block names that same run, so the drawing and its stamp always agree.
  const shown =
    run?.status === 'done' && agent
      ? { result: run.result!, agentName: agent.name }
      : sourceRun?.status === 'done'
        ? { result: sourceRun.result!, agentName: sourceAgent?.name ?? SOURCE_AGENT }
        : null
  const planViolations = shown?.result.violations ?? []
  const checked: CheckedBy | null = shown
    ? { agentName: shown.agentName, finishedAt: shown.result.finished_at, metrics: shown.result.metrics }
    : null

  const update = useCallback((k: string, fn: (r: RunState) => RunState) => {
    setRuns((all) => (all[k] ? { ...all, [k]: fn(all[k]) } : all))
  }, [])

  const startRun = useCallback(
    async (target: Agent) => {
      if (!planId) return
      const k = `${planId}:${target.id}`
      const needsFindings = target.id !== SOURCE_AGENT && target.inputs.some((i) => /violation/i.test(i.name))
      const findings = needsFindings ? runs[`${planId}:${SOURCE_AGENT}`]?.result?.violations ?? [] : null
      setSelectedFinding(null)
      setSpaceFilter(null)
      setRuns((all) => ({
        ...all,
        [k]: { status: 'running', trace: [], startedAt: Date.now(), messages: [], sending: false, turnsLeft: MAX_TURNS },
      }))
      try {
        const result = await api.runAgent(target.id, planId, findings, (m) =>
          update(k, (r) => ({ ...r, trace: [...r.trace, m] })),
        )
        update(k, (r) => ({ ...r, status: result.success ? 'done' : 'error', result, finishedAt: Date.now() }))
      } catch (e) {
        update(k, (r) => ({
          ...r,
          status: 'error',
          finishedAt: Date.now(),
          result: {
            success: false,
            error: String((e as Error).message ?? e),
            response: '',
            outputs: {},
            violations: [],
            metrics: null,
            finished_at: new Date().toISOString(),
            tools: [],
            session_id: null,
          },
        }))
      }
    },
    [planId, runs, update],
  )

  const sendFollowup = async (text: string) => {
    if (!agent || !run?.result?.session_id) return
    const k = key(agent.id)
    update(k, (r) => ({ ...r, sending: true, messages: [...r.messages, { role: 'user', text }] }))
    try {
      const { reply, turns_left } = await api.sendMessage(run.result.session_id, text)
      update(k, (r) => ({ ...r, sending: false, turnsLeft: turns_left, messages: [...r.messages, { role: 'agent', text: reply }] }))
    } catch (e) {
      update(k, (r) => ({
        ...r,
        sending: false,
        messages: [...r.messages, { role: 'agent', text: `Couldn't send: ${(e as Error).message}`, failed: true }],
      }))
    }
  }

  const selectAgent = (id: string) => {
    setAgentId(id)
    setSelectedFinding(null)
    setSpaceFilter(null)
  }

  if (loadError) {
    return (
      <div className="empty" role="alert" style={{ maxWidth: 560, margin: '15vh auto' }}>
        <h3>Couldn't reach the AgentArchitect API</h3>
        <p>{loadError}</p>
        <p>
          Start it from the project folder with <code>python -m uvicorn api.app:app --port 8000</code>, then try again.
        </p>
        <button className="button" onClick={() => setAttempt((n) => n + 1)}>
          Try again
        </button>
      </div>
    )
  }

  return (
    <div className="app">
      <svg className="grain" aria-hidden="true">
        <filter id="paper-grain">
          <feTurbulence type="fractalNoise" baseFrequency="0.85" numOctaves={3} stitchTiles="stitch" />
          <feColorMatrix type="saturate" values="0" />
        </filter>
        <rect width="100%" height="100%" filter="url(#paper-grain)" />
      </svg>
      <header className="topbar">
        <Brand />
        <PlanPicker
          plans={plans}
          hiddenExamples={hiddenExamples}
          selectedId={planId}
          onSelect={setPlanId}
          onAdd={addPlanFile}
          onRemove={removePlanEntry}
          onRestoreExamples={restoreExamples}
        />
        <span className="spacer" />
        <button
          className="icon-button"
          onClick={() => setTheme(theme === 'blueprint' ? 'drafting' : 'blueprint')}
          aria-label={theme === 'blueprint' ? 'Switch to light theme' : 'Switch to dark theme'}
          title={theme === 'blueprint' ? 'Switch to light theme' : 'Switch to dark theme'}
        >
          {theme === 'blueprint' ? <Sun size={18} /> : <Moon size={18} />}
        </button>
      </header>

      <main className="workspace">
        <AgentRail
          agents={agents}
          selectedId={agent?.id ?? null}
          runs={Object.fromEntries(agents.map((a) => [a.id, runs[key(a.id)]]))}
          onSelect={selectAgent}
        />

        {planDetail ? (
          <PlanView
            key={planDetail.id}
            plan={planDetail.plan}
            distances={planDetail.travel_distances}
            violations={planViolations}
            checked={checked}
            selectedId={selectedFinding}
            selectedSpace={spaceFilter}
            onSelectFinding={(id) => {
              setSpaceFilter(null)
              setSelectedFinding(id)
            }}
            onSelectSpace={(id) => {
              setSelectedFinding(null)
              setSpaceFilter(id)
            }}
          />
        ) : plans.length === 0 ? (
          <div className="sheet">
            <div className="empty sheet-empty">
              <h3>No floor plans</h3>
              <p>Open the Floor plan menu at the top to add a floor plan from your computer, or show the hidden examples again.</p>
            </div>
          </div>
        ) : (
          <div className="sheet" aria-busy="true" />
        )}

        {agent && planDetail ? (
          <RunPanel
            agent={agent}
            plan={planDetail.plan}
            run={run}
            chain={chain}
            selectedFinding={selectedFinding}
            spaceFilter={spaceFilter}
            onRun={() => startRun(agent)}
            onRunSource={() => {
              if (!sourceAgent) return
              selectAgent(sourceAgent.id)
              startRun(sourceAgent)
            }}
            onSend={sendFollowup}
            onSelectFinding={(id) => {
              setSelectedFinding(id === selectedFinding ? null : id)
            }}
            onClearSpaceFilter={() => setSpaceFilter(null)}
          />
        ) : (
          <section className="panel" aria-busy="true" />
        )}
      </main>
    </div>
  )
}
