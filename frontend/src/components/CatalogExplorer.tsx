import { useEffect, useMemo, useState } from 'react'
import { Search, X } from 'lucide-react'
import { useI18n } from '../i18n/I18nContext'
import { api } from '../lib/api'
import { spaceLabel, styleLabel } from '../lib/labels'
import type { CatalogFilters, CatalogItem } from '../lib/types'
import CatalogCard from './cards/CatalogCard'

interface CatalogExplorerProps {
  initialFilters?: CatalogFilters
  onFiltersChange?: (filters: CatalogFilters) => void
}

const SELECT_CLASS =
  'h-10 cursor-pointer rounded-xl border border-delos-dark/10 bg-delos-cream px-3 text-[11px] font-medium text-delos-text outline-none transition-all duration-300 hover:border-delos-gold/50 focus:border-delos-gold focus:ring-4 focus:ring-delos-gold/15'

const PAGE_SIZE = 48

function uniqueSorted(values: string[]): string[] {
  return Array.from(new Set(values.filter((value) => value.trim()))).sort((a, b) =>
    a.localeCompare(b),
  )
}

export default function CatalogExplorer({ initialFilters, onFiltersChange }: CatalogExplorerProps) {
  const { t } = useI18n()
  const [items, setItems] = useState<CatalogItem[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(false)
  const [reloadKey, setReloadKey] = useState(0)
  const [search, setSearch] = useState(initialFilters?.q ?? '')
  const [category, setCategory] = useState(initialFilters?.category ?? '')
  const [style, setStyle] = useState(initialFilters?.style ?? '')
  const [brand, setBrand] = useState(initialFilters?.brand ?? '')
  const [subcategory, setSubcategory] = useState(initialFilters?.subcategory ?? '')
  const [visibleCount, setVisibleCount] = useState(PAGE_SIZE)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(false)
    api
      .catalog()
      .then((data) => {
        if (cancelled) return
        setItems(data)
        setLoading(false)
      })
      .catch(() => {
        if (cancelled) return
        setError(true)
        setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [reloadKey])

  const categories = useMemo(() => uniqueSorted(items.map((item) => item.category)), [items])
  const styles = useMemo(() => uniqueSorted(items.map((item) => item.style)), [items])
  const brands = useMemo(() => uniqueSorted(items.map((item) => item.brand)), [items])
  const subcategories = useMemo(() => {
    const pool = category ? items.filter((item) => item.category === category) : items
    return uniqueSorted(pool.map((item) => item.subcategory ?? ''))
  }, [items, category])

  useEffect(() => {
    setVisibleCount(PAGE_SIZE)
  }, [search, category, style, brand, subcategory])

  useEffect(() => {
    onFiltersChange?.({
      category: category || undefined,
      style: style || undefined,
      brand: brand || undefined,
      subcategory: subcategory || undefined,
      q: search.trim() || undefined,
    })
  }, [search, category, style, brand, subcategory, onFiltersChange])

  const hasActiveFilters = Boolean(search.trim() || category || style || brand || subcategory)

  const filtered = useMemo(() => {
    const query = search.trim().toLowerCase()
    return items.filter((item) => {
      if (category && item.category !== category) return false
      if (style && item.style !== style) return false
      if (brand && item.brand !== brand) return false
      if (subcategory && (item.subcategory ?? '') !== subcategory) return false
      if (!query) return true
      const haystack =
        `${item.name} ${item.brand} ${item.category} ${item.subcategory ?? ''} ${item.style} ${item.description}`.toLowerCase()
      return haystack.includes(query)
    })
  }, [items, search, category, style, brand, subcategory])

  const visible = filtered.slice(0, visibleCount)

  const clearFilters = () => {
    setSearch('')
    setCategory('')
    setStyle('')
    setBrand('')
    setSubcategory('')
  }

  return (
    <>
      {/* filters */}
      <div className="border-b border-delos-dark/8 bg-delos-ivory/55 px-5 py-3.5 sm:px-7">
        <div className="flex flex-wrap items-center gap-2.5">
          <label className="relative min-w-[220px] flex-1">
            <Search
              className="pointer-events-none absolute start-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-delos-muted"
              aria-hidden="true"
            />
            <input
              type="search"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder={t('catalogSearchPlaceholder')}
              aria-label={t('catalogSearchPlaceholder')}
              className="h-10 w-full rounded-xl border border-delos-dark/10 bg-delos-cream ps-9 pe-3 text-[12px] text-delos-text outline-none transition-all duration-300 placeholder:text-delos-muted/70 hover:border-delos-gold/50 focus:border-delos-gold focus:ring-4 focus:ring-delos-gold/15"
            />
          </label>
          <select
            aria-label={t('catalogFilterCategory')}
            value={category}
            onChange={(event) => {
              setCategory(event.target.value)
              setSubcategory('')
            }}
            className={SELECT_CLASS}
          >
            <option value="">{t('catalogAllCategories')}</option>
            {categories.map((value) => (
              <option key={value} value={value}>
                {spaceLabel(t, value)}
              </option>
            ))}
          </select>
          <select
            aria-label={t('catalogFilterStyle')}
            value={style}
            onChange={(event) => setStyle(event.target.value)}
            className={SELECT_CLASS}
          >
            <option value="">{t('catalogAllStyles')}</option>
            {styles.map((value) => (
              <option key={value} value={value}>
                {styleLabel(t, value)}
              </option>
            ))}
          </select>
          <select
            aria-label={t('catalogFilterBrand')}
            value={brand}
            onChange={(event) => setBrand(event.target.value)}
            className={SELECT_CLASS}
          >
            <option value="">{t('catalogAllBrands')}</option>
            {brands.map((value) => (
              <option key={value} value={value}>
                {value}
              </option>
            ))}
          </select>
          <select
            aria-label={t('catalogFilterSubcategory')}
            value={subcategory}
            onChange={(event) => setSubcategory(event.target.value)}
            className={SELECT_CLASS}
          >
            <option value="">{t('catalogAllSubcategories')}</option>
            {subcategories.map((value) => (
              <option key={value} value={value}>
                {value}
              </option>
            ))}
          </select>
        </div>
        <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
          <span className="text-[10px] font-semibold uppercase tracking-[0.16em] text-delos-muted">
            {loading
              ? t('catalogLoading')
              : t('catalogResults').replace('{n}', String(filtered.length))}
          </span>
          {hasActiveFilters && (
            <button
              type="button"
              onClick={clearFilters}
              className="inline-flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-[0.14em] text-delos-gold transition-colors duration-300 hover:text-delos-dark focus-visible:ring-2 focus-visible:ring-delos-gold/60 focus-visible:outline-none"
            >
              <X className="h-3 w-3" aria-hidden="true" />
              {t('catalogClearFilters')}
            </button>
          )}
        </div>
      </div>

      {/* body */}
      <div className="chat-scroll min-h-0 flex-1 overflow-y-auto bg-delos-cream px-5 py-5 sm:px-7">
        {loading && (
          <div className="flex items-center justify-center py-16 text-[11px] uppercase tracking-[0.16em] text-delos-muted">
            {t('catalogLoading')}
          </div>
        )}
        {!loading && error && (
          <div className="flex flex-col items-center gap-3 py-16 text-center">
            <p className="text-[12.5px] text-delos-muted">{t('catalogLoadError')}</p>
            <button
              type="button"
              onClick={() => setReloadKey((key) => key + 1)}
              className="rounded-full border border-delos-gold/45 px-4 py-2 text-[10px] font-semibold uppercase tracking-[0.14em] text-delos-dark transition-colors duration-300 hover:bg-delos-gold focus-visible:ring-2 focus-visible:ring-delos-gold/60 focus-visible:outline-none"
            >
              {t('catalogRetry')}
            </button>
          </div>
        )}
        {!loading && !error && filtered.length === 0 && (
          <div className="py-16 text-center text-[12.5px] text-delos-muted">
            {t('catalogEmpty')}
          </div>
        )}
        {!loading && !error && filtered.length > 0 && (
          <>
            <div className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3">
              {visible.map((item) => (
                <CatalogCard key={item.id} item={item} />
              ))}
            </div>
            {filtered.length > visibleCount && (
              <div className="mt-5 flex justify-center">
                <button
                  type="button"
                  onClick={() => setVisibleCount((count) => count + PAGE_SIZE)}
                  className="rounded-full border border-delos-gold/45 px-5 py-2.5 text-[10px] font-semibold uppercase tracking-[0.14em] text-delos-dark transition-colors duration-300 hover:border-delos-gold hover:bg-delos-gold focus-visible:ring-2 focus-visible:ring-delos-gold/60 focus-visible:outline-none"
                >
                  {t('catalogLoadMore')}
                </button>
              </div>
            )}
          </>
        )}
      </div>
    </>
  )
}
