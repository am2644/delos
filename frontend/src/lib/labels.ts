import type { TranslationKey } from '../i18n/translations'

type T = (key: TranslationKey) => string

export function spaceLabel(t: T, value: string | null | undefined): string {
  switch (value) {
    case 'Kitchen':
      return t('spaceKitchen')
    case 'Wardrobe':
      return t('spaceWardrobe')
    case 'Living':
      return t('spaceLiving')
    case 'Bedroom':
      return t('spaceBedroom')
    case 'Flooring':
      return t('spaceFlooring')
    case 'Outdoor':
      return t('spaceOutdoor')
    default:
      return value ?? '—'
  }
}

export function styleLabel(t: T, value: string | null | undefined): string {
  switch (value) {
    case 'Modern':
      return t('styleModern')
    case 'Classic':
      return t('styleClassic')
    case 'Minimal':
      return t('styleMinimal')
    default:
      return value ?? '—'
  }
}

export function cityLabel(t: T, value: string | null | undefined): string {
  switch (value) {
    case 'Erbil':
      return t('cityErbil')
    case 'Baghdad':
      return t('cityBaghdad')
    case 'Sulaymaniyah':
      return t('citySulaymaniyah')
    case 'Kirkuk':
      return t('cityKirkuk')
    default:
      return value ?? '—'
  }
}

function statusKey(status: string): TranslationKey {
  switch (status) {
    case 'vip':
      return 'statusVip'
    case 'hot':
      return 'statusHot'
    case 'qualified':
      return 'statusQualified'
    default:
      return 'statusNew'
  }
}

export function statusLabel(t: T, status: string): string {
  return t(statusKey(status))
}

export function budgetTierLabel(t: T, value: string | null | undefined): string {
  switch (value) {
    case 'standard':
      return t('tierStandard')
    case 'premium':
      return t('tierPremium')
    case 'luxury':
      return t('tierLuxury')
    default:
      return t('tierUnknown')
  }
}

export function temperatureLabel(t: T, value: string | null | undefined): string {
  switch (value) {
    case 'hot':
      return t('tempHot')
    case 'warm':
      return t('tempWarm')
    case 'cold':
      return t('tempCold')
    default:
      return value ?? '—'
  }
}

export function pipelineStatusLabel(t: T, value: string | null | undefined): string {
  switch (value) {
    case 'contacted':
      return t('pipelineContacted')
    case 'booked':
      return t('pipelineBooked')
    case 'won':
      return t('pipelineWon')
    case 'lost':
      return t('pipelineLost')
    default:
      return t('pipelineNew')
  }
}

export function interestLabel(value: string): string {
  const text = value.replace(/[_-]+/g, ' ').trim()
  if (!text) return value
  return text.charAt(0).toUpperCase() + text.slice(1)
}
