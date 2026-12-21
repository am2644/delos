import { useI18n } from '../i18n/I18nContext'
import { temperatureLabel } from '../lib/labels'

interface TemperatureBadgeProps {
  temperature: string
  onDark?: boolean
}

const TONES_LIGHT: Record<string, string> = {
  hot: 'border-delos-copper/40 bg-delos-copper/10 text-delos-copper',
  warm: 'border-delos-gold/50 bg-delos-gold/15 text-delos-dark',
  cold: 'border-delos-dark/10 bg-delos-ivory text-delos-muted',
}

const TONES_DARK: Record<string, string> = {
  hot: 'border-delos-copper/70 bg-delos-copper/25 text-delos-cream',
  warm: 'border-delos-gold bg-delos-gold text-delos-dark',
  cold: 'border-delos-cream/25 bg-delos-cream/10 text-delos-cream/80',
}

const DOTS: Record<string, string> = {
  hot: 'bg-delos-copper',
  warm: 'bg-delos-gold',
  cold: 'bg-delos-muted',
}

export default function TemperatureBadge({ temperature, onDark = false }: TemperatureBadgeProps) {
  const { t } = useI18n()
  const key = temperature || 'cold'
  const tone =
    (onDark ? TONES_DARK : TONES_LIGHT)[key] ?? (onDark ? TONES_DARK.cold : TONES_LIGHT.cold)
  const dot = DOTS[key] ?? DOTS.cold

  return (
    <span
      className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border px-3 py-1 text-[10px] font-semibold uppercase tracking-[0.12em] ${tone}`}
    >
      <span className={`h-1.5 w-1.5 rounded-full ${dot}`} />
      {temperatureLabel(t, key)}
    </span>
  )
}
