// Plain-language names for engine identifiers, so the UI never shows snake_case.

// Written to sit mid-sentence ("Uses the P118 validator and evacuation pathfinding").
const TOOL_NAMES: Record<string, string> = {
  p118_validator: 'the P118 validator',
  pathfinding: 'evacuation pathfinding',
  structural_checker: 'the structural checker',
  metrics: 'compliance metrics',
  dxf_parser: 'the DXF parser',
  gemini_vision: 'the vision parser',
  exit_load: 'the exit load check',
  route_redundancy: 'the blocked route check',
  room_schedule: 'the room schedule',
  exit_options: 'the new exit check',
}

const RULE_NAMES: Record<string, string> = {
  travel_distance: 'Travel distance to exit',
  dead_end_corridor: 'Dead-end corridor',
  door_width: 'Door too narrow',
  corridor_width: 'Corridor too narrow',
  exit_capacity: 'Exit capacity',
  exit_load: 'Exit overloaded',
  exit_count: 'Too few exits',
  room_exit_capacity: 'Doors too narrow for the room',
  crowded_room: 'Crowded room',
  missing_data: 'Missing from the plan',
  borderline_travel_distance: 'Travel distance near the limit',
  borderline_dead_end_corridor: 'Dead end near the limit',
  emergency_lighting: 'Emergency lighting',
  blocked_room: 'Room has no path to an exit',
  blocked_corridor: 'Corridor has no path to an exit',
  borderline_corridor_width: 'Corridor width near the limit',
  anomaly_no_doors: 'Space has no doors',
  anomaly_overlapping_spaces: 'Spaces overlap',
  anomaly_invalid_reference: 'Unknown space reference',
  anomaly_missing_polygon: 'Space has no outline',
  anomaly_invalid_area: 'Invalid area',
  anomaly_zero_length_corridor: 'Corridor has zero length',
  anomaly_zero_width_corridor: 'Corridor has zero width',
}

// Units for measured/threshold values, by rule.
const RULE_UNITS: Record<string, string> = {
  travel_distance: 'm',
  dead_end_corridor: 'm',
  door_width: 'm',
  corridor_width: 'm',
  borderline_corridor_width: 'm',
  borderline_travel_distance: 'm',
  borderline_dead_end_corridor: 'm',
  exit_capacity: 'people',
  room_exit_capacity: 'people',
  crowded_room: 'people',
  exit_load: 'people',
  exit_count: 'exits',
}

/** The building types P118/1-2025 has limits for: the keys of USES in tools/p118_rules.py. */
export const BUILDING_USES: Record<string, string> = {
  residential: 'Apartment building',
  office: 'Office',
  commercial: 'Shop or restaurant',
  hospital: 'Hospital',
  clinic: 'Clinic',
  culture: 'Cultural building',
  preschool: 'Nursery school',
  school: 'School',
  university: 'University',
  hotel: 'Hotel',
  worship: 'Place of worship',
  sport: 'Sports building',
}

export const STABILITY_LEVELS = ['I', 'II', 'III', 'IV', 'V']

const humanize = (id: string) => {
  const s = id.replace(/[_-]+/g, ' ').trim()
  return s.charAt(0).toUpperCase() + s.slice(1)
}

export const toolName = (id: string) => TOOL_NAMES[id] ?? humanize(id).toLowerCase()

/** "a", "a and b", "a, b and c" */
export const toolList = (ids: string[]) => {
  const names = ids.map(toolName)
  return names.length < 2 ? names.join('') : `${names.slice(0, -1).join(', ')} and ${names[names.length - 1]}`
}
export const ruleName = (id: string) => RULE_NAMES[id] ?? humanize(id)
export const ruleUnit = (id: string) => RULE_UNITS[id] ?? ''

const SINGULAR: Record<string, string> = { exits: 'exit', people: 'person' }

/** A measured or limit value with the rule's unit, singular when the value is 1 ("1 exit", "20 m"). */
export function withUnit(value: number, rule: string): string {
  const unit = ruleUnit(rule)
  if (!unit) return formatNumber(value)
  return `${formatNumber(value)} ${value === 1 ? SINGULAR[unit] ?? unit : unit}`
}

export const severityLabel: Record<string, string> = {
  critical: 'Critical',
  major: 'Major',
  minor: 'Minor',
  info: 'Info',
}

/** Turns engine status lines ("Running tool: pathfinding...") into trace steps. */
export function traceStep(status: string): string {
  const tool = status.match(/^Running tool: (\w+)/)
  if (tool) return `Ran ${toolName(tool[1])}`
  const wait = status.match(/^Waiting for API\.\.\. retrying in (\d+)s/)
  if (wait) return `The model is busy; trying again in ${wait[1]} s`
  const again = status.match(/^Retrying API request \((\d+)\/(\d+)\)/)
  if (again) return `Asked the model again (attempt ${again[1]} of ${again[2]})`
  const backup = status.match(/^Trying the backup model (.+?)\.\.\.$/)
  if (backup) return `Trying the backup model ${backup[1]}`
  if (/^LLM (unavailable|timed out)/.test(status)) return "The model didn't answer; looking for a saved answer"
  if (/no cached fallback available/.test(status)) return 'No saved answer for this plan'
  const map: Record<string, string> = {
    'Running tools...': 'Started tools',
    'Assembling prompt...': 'Combined tool results with the agent brief',
    'Calling LLM...': 'Asked the model',
    'Parsing output...': 'Read structured output',
    'Loaded cached response': 'Used a saved answer',
    'Demo mode: using saved answers': 'Online demo: the model is off, so saved answers are used',
    'Done': 'Finished',
  }
  return map[status] ?? status.replace(/\.\.\.$/, '')
}

export const formatNumber = (n: number) => (Number.isInteger(n) ? String(n) : n.toFixed(2).replace(/0$/, ''))
