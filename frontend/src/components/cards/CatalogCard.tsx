import { useCallback, useEffect, useMemo, useState } from 'react'
import { createPortal } from 'react-dom'
import { ArrowUpRight, ChevronLeft, ChevronRight, Images, X } from 'lucide-react'
import { useI18n } from '../../i18n/I18nContext'
import { spaceLabel, styleLabel } from '../../lib/labels'
import type { CatalogItem } from '../../lib/types'
import { assetUrl, officialSiteUrl } from '../../lib/url'

export default function CatalogCard({ item }: { item: CatalogItem }) {
  const { t, dir } = useI18n()
  const [lightboxOpen, setLightboxOpen] = useState(false)
  const [activeIndex, setActiveIndex] = useState(0)

  const images = useMemo(() => {
    const list = (item.gallery_images ?? []).filter((src) => Boolean(src)).map(assetUrl)
    if (list.length > 0) return list
    return item.image_url ? [assetUrl(item.image_url)] : []
  }, [item.gallery_images, item.image_url])
  const hasGallery = images.length > 1

  const showPrevious = useCallback(() => {
    if (images.length < 2) return
    setActiveIndex((index) => (index - 1 + images.length) % images.length)
  }, [images.length])

  const showNext = useCallback(() => {
    if (images.length < 2) return
    setActiveIndex((index) => (index + 1) % images.length)
  }, [images.length])

  const closeLightbox = useCallback(() => setLightboxOpen(false), [])

  useEffect(() => {
    if (!lightboxOpen) return
    const previousOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.preventDefault()
        event.stopPropagation()
        closeLightbox()
      } else if (event.key === 'ArrowRight') {
        event.preventDefault()
        event.stopPropagation()
        if (dir === 'rtl') showPrevious()
        else showNext()
      } else if (event.key === 'ArrowLeft') {
        event.preventDefault()
        event.stopPropagation()
        if (dir === 'rtl') showNext()
        else showPrevious()
      }
    }
    window.addEventListener('keydown', onKeyDown, true)
    return () => {
      window.removeEventListener('keydown', onKeyDown, true)
      document.body.style.overflow = previousOverflow
    }
  }, [lightboxOpen, dir, showPrevious, showNext, closeLightbox])

  const openLightbox = () => {
    if (!hasGallery) return
    setActiveIndex(0)
    setLightboxOpen(true)
  }

  const activeImage = images[activeIndex] ?? assetUrl(item.image_url)
  const officialUrl = officialSiteUrl(item)
  const officialLabel = t('viewOnOfficialSite').replace('{brand}', item.brand)

  return (
    <>
      <article className="overflow-hidden rounded-2xl border border-delos-dark/8 bg-delos-cream shadow-[0_2px_12px_-6px_rgba(44,34,32,0.12)]">
        <div className="flex">
          {hasGallery ? (
            <button
              type="button"
              onClick={openLightbox}
              aria-label={`${item.brand} ${item.name} — ${t('viewGallery')}`}
              className="group relative w-28 shrink-0 cursor-zoom-in overflow-hidden bg-delos-ivory text-start focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-delos-gold/60 focus-visible:outline-none sm:w-40"
            >
              <img
                src={assetUrl(item.image_url)}
                alt={`${item.brand} ${item.name}`}
                loading="lazy"
                className="absolute inset-0 h-full w-full object-cover transition-transform duration-500 group-hover:scale-[1.03]"
              />
              <span
                className="pointer-events-none absolute bottom-2 start-2 inline-flex items-center gap-1 rounded-full border border-delos-cream/25 bg-delos-dark-2/75 px-2 py-0.5 text-[9px] font-medium tracking-[0.08em] text-delos-cream backdrop-blur-sm"
                dir="ltr"
              >
                <Images className="h-2.5 w-2.5 text-delos-gold-light" aria-hidden="true" />
                1 / {images.length}
              </span>
            </button>
          ) : (
            <div className="relative w-28 shrink-0 bg-delos-ivory sm:w-40">
              <img
                src={assetUrl(item.image_url)}
                alt={`${item.brand} ${item.name}`}
                loading="lazy"
                className="absolute inset-0 h-full w-full object-cover"
              />
            </div>
          )}

          <div className="flex min-w-0 flex-1 flex-col p-4 sm:p-[18px]">
            <div className="flex flex-wrap items-center justify-between gap-x-2 gap-y-1">
              <span className="text-overline text-delos-gold">{item.brand}</span>
              <span className="text-[9px] font-medium uppercase tracking-[0.18em] text-delos-muted">
                {spaceLabel(t, item.category)} · {styleLabel(t, item.style)}
              </span>
            </div>

            <h3 className="mt-1 font-serif text-[22px] font-medium leading-tight text-delos-text sm:text-2xl">
              {item.name}
            </h3>

            <p className="mt-1.5 line-clamp-2 text-[11.5px] leading-relaxed text-delos-muted">
              {item.description}
            </p>

            <div className="mt-auto flex items-baseline justify-between gap-2 border-t border-delos-gold/25 pt-2.5 text-[11px] text-delos-dark">
              <span className="font-medium">{t('priceOnRequest')}</span>
              <span className="text-delos-muted">{t('tailoredQuote')}</span>
            </div>
            {officialUrl && (
              <a
                href={officialUrl}
                target="_blank"
                rel="noopener noreferrer"
                className="mt-2 inline-flex items-center gap-1 text-[9.5px] font-semibold uppercase tracking-[0.14em] text-delos-gold transition-colors duration-300 hover:text-delos-dark focus-visible:ring-2 focus-visible:ring-delos-gold/60 focus-visible:outline-none"
              >
                {officialLabel}
                <ArrowUpRight className="h-3 w-3" aria-hidden="true" />
              </a>
            )}
          </div>
        </div>
      </article>

      {lightboxOpen &&
        createPortal(
          <div
            className="fixed inset-0 z-[100] flex items-center justify-center bg-delos-dark-2/95 p-3 backdrop-blur-sm sm:p-6"
            role="dialog"
            aria-modal="true"
            aria-label={`${item.brand} ${item.name} — ${t('viewGallery')}`}
            onMouseDown={(event) => {
              if (event.target === event.currentTarget) closeLightbox()
            }}
          >
            <div className="flex h-full max-h-[92vh] w-full max-w-5xl flex-col overflow-hidden rounded-[6px] border border-delos-gold/35 bg-delos-dark-2 shadow-[0_40px_120px_-30px_rgba(0,0,0,0.8)]">
              <div className="flex items-center justify-between gap-3 border-b border-delos-gold/20 px-4 py-3 sm:px-5">
                <div className="min-w-0">
                  <p className="text-overline text-delos-gold-light">{item.brand}</p>
                  <h4 className="mt-0.5 truncate font-serif text-lg leading-tight font-medium text-delos-cream sm:text-xl">
                    {item.name}
                  </h4>
                </div>
                <div className="flex shrink-0 items-center gap-2 sm:gap-3">
                  <span
                    className="text-[10px] font-medium tracking-[0.16em] text-delos-cream/70"
                    dir="ltr"
                  >
                    {activeIndex + 1} / {images.length}
                  </span>
                  <button
                    type="button"
                    onClick={closeLightbox}
                    aria-label={t('closeGallery')}
                    autoFocus
                    className="flex h-9 w-9 items-center justify-center rounded-full border border-delos-gold/35 text-delos-cream/80 transition-colors duration-300 hover:border-delos-gold hover:bg-delos-gold hover:text-delos-dark focus-visible:ring-2 focus-visible:ring-delos-gold/60 focus-visible:outline-none"
                  >
                    <X className="h-4 w-4" />
                  </button>
                </div>
              </div>

              <div className="relative flex min-h-0 flex-1 items-center justify-center bg-delos-dark-2 p-2 sm:p-4">
                {hasGallery && (
                  <>
                    <button
                      type="button"
                      onClick={showPrevious}
                      aria-label={t('previousImage')}
                      className="absolute start-2 top-1/2 z-10 flex h-10 w-10 -translate-y-1/2 items-center justify-center rounded-full border border-delos-gold/40 bg-delos-dark/70 text-delos-gold-light transition-colors duration-300 hover:bg-delos-gold hover:text-delos-dark focus-visible:ring-2 focus-visible:ring-delos-gold/60 focus-visible:outline-none sm:start-4"
                    >
                      <ChevronLeft className="h-5 w-5 rtl:rotate-180" />
                    </button>
                    <button
                      type="button"
                      onClick={showNext}
                      aria-label={t('nextImage')}
                      className="absolute end-2 top-1/2 z-10 flex h-10 w-10 -translate-y-1/2 items-center justify-center rounded-full border border-delos-gold/40 bg-delos-dark/70 text-delos-gold-light transition-colors duration-300 hover:bg-delos-gold hover:text-delos-dark focus-visible:ring-2 focus-visible:ring-delos-gold/60 focus-visible:outline-none sm:end-4"
                    >
                      <ChevronRight className="h-5 w-5 rtl:rotate-180" />
                    </button>
                  </>
                )}
                <img
                  src={activeImage}
                  alt={`${item.brand} ${item.name} — ${activeIndex + 1} / ${images.length}`}
                  className="max-h-[58vh] w-auto max-w-full object-contain sm:max-h-[62vh]"
                />
              </div>

              {hasGallery && (
                <div className="chat-scroll flex gap-2 overflow-x-auto border-t border-delos-gold/20 bg-delos-dark-2/90 px-3 py-3 sm:px-4">
                  {images.map((src, index) => (
                    <button
                      key={`${src}-${index}`}
                      type="button"
                      onClick={() => setActiveIndex(index)}
                      aria-label={`${t('viewGallery')} ${index + 1}`}
                      aria-current={index === activeIndex ? 'true' : undefined}
                      className={`h-12 w-16 shrink-0 overflow-hidden rounded-[2px] border transition-all duration-300 focus-visible:ring-2 focus-visible:ring-delos-gold/60 focus-visible:outline-none ${
                        index === activeIndex
                          ? 'border-delos-gold opacity-100 ring-1 ring-delos-gold/70'
                          : 'border-delos-cream/15 opacity-55 hover:opacity-100'
                      }`}
                    >
                      <img
                        src={src}
                        alt=""
                        loading="lazy"
                        className="h-full w-full object-cover"
                      />
                    </button>
                  ))}
                </div>
              )}
            </div>
          </div>,
          document.body,
        )}
    </>
  )
}
