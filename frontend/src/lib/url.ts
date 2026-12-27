import type { CatalogFilters } from './types'

const rawBase = (import.meta.env.BASE_URL as string | undefined) ?? '/'

export const APP_BASE_PATH = rawBase.replace(/\/$/, '')
export const APP_HOME_URL = rawBase || '/'
export const APP_CATALOG_URL = `${APP_BASE_PATH}/catalog`

export function assetUrl(path: string): string {
  if (!path) return path
  if (
    /^(?:[a-z][a-z0-9+.-]*:)?\/\//i.test(path) ||
    path.startsWith('data:') ||
    path.startsWith('blob:')
  ) {
    return path
  }
  if (!APP_BASE_PATH) return path
  return path.startsWith('/') ? `${APP_BASE_PATH}${path}` : `${APP_BASE_PATH}/${path}`
}

export function catalogUrl(filters?: CatalogFilters): string {
  const params = new URLSearchParams()
  if (filters?.category) params.set('category', filters.category)
  if (filters?.style) params.set('style', filters.style)
  if (filters?.brand) params.set('brand', filters.brand)
  if (filters?.subcategory) params.set('subcategory', filters.subcategory)
  if (filters?.q && filters.q.trim()) params.set('q', filters.q.trim())
  const query = params.toString()
  return `${APP_CATALOG_URL}${query ? `?${query}` : ''}`
}

export function catalogFiltersFromSearch(search: string): CatalogFilters {
  const params = new URLSearchParams(search)
  const filters: CatalogFilters = {}
  const category = params.get('category')
  const style = params.get('style')
  const brand = params.get('brand')
  const subcategory = params.get('subcategory')
  const q = params.get('q')
  if (category) filters.category = category
  if (style) filters.style = style
  if (brand) filters.brand = brand
  if (subcategory) filters.subcategory = subcategory
  if (q) filters.q = q
  return filters
}

export function navigateTo(url: string): void {
  window.history.pushState({}, '', url)
  window.dispatchEvent(new PopStateEvent('popstate'))
}

const BRAND_SITES: Record<string, string> = {
  LUBE: 'https://www.cucinelube.it/en/',
  CREO: 'https://www.creokitchens.it/en/',
  'FAER Ambienti': 'https://www.faer.it/en/',
  Frigerio: 'https://www.frigerio.com/en',
  'Vittoria Frigerio': 'https://www.vittoriafrigerio.it/en',
  CANTORI: 'https://www.cantori.it/en/',
  SKEMA: 'https://www.skema.eu/en/',
}

export function officialSiteUrl(item: { brand: string; source_url?: string }): string {
  if (item.source_url) return item.source_url
  return BRAND_SITES[item.brand] ?? ''
}
