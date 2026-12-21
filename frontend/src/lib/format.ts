import type { Lang } from '../i18n/translations'

const LOCALES: Record<Lang, string> = {
  en: 'en-GB',
  ar: 'ar-IQ-u-nu-latn',
  ku: 'ckb-IQ-u-nu-latn',
}

export function formatMoney(value: number): string {
  return `$${Math.round(value).toLocaleString('en-US')}`
}

export function formatArea(value: number | null | undefined): string {
  if (value === null || value === undefined) return '—'
  const text = Number.isInteger(value) ? String(value) : value.toFixed(1)
  return `${text} m²`
}

export function formatDateTime(iso: string, lang: Lang): string {
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return '—'
  try {
    return new Intl.DateTimeFormat(LOCALES[lang], {
      day: '2-digit',
      month: 'short',
      hour: '2-digit',
      minute: '2-digit',
    }).format(date)
  } catch {
    return date.toLocaleString()
  }
}
