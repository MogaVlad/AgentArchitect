import { shapePath } from '../severity'
import { severityLabel } from '../wording'

export function SeverityIcon({ severity, size = 14 }: { severity: string; size?: number }) {
  const color = `var(--${severity === 'info' ? 'minor' : severity})`
  return (
    <svg width={size} height={size} viewBox="-8 -8 16 16" role="img" aria-label={severityLabel[severity] ?? severity}>
      <path d={shapePath(severity, 7)} fill={color} />
    </svg>
  )
}
