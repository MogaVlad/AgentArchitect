import { Moon, PanelLeftClose, PanelLeftOpen, PanelRightClose, PanelRightOpen, Sun } from 'lucide-react'
import { type CSSProperties, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import * as api from './api'
import Splitter from './components/Splitter'
import { nudgePanel, nudgeRail, PANEL, RAIL, snapPanel, snapRail, useSidebars, useStacked } from './sidebars'
import AgentRail, { type LearnView } from './components/AgentRail'
import AgentBuilder from './components/AgentBuilder'
import CompareView from './components/CompareView'
import LegacyView from './components/LegacyView'
import PlanPicker from './components/PlanPicker'
import SourcePicker from './components/SourcePicker'
import PlanView from './components/PlanView'
import RunPanel, { type Chain } from './components/RunPanel'
import type { Agent, AppInfo, ChatMessage, CheckedBy, FloorPlan, PlanDetail, PlanSummary, RunState, Source } from './types'
import { readSetting, saveSetting } from './storage'

const SOURCE_AGENT = 'egress_validator' // its findings feed the agents that take a violations input
const PARSER = 'floor_plan_parser' // runs on a drawing (DXF, PDF, image, JSON) instead of a floor plan
const MAX_TURNS = 10

type Theme = 'blueprint' | 'drafting'

const EMPTY_PLAN = { id: '', name: '', rooms: [], corridors: [], doors: [], exits: [] }

/** The desktop window's bridge; undefined in a normal browser. */
const desktopApi = () =>
  (window as unknown as { pywebview?: { api?: { set_dark_title_bar?: (dark: boolean) => void } } }).pywebview?.api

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
  const [theme, setTheme] = useState<Theme>(() => (readSetting('aa-theme') === 'drafting' ? 'drafting' : 'blueprint'))
  const [plans, setPlans] = useState<PlanSummary[]>([])
  const [hiddenExamples, setHiddenExamples] = useState(0)
  const [agents, setAgents] = useState<Agent[]>([])
  const [planId, setPlanId] = useState<string | null>(() => readSetting('aa-plan'))
  const [planDetail, setPlanDetail] = useState<PlanDetail | null>(null)
  const [agentId, setAgentId] = useState<string>('egress_validator')
  const [runs, setRuns] = useState<Record<string, RunState>>({}) // key: runKey(agentId)
  const [sources, setSources] = useState<Source[]>([])
  const [sourceId, setSourceId] = useState<string | null>(() => readSetting('aa-source'))
  const [preview, setPreview] = useState<PlanDetail | null>(null)
  const [learnView, setLearnView] = useState<LearnView | null>(null)
  const [building, setBuilding] = useState(false)
  const [legacyTemplate, setLegacyTemplate] = useState<string | null>(null) // set by "Try it as a plain prompt"
  const [selectedFinding, setSelectedFinding] = useState<string | null>(null)
  const [spaceFilter, setSpaceFilter] = useState<string | null>(null)
  const [loadError, setLoadError] = useState<string | null>(null)
  const sidebars = useSidebars()
  const stacked = useStacked() // narrow windows stack everything; the side bars don't fold there
  const [resizing, setResizing] = useState(false)

  useEffect(() => {
    document.documentElement.dataset.theme = theme
    saveSetting('aa-theme', theme)
    // In the desktop app (desktop.py), the window's title bar follows the theme.
    const tellDesktop = () => desktopApi()?.set_dark_title_bar?.(theme === 'blueprint')
    tellDesktop()
    window.addEventListener('pywebviewready', tellDesktop)
    return () => window.removeEventListener('pywebviewready', tellDesktop)
  }, [theme])

  const [attempt, setAttempt] = useState(0)
  // What the server allows; the online demo is read-only. Assume a full app until told otherwise.
  const [info, setInfo] = useState<AppInfo>({ demo: false, model: true, follow_ups: true })
  useEffect(() => {
    api.getInfo().then(setInfo).catch(() => {})
  }, [attempt])
  useEffect(() => {
    Promise.all([api.getPlans(), api.getAgents(), api.getSources()])
      .then(([p, a, src]) => {
        setLoadError(null)
        setPlans(p.plans)
        setHiddenExamples(p.hidden_examples)
        setAgents(a)
        setPlanId((current) => (current && p.plans.some((x) => x.id === current) ? current : p.plans[0]?.id ?? null))
        setSources(src.sources)
        setSourceId((current) => (current && src.sources.some((x) => x.id === current) ? current : src.sources[0]?.id ?? null))
      })
      .catch((e) => setLoadError(String(e.message ?? e)))
  }, [attempt])

  useEffect(() => {
    if (!planId) {
      setPlanDetail(null)
      return
    }
    saveSetting('aa-plan', planId)
    setPlanDetail(null)
    setSelectedFinding(null)
    setSpaceFilter(null)
    // A plan that arrives after another one was picked must not replace it on the drawing.
    let current = true
    api
      .getPlan(planId)
      .then((plan) => current && setPlanDetail(plan))
      .catch((e) => current && setLoadError(String(e.message ?? e)))
    return () => {
      current = false
    }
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

  // ── Drawings for the parser: add, remove ──
  useEffect(() => {
    if (sourceId) saveSetting('aa-source', sourceId)
  }, [sourceId])

  const refreshSources = async (select?: string) => {
    const { sources: list } = await api.getSources()
    setSources(list)
    setSourceId((current) => {
      const want = select ?? current
      return want && list.some((x) => x.id === want) ? want : list[0]?.id ?? null
    })
  }

  const addSourceFile = async (file: File) => {
    const added = await api.addSource(file)
    await refreshSources(added.id)
  }

  const removeSourceEntry = async (source: Source) => {
    await api.removeSource(source.id)
    setRuns((all) => Object.fromEntries(Object.entries(all).filter(([k]) => !k.startsWith(`source:${source.id}:`))))
    await refreshSources()
  }

  // The parser's runs belong to a drawing; every other agent's runs belong to a floor plan.
  const runKey = (agentId: string) => (agentId === PARSER ? `source:${sourceId}:${PARSER}` : `${planId}:${agentId}`)
  const key = runKey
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
  // The parser doesn't review floor plans, so its runs never stamp the title block.
  const shown =
    run?.status === 'done' && agent && agent.id !== PARSER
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

  // One abort handle per running run, so Stop can cancel it.
  const controllers = useRef<Record<string, AbortController>>({})
  const stopRun = (k: string) => controllers.current[k]?.abort()

  const startRun = useCallback(
    async (target: Agent) => {
      const isParser = target.id === PARSER
      if (isParser ? !sourceId : !planId) return
      const k = isParser ? `source:${sourceId}:${PARSER}` : `${planId}:${target.id}`
      const needsFindings = target.id !== SOURCE_AGENT && target.inputs.some((i) => /violation/i.test(i.name))
      const findings = needsFindings ? runs[`${planId}:${SOURCE_AGENT}`]?.result?.violations ?? [] : null
      setSelectedFinding(null)
      setSpaceFilter(null)
      setRuns((all) => ({
        ...all,
        [k]: { status: 'running', trace: [], startedAt: Date.now(), messages: [], sending: false, turnsLeft: MAX_TURNS },
      }))
      const controller = new AbortController()
      controllers.current[k] = controller
      try {
        const runTarget: api.RunTarget = isParser ? { source_id: sourceId! } : { plan_id: planId! }
        const result = await api.runAgent(
          target.id,
          runTarget,
          findings,
          (m) => update(k, (r) => ({ ...r, trace: [...r.trace, m] })),
          controller.signal,
        )
        update(k, (r) => ({ ...r, status: result.success ? 'done' : 'error', result, finishedAt: Date.now() }))
      } catch (e) {
        if (controller.signal.aborted) {
          update(k, (r) => ({ ...r, status: 'stopped', finishedAt: Date.now() }))
          return
        }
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
      } finally {
        if (controllers.current[k] === controller) delete controllers.current[k]
      }
    },
    [planId, sourceId, runs, update],
  )

  // ── Parser output: preview it on the sheet, save it as a floor plan ──
  const parserRun = runs[`source:${sourceId}:${PARSER}`]
  const parsedPlan = parserRun?.status === 'done' ? parserRun.result?.parsed_plan ?? null : null
  const showingPreview = agent?.id === PARSER && !!parsedPlan
  useEffect(() => {
    if (!parsedPlan) {
      setPreview(null)
      return
    }
    let stale = false
    api
      .previewPlan(parsedPlan)
      .then((p) => !stale && setPreview({ id: `preview:${sourceId}:${parserRun?.result?.finished_at}`, plan: parsedPlan, travel_distances: p.travel_distances }))
      .catch(() => !stale && setPreview({ id: `preview:${sourceId}`, plan: parsedPlan, travel_distances: {} }))
    return () => {
      stale = true
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [parsedPlan])

  const saveParsedPlan = async (facts: Pick<FloorPlan, 'building_use' | 'fire_stability_level'>): Promise<string> => {
    if (!parsedPlan) throw new Error('There is no parsed plan to save.')
    const added = await api.addPlan(`${parsedPlan.name}.json`, JSON.stringify({ ...parsedPlan, ...facts }))
    await refreshPlans(added.id)
    return added.name
  }

  /** Sends a follow-up, or with null retries the last one, which failed (its failed answer is replaced). */
  const sendFollowup = async (text: string | null) => {
    if (!agent || !run?.result?.session_id) return
    const k = key(agent.id)
    const sessionId = run.result.session_id
    update(k, (r) => ({
      ...r,
      sending: true,
      messages: text === null ? r.messages.slice(0, -1) : [...r.messages, { role: 'user', text }],
    }))
    try {
      const res = text === null ? await api.retryMessage(sessionId) : await api.sendMessage(sessionId, text)
      const issue = res.model_issue
      const answer: ChatMessage = res.failed
        ? { role: 'agent', text: issue ? `${issue.title}. ${issue.detail}` : "The model didn't answer.", failed: true, retry: true }
        : {
            role: 'agent',
            text: res.reply,
            note: res.saved
              ? `A saved answer recorded earlier for a similar question, not a new one. The model wasn't used${issue ? `: ${issue.title}` : ''}.`
              : undefined,
          }
      update(k, (r) => ({ ...r, sending: false, turnsLeft: res.turns_left, messages: [...r.messages, answer] }))
    } catch (e) {
      update(k, (r) => ({
        ...r,
        sending: false,
        messages: [...r.messages, { role: 'agent', text: `Couldn't send: ${(e as Error).message}`, failed: true }],
      }))
    }
  }

  const refreshAgents = async () => setAgents(await api.getAgents())

  const deleteCurrentAgent = async () => {
    if (!agent) return
    await api.deleteAgent(agent.id)
    setRuns((all) => Object.fromEntries(Object.entries(all).filter(([k]) => !k.endsWith(`:${agent.id}`))))
    await refreshAgents()
    setAgentId(SOURCE_AGENT)
  }

  const selectAgent = (id: string) => {
    setBuilding(false)
    setLearnView(null)
    setAgentId(id)
    setSelectedFinding(null)
    setSpaceFilter(null)
  }

  // The run panel only exists next to the plan, not on the learning views or the builder.
  const hasPanel = !learnView && !building
  const railOpen = stacked || sidebars.rail > 0
  const panelOpen = stacked || sidebars.panel > 0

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
        {!stacked && (
          <button
            className="icon-button"
            onClick={sidebars.toggleRail}
            aria-expanded={railOpen}
            aria-controls="agent-rail"
            aria-label={railOpen ? 'Hide the agent list' : 'Show the agent list'}
            title={railOpen ? 'Hide the agent list' : 'Show the agent list'}
          >
            {railOpen ? <PanelLeftClose size={18} /> : <PanelLeftOpen size={18} />}
          </button>
        )}
        <Brand />
        {info.demo && (
          <span
            className="demo-badge"
            title="This online demo shows the example plans with saved answers. It doesn't call the model, and you can't add plans, drawings or agents."
          >
            Online demo
          </span>
        )}
        <PlanPicker
          readOnly={info.demo}
          plans={plans}
          hiddenExamples={hiddenExamples}
          selectedId={planId}
          onSelect={setPlanId}
          onAdd={addPlanFile}
          onRemove={removePlanEntry}
          onRestoreExamples={restoreExamples}
        />
        <span className="spacer" />
        {!stacked && hasPanel && (
          <button
            className={`icon-button${!panelOpen && run?.status === 'running' ? ' busy' : ''}`}
            onClick={sidebars.togglePanel}
            aria-expanded={panelOpen}
            aria-controls="run-panel"
            aria-label={panelOpen ? 'Hide the run panel' : `Show the run panel${run?.status === 'running' ? ' (an agent is running)' : ''}`}
            title={panelOpen ? 'Hide the run panel' : 'Show the run panel'}
          >
            {panelOpen ? <PanelRightClose size={18} /> : <PanelRightOpen size={18} />}
          </button>
        )}
        <button
          className="icon-button"
          onClick={() => setTheme(theme === 'blueprint' ? 'drafting' : 'blueprint')}
          aria-label={theme === 'blueprint' ? 'Switch to light theme' : 'Switch to dark theme'}
          title={theme === 'blueprint' ? 'Switch to light theme' : 'Switch to dark theme'}
        >
          {theme === 'blueprint' ? <Sun size={18} /> : <Moon size={18} />}
        </button>
      </header>

      <main
        className={`workspace${resizing ? ' resizing' : ''}${panelOpen ? '' : ' panel-closed'}`}
        style={
          stacked
            ? undefined
            : ({ '--rail-w': `${sidebars.rail}px`, '--panel-w': `${hasPanel ? sidebars.panel : 0}px` } as CSSProperties)
        }
      >
        {!stacked && (
          <Splitter
            side="left"
            label="Agent list width"
            width={sidebars.rail}
            max={RAIL.max}
            snap={snapRail}
            nudge={nudgeRail}
            onChange={sidebars.setRail}
            onToggle={sidebars.toggleRail}
            onDragging={setResizing}
          />
        )}
        {!stacked && hasPanel && (
          <Splitter
            side="right"
            label="Run panel width"
            width={sidebars.panel}
            max={PANEL.max}
            snap={snapPanel}
            nudge={nudgePanel}
            onChange={sidebars.setPanel}
            onToggle={sidebars.togglePanel}
            onDragging={setResizing}
          />
        )}
        <AgentRail
          hidden={!railOpen}
          compact={!stacked && sidebars.rail > 0 && sidebars.rail < RAIL.min}
          agents={agents}
          selectedId={agent?.id ?? null}
          runs={Object.fromEntries(agents.map((a) => [a.id, runs[key(a.id)]]))}
          learnView={learnView}
          building={building}
          canBuild={!info.demo}
          onSelect={selectAgent}
          onLearn={(v) => {
            setBuilding(false)
            setLearnView(v)
          }}
          onNewAgent={() => {
            setLearnView(null)
            setBuilding(true)
          }}
        />

        {building && (
          <AgentBuilder
            onCancel={() => setBuilding(false)}
            onSaved={async (saved, runNow) => {
              await refreshAgents()
              selectAgent(saved.id)
              if (runNow) startRun(saved)
            }}
          />
        )}

        {learnView === 'legacy' && (
          <LegacyView
            key={legacyTemplate ?? ''}
            plan={planDetail?.plan ?? null}
            initialTemplate={legacyTemplate}
            onOpenAgent={selectAgent}
          />
        )}
        {learnView === 'compare' && (
          <CompareView
            onOpenAgent={selectAgent}
            onTryPrompt={(template) => {
              setLegacyTemplate(template)
              setLearnView('legacy')
            }}
          />
        )}
        {!learnView && !building && (
          <>

        {showingPreview && preview ? (
          <PlanView
            key={preview.id}
            plan={preview.plan}
            distances={preview.travel_distances}
            violations={[]}
            checked={null}
            notice={`Preview of the plan read from ${sources.find((x) => x.id === sourceId)?.name ?? 'the drawing'}. It isn't saved yet.`}
            selectedId={null}
            selectedSpace={spaceFilter}
            onSelectFinding={() => {}}
            onSelectSpace={(id) => setSpaceFilter(id === spaceFilter ? null : id)}
          />
        ) : planDetail ? (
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

        {agent && (planDetail || agent.id === PARSER) ? (
          <RunPanel
            agent={agent}
            plan={planDetail?.plan ?? preview?.plan ?? EMPTY_PLAN}
            planName={planDetail?.plan.name ?? ''}
            source={
              agent.id === PARSER
                ? {
                    picker: (
                      <SourcePicker
                        sources={sources}
                        selectedId={sourceId}
                        onSelect={setSourceId}
                        onAdd={addSourceFile}
                        onRemove={removeSourceEntry}
                        readOnly={info.demo}
                      />
                    ),
                    name: sources.find((x) => x.id === sourceId)?.name ?? null,
                    onSave: info.demo ? undefined : saveParsedPlan,
                  }
                : null
            }
            run={run}
            chain={chain}
            selectedFinding={selectedFinding}
            spaceFilter={spaceFilter}
            onRun={() => startRun(agent)}
            onStop={() => stopRun(key(agent.id))}
            onRunSource={() => {
              if (!sourceAgent) return
              selectAgent(sourceAgent.id)
              startRun(sourceAgent)
            }}
            onSend={sendFollowup}
            onRetry={() => sendFollowup(null)}
            onDelete={agent.builtin ? undefined : deleteCurrentAgent}
            onSelectFinding={(id) => {
              setSelectedFinding(id === selectedFinding ? null : id)
            }}
            onClearSpaceFilter={() => setSpaceFilter(null)}
            followUps={info.follow_ups}
          />
        ) : (
          <section className="panel" id="run-panel" aria-busy="true" />
        )}
          </>
        )}
      </main>
    </div>
  )
}
