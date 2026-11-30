import { BookOpen, Columns2, Plus } from 'lucide-react'
import type { Agent, RunState } from '../types'

export type LearnView = 'legacy' | 'compare'

interface Props {
  agents: Agent[]
  selectedId: string | null
  runs: Record<string, RunState | undefined>
  learnView: LearnView | null
  building: boolean
  /** Folded to an icon strip: step circles and icons only, names in tooltips. */
  compact?: boolean
  hidden?: boolean
  /** False in the online demo, which can't save new agents. */
  canBuild?: boolean
  onSelect: (id: string) => void
  onLearn: (view: LearnView) => void
  onNewAgent: () => void
}

function AgentButton({ agent, step, done, current, compact, onSelect }: {
  agent: Agent
  step: string
  done: boolean
  current: boolean
  compact?: boolean
  onSelect: () => void
}) {
  const n = agent.tools.length
  const meta = done ? 'Run on this plan' : n ? `${n} ${n === 1 ? 'tool' : 'tools'}` : 'No tools'
  const label = `${agent.pipeline_step ? `Step ${agent.pipeline_step}, ` : ''}${agent.name}, ${meta.toLowerCase()}`
  return (
    <button
      className="agent-item"
      aria-current={current}
      aria-label={label}
      title={compact ? `${agent.name} (${meta.toLowerCase()})` : undefined}
      onClick={onSelect}
    >
      <span className={`step${done ? ' done' : ''}${agent.builtin ? '' : ' custom'}`} aria-hidden="true">
        {step}
      </span>
      <span className="agent-text">
        <span className="name">{agent.name}</span>
        <span className="meta">{meta}</span>
      </span>
    </button>
  )
}

export default function AgentRail(props: Props) {
  const { agents, selectedId, runs, learnView, building, compact, hidden, onSelect, onLearn, onNewAgent } = props
  const canBuild = props.canBuild ?? true
  const pipeline = agents.filter((a) => a.pipeline_step !== null)
  const custom = agents.filter((a) => a.pipeline_step === null)
  const isDone = (id: string) => runs[id]?.status === 'done'
  // In the icon strip, buttons keep their names as tooltips.
  const tip = (text: string) => (compact ? text : undefined)

  return (
    <nav className={`rail${compact ? ' compact' : ''}`} id="agent-rail" aria-label="Agents" hidden={hidden}>
      <div className="group">
        <h2>Review pipeline</h2>
        <p>Each step builds on the one before it.</p>
        <ol className="pipeline">
          {pipeline.map((a) => (
            <li key={a.id}>
              <AgentButton
                agent={a}
                step={String(a.pipeline_step)}
                done={isDone(a.id)}
                current={!learnView && !building && a.id === selectedId}
                compact={compact}
                onSelect={() => onSelect(a.id)}
              />
            </li>
          ))}
        </ol>
      </div>
      {(canBuild || custom.length > 0) && (
      <div className="group">
        <h2>Your agents</h2>
        {custom.length === 0 && canBuild && <p>Package a check you repeat into an agent of your own.</p>}
        {custom.map((a) => (
          <AgentButton
            key={a.id}
            agent={a}
            step={a.name.charAt(0)}
            done={isDone(a.id)}
            current={!learnView && !building && a.id === selectedId}
            compact={compact}
            onSelect={() => onSelect(a.id)}
          />
        ))}
        {canBuild && (
          <button className="learn-item new-agent" aria-current={building} title={tip('New agent')} onClick={onNewAgent}>
            <Plus size={16} aria-hidden="true" /> <span className="label">New agent</span>
          </button>
        )}
      </div>
      )}
      <div className="group learn">
        <h2>Learn the difference</h2>
        <p>See what agents add over a plain prompt.</p>
        <button
          className="learn-item"
          aria-current={learnView === 'legacy'}
          title={tip('Plain prompting')}
          onClick={() => onLearn('legacy')}
        >
          <BookOpen size={16} aria-hidden="true" /> <span className="label">Plain prompting</span>
        </button>
        <button
          className="learn-item"
          aria-current={learnView === 'compare'}
          title={tip('Prompt or agent')}
          onClick={() => onLearn('compare')}
        >
          <Columns2 size={16} aria-hidden="true" /> <span className="label">Prompt or agent</span>
        </button>
      </div>
    </nav>
  )
}
