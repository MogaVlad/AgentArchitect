import { severityLabel } from '../wording'

/** Shape paths centred on 0,0 with radius r. Shape carries meaning too, not only colour:
 *  critical = octagon (stop), major = triangle (warning), minor/info = circle. */
export function shapePath(severity: string, r: number): string {
  if (severity === 'critical') {
    const pts = Array.from({ length: 8 }, (_, i) => {
      const a = (Math.PI / 8) * (2 * i + 1)
      return `${(r * Math.cos(a)).toFixed(3)} ${(r * Math.sin(a)).toFixed(3)}`
    })
    return `M${pts.join(' L')} Z`
  }
  if (severity === 'major') {
    const h = r * 1.1
    return `M0 ${-h} L${h * 0.95} ${h * 0.7} L${-h * 0.95} ${h * 0.7} Z`
  }
  return `M${-r} 0 A${r} ${r} 0 1 0 ${r} 0 A${r} ${r} 0 1 0 ${-r} 0 Z`
}

export function SeverityIcon({ severity, size = 14 }: { severity: string; size?: number }) {
  const color = `var(--${severity === 'info' ? 'minor' : severity})`
  return (
    <svg width={size} height={size} viewBox="-8 -8 16 16" role="img" aria-label={severityLabel[severity] ?? severity}>
      <path d={shapePath(severity, 7)} fill={color} />
    </svg>
  )
}
