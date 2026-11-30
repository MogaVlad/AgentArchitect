import type { PlanSummary } from '../types'
import FilePicker from './FilePicker'

interface Props {
  plans: PlanSummary[]
  hiddenExamples: number
  selectedId: string | null
  onSelect: (id: string) => void
  onAdd: (file: File) => Promise<void>
  /** Online demo: choose only, no adding or removing. */
  readOnly?: boolean
  onRemove: (plan: PlanSummary) => Promise<void>
  onRestoreExamples: () => Promise<void>
}

/** The floor plan dropdown in the top bar: ready plans the agents can review. */
export default function PlanPicker({ plans, hiddenExamples, selectedId, onSelect, onAdd, onRemove, readOnly, onRestoreExamples }: Props) {
  return (
    <FilePicker
      label="Floor plan"
      items={plans.map((p) => ({
        id: p.id,
        name: p.name,
        meta: `${p.rooms} rooms, ${p.occupancy} people`,
        tag: p.source === 'example' ? 'Example' : 'Added by you',
        removal: p.source === 'example' ? 'hide' : 'delete',
      }))}
      selectedId={selectedId}
      placeholder="Choose a floor plan"
      emptyText="No floor plans yet. Add one to start a review."
      addLabel="Add floor plan…"
      hint="A floor plan JSON file from your computer. Drawings (DXF, PDF, images) go through the Floor Plan Parser."
      accept=".json,application/json"
      deleteQuestion={(item) => (
        <>
          Delete your copy of <b>{item.name}</b> from AgentArchitect? The file you added it from stays where it is.
        </>
      )}
      onSelect={onSelect}
      readOnlyNote={readOnly ? 'The online demo uses the example plans. Download the app to add your own.' : undefined}
      onAdd={onAdd}
      onRemove={(item) => onRemove(plans.find((p) => p.id === item.id)!)}
      footer={(run, busy) =>
        hiddenExamples > 0 && (
          <button className="link" disabled={busy} onClick={() => run(onRestoreExamples)}>
            Show hidden examples ({hiddenExamples})
          </button>
        )
      }
    />
  )
}
