export type Point = [number, number]

export interface Room {
  id: string
  name: string
  type: string
  polygon: Point[]
  area: number
  occupancy: number
}

export interface Corridor {
  id: string
  name: string
  width: number
  length: number
  connects: string[]
  polygon: Point[]
}

export interface Door {
  id: string
  connects: string[]
  width: number
  position: Point
  is_exit: boolean
}

export interface Exit {
  id: string
  room_id: string
  position: Point
  width: number
}

export interface FloorPlan {
  id: string
  name: string
  /** 0 = ground floor, negative = basement levels. */
  floor?: number
  /** What P118's limits depend on; see BUILDING_USES and STABILITY_LEVELS in wording.ts. */
  building_use?: string
  fire_stability_level?: string
  rooms: Room[]
  corridors: Corridor[]
  doors: Door[]
  exits: Exit[]
}

export interface PlanSummary {
  id: string
  name: string
  /** "example" ships with the app (hidden, never deleted); "user" is a copy the user added. */
  source: 'example' | 'user'
  rooms: number
  occupancy: number
}

export interface PlanList {
  plans: PlanSummary[]
  hidden_examples: number
}

export interface PlanDetail {
  id: string
  plan: FloorPlan
  /** Metres to the nearest exit; null when the room has no path to an exit. */
  travel_distances: Record<string, number | null>
}

export interface AgentField {
  name: string
  type: string
  description: string
}

export interface Agent {
  id: string
  name: string
  category: string
  goal: string
  inputs: AgentField[]
  outputs: AgentField[]
  constraints: string[]
  tools: string[]
  conversational: boolean
  conversation_guidelines?: string
  builtin: boolean
  pipeline_step: number | null
}

export type Severity = 'critical' | 'major' | 'minor' | 'info'

export interface Violation {
  id: string
  rule: string
  article?: string
  severity: Severity | string
  location: string
  description: string
  measured_value?: number
  threshold_value?: number
}

/** Output of the engine's metrics tool for a run's findings. */
export interface Metrics {
  total_violations: number
  critical_count: number
  major_count: number
  minor_count: number
  info_count: number
  compliance_score: number
  pass_fail: 'PASS' | 'FAIL'
}

export interface RunResult {
  success: boolean
  error: string | null
  response: string
  outputs: Record<string, unknown>
  violations: Violation[]
  metrics: Metrics | null
  /** ISO timestamp from the server when the run finished. */
  finished_at: string
  tools: string[]
  session_id: string | null
  /** True when the model couldn't be reached and a saved demo answer was used. */
  cached?: boolean
  /** Who wrote the answer: the model, a saved demo answer, or the app from the tool results. */
  answer_source?: 'model' | 'saved' | 'tools'
  /** Why the model failed, in plain words (never the raw error). */
  model_issue?: ModelIssue | null
  /** Parser runs only: the plan read from the drawing, how it was read, or why none could be used. */
  parsed_plan?: FloorPlan | null
  parsed_by?: 'dxf_parser' | 'model' | 'json' | null
  parse_error?: string | null
}

export interface ModelIssue {
  kind: string
  title: string
  detail: string
  fix: string
}

/** A drawing the user added for the Floor Plan Parser. */
export interface Source {
  id: string
  name: string
  format: string
  size: number
}

/** The run whose findings are on the plan, as shown in the title block. */
export interface CheckedBy {
  agentName: string
  finishedAt: string
  metrics: Metrics | null
}

export interface ChatMessage {
  role: 'user' | 'agent'
  text: string
  failed?: boolean
  /** The model failed on this follow-up: the server kept nothing, and Retry sends the question again. */
  retry?: boolean
  /** Shown above the text, e.g. that this is a saved answer and why. */
  note?: string
}

/** The server's answer to a follow-up. A failed one doesn't use up a turn. */
export interface FollowupReply {
  reply: string
  turns_left: number
  /** A saved answer to a similar question, used because the model failed (model_issue says why). */
  saved: boolean
  failed: boolean
  model_issue: ModelIssue | null
}

export interface RunState {
  status: 'running' | 'done' | 'error' | 'stopped'
  trace: string[]
  startedAt: number
  finishedAt?: number
  result?: RunResult
  messages: ChatMessage[]
  sending: boolean
  turnsLeft: number
}

/** A plain prompt template (legacy prompting): fill in data, send once, get raw text. */
/** What the server allows. In the online demo it's read-only and may run without the model. */
export interface AppInfo {
  demo: boolean
  model: boolean
  follow_ups: boolean
}

export interface Template {
  name: string
  title: string
}

/** A built-in agent next to the prompt template that does the same job. */
export interface Comparison {
  agent: Agent
  template: { name: string; text: string }
  changes: string[]
}

/** A tool an agent can be given, from the engine's tool registry. */
export interface ToolInfo {
  id: string
  name: string
  description: string
}

/** What the agent builder sends to create an agent. */
export interface NewAgent {
  name: string
  category: string
  goal: string
  conversation_guidelines: string
  inputs: { name: string; type: string; description: string; required: boolean }[]
  constraints: string[]
  outputs: { name: string; type: string; description: string }[]
  tools: string[]
}
