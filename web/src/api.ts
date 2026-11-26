import type { Agent, PlanDetail, PlanList, PlanSummary, RunResult, Violation } from './types'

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

/** Runs an agent; calls onStatus for each step, resolves with the final result. */
export async function runAgent(
  agentId: string,
  planId: string,
  violations: Violation[] | null,
  onStatus: (message: string) => void,
): Promise<RunResult> {
  const res = await fetch(`/api/agents/${agentId}/run`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ plan_id: planId, violations }),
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
  }).then((r) => json<{ reply: string; turns_left: number }>(r))
