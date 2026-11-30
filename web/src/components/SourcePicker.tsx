import type { Source } from '../types'
import FilePicker from './FilePicker'

interface Props {
  sources: Source[]
  selectedId: string | null
  onSelect: (id: string) => void
  onAdd: (file: File) => Promise<void>
  /** Online demo: choose only, no adding or removing. */
  readOnly?: boolean
  onRemove: (source: Source) => Promise<void>
}

const size = (bytes: number) =>
  bytes >= 1024 * 1024 ? `${(bytes / (1024 * 1024)).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`

/** The Floor Plan Parser's dropdown: drawings to convert into floor plans. */
export default function SourcePicker({ sources, selectedId, onSelect, onAdd, onRemove, readOnly }: Props) {
  return (
    <FilePicker
      className="source-picker"
      label="Drawing"
      items={sources.map((s) => ({ id: s.id, name: s.name, meta: size(s.size), tag: s.format, removal: 'delete' }))}
      selectedId={selectedId}
      placeholder="Choose a drawing"
      emptyText="No drawings yet. Add a DXF, PDF or image to parse it."
      addLabel="Add drawing…"
      hint="DXF is read exactly. PDF and images (PNG, JPG, BMP, TIFF, GIF) are read by the vision model. JSON is passed to the model as text."
      accept=".dxf,.pdf,.png,.jpg,.jpeg,.bmp,.tif,.tiff,.gif,.json"
      deleteQuestion={(item) => (
        <>
          Delete your copy of <b>{item.name}</b> from AgentArchitect? The file you added it from stays where it is.
        </>
      )}
      onSelect={onSelect}
      readOnlyNote={readOnly ? 'The online demo reads the example plans as drawings. Download the app to parse your own DXF, PDF or image files.' : undefined}
      onAdd={onAdd}
      onRemove={(item) => onRemove(sources.find((s) => s.id === item.id)!)}
    />
  )
}
