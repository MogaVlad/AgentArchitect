import type { Agent, AppInfo, Comparison, FloorPlan, FollowupReply, ModelIssue, NewAgent, PlanDetail, PlanList, PlanSummary, RunResult, Source, Template, ToolInfo, Violation } from './types'

async function json<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let detail = `${res.status} ${res.statusText}`
    try {
      const body = await res.json()
      if (body?.detail) detail = String(body.detail)
    } catch {
      /* keep the status text */
    }
    throw new Error(detail)
  }
  return res.json() as Promise<T>
}

export const getAgents = () => fetch('/api/agents').then((r) => json<Agent[]>(r))
export const getPlans = () => fetch('/api/plans').then((r) => json<PlanList>(r))

/** Copies a floor plan JSON file into the app. Throws with the server's explanation if it isn't a plan. */
export const addPlan = (filename: string, content: string) =>
  fetch('/api/plans', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ filename, content }),
  }).then((r) => json<PlanSummary>(r))

/** Deletes a plan the user added (its copy) or hides an example. */
export const removePlan = (id: string) =>
  fetch(`/api/plans/${id}`, { method: 'DELETE' }).then((r) => json<{ result: 'deleted' | 'hidden' }>(r))

export const restoreExamples = () => fetch('/api/plans/restore-examples', { method: 'POST' }).then((r) => json<PlanList>(r))
export const getPlan = (id: string) => fetch(`/api/plans/${id}`).then((r) => json<PlanDetail>(r))

/** Checks a plan that isn't saved yet and measures its travel distances. */
export const previewPlan = (plan: FloorPlan) =>
  fetch('/api/plans/preview', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ plan }),
  }).then((r) => json<{ valid: boolean; error: string | null; travel_distances: Record<string, number | null> }>(r))

// ── Drawings for the Floor Plan Parser ──

export const getInfo = () => fetch('/api/info').then((r) => json<AppInfo>(r))

export const getSources = () => fetch('/api/sources').then((r) => json<{ sources: Source[] }>(r))

async function toBase64(file: File): Promise<string> {
  const bytes = new Uint8Array(await file.arrayBuffer())
  let binary = ''
  for (let i = 0; i < bytes.length; i += 0x8000) binary += String.fromCharCode(...bytes.subarray(i, i + 0x8000))
  return btoa(binary)
}

export const addSource = async (file: File) =>
  fetch('/api/sources', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ filename: file.name, data_base64: await toBase64(file) }),
  }).then((r) => json<Source>(r))

export const removeSource = (id: string) =>
  fetch(`/api/sources/${encodeURIComponent(id)}`, { method: 'DELETE' }).then((r) => json<{ result: string }>(r))

/** What an agent runs on: a floor plan, or (for the parser) a drawing. */
export type RunTarget = { plan_id: string } | { source_id: string }

/** Runs an agent; calls onStatus for each step, resolves with the final result. */
export async function runAgent(
  agentId: string,
  target: RunTarget,
  violations: Violation[] | null,
  onStatus: (message: string) => void,
  signal?: AbortSignal,
): Promise<RunResult> {
  const res = await fetch(`/api/agents/${agentId}/run`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ ...target, violations }),
    signal,
  })
  if (!res.ok || !res.body) await json(res)

  const reader = res.body!.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  let result: RunResult | null = null
  for (;;) {
    const { value, done } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    let newline
    while ((newline = buffer.indexOf('\n')) >= 0) {
      const line = buffer.slice(0, newline).trim()
      buffer = buffer.slice(newline + 1)
      if (!line) continue
      const event = JSON.parse(line)
      if (event.type === 'status') onStatus(event.message)
      else if (event.type === 'result') result = event as RunResult
    }
  }
  if (!result) throw new Error('The run ended without a result. Check that the API server is running.')
  return result
}

export const sendMessage = (sessionId: string, message: string) =>
  fetch(`/api/sessions/${sessionId}/messages`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ message }),
  }).then((r) => json<FollowupReply>(r))

/** Sends the last follow-up again, after the model failed on it. */
export const retryMessage = (sessionId: string) =>
  fetch(`/api/sessions/${sessionId}/retry`, { method: 'POST' }).then((r) => json<FollowupReply>(r))

// ── Learning: plain prompting and the comparison with agents ──

export const getTemplates = () => fetch('/api/templates').then((r) => json<Template[]>(r))

export const getTemplate = (name: string) =>
  fetch(`/api/templates/${name}`).then((r) => json<Template & { text: string }>(r))

export const runTemplate = (name: string, data: string) =>
  fetch(`/api/templates/${name}/run`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ data }),
  }).then((r) => json<{ response: string; failed: boolean; saved?: boolean; model_issue?: ModelIssue | null }>(r))

export const getComparisons = () => fetch('/api/comparisons').then((r) => json<Comparison[]>(r))

// ── Agent builder ──

export const getTools = () => fetch('/api/tools').then((r) => json<ToolInfo[]>(r))

/** Saves a new agent; throws with the server's list of what to fix. */
export const createAgent = (agent: NewAgent) =>
  fetch('/api/agents', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(agent),
  }).then((r) => json<Agent>(r))

export const deleteAgent = (id: string) =>
  fetch(`/api/agents/${encodeURIComponent(id)}`, { method: 'DELETE' }).then((r) => json<{ result: string }>(r))
