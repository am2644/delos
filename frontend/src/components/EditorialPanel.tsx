import { ArrowRight, ArrowUpRight, Diamond, Sparkles } from 'lucide-react'
import { useI18n } from '../i18n/I18nContext'
import { APP_CATALOG_URL, assetUrl } from '../lib/url'

interface EditorialPanelProps {
  onOpenChat: () => void
  onOpenCatalog?: () => void
}

export default function EditorialPanel({ onOpenChat, onOpenCatalog }: EditorialPanelProps) {
  const { t, lang } = useI18n()
  const rtl = lang !== 'en'

  const stats = [
    { value: '900+', label: t('statProjects') },
    { value: '7', label: t('statBrands') },
    { value: '4', label: t('statShowrooms') },
    { value: '2020', label: t('statEstablished') },
  ]

  return (
    <section className="relative flex flex-col overflow-hidden bg-delos-dark-2 text-delos-cream lg:min-h-[calc(100vh-6.5rem)]">
      <img
        src={assetUrl('/images/hero.webp')}
        alt={t('heroImageAlt')}
        className="absolute inset-0 h-full w-full object-cover object-[50%_42%]"
      />
      <div className="absolute inset-0 bg-linear-to-t from-delos-dark-2 via-delos-dark-2/75 to-delos-dark-2/45" />
      <div
        className={`absolute inset-0 ${
          rtl ? 'bg-linear-to-l' : 'bg-linear-to-r'
        } from-delos-dark-2/95 via-delos-dark-2/55 to-transparent`}
      />

      <div className="relative z-10 mx-auto flex w-full max-w-[1400px] flex-1 flex-col justify-between gap-12 px-5 py-12 sm:px-8 lg:px-12 lg:py-16">
        <div className="max-w-3xl">
          <p className="text-overline text-delos-gold-light">{t('heroOverline')}</p>
          <h1 className="mt-6 font-serif text-[46px] font-light leading-[0.95] text-delos-cream sm:text-7xl xl:text-[92px]">
            {t('heroTitleA')}
            <br />
            <em className="italic text-delos-gold-light">{t('heroTitleB')}</em>
          </h1>
          <p className="mt-7 max-w-xl text-sm font-normal leading-relaxed text-delos-cream/85 sm:text-base">
            {t('heroBody')}
          </p>

          <div className="mt-9 flex flex-wrap items-center gap-3.5">
            <button
              type="button"
              onClick={onOpenChat}
              className="inline-flex items-center gap-2.5 rounded-[2px] bg-delos-gold px-6 py-3.5 text-[11px] font-semibold uppercase tracking-[0.18em] text-delos-dark transition-colors duration-300 hover:bg-delos-gold-light"
            >
              <Sparkles className="h-4 w-4" />
              {t('heroCta')}
            </button>
            <a
              href={`https://www.delos-international.net/${lang}/branches`}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-2 rounded-[2px] border border-delos-cream/45 px-6 py-3.5 text-[11px] font-medium uppercase tracking-[0.18em] text-delos-cream transition-colors duration-300 hover:border-delos-gold hover:text-delos-gold"
            >
              {t('heroCtaSecondary')}
              <ArrowUpRight className="h-3.5 w-3.5" />
            </a>
            <a
              href={APP_CATALOG_URL}
              onClick={(event) => {
                if (
                  event.button !== 0 ||
                  event.metaKey ||
                  event.ctrlKey ||
                  event.shiftKey ||
                  event.altKey
                ) {
                  return
                }
                event.preventDefault()
                if (onOpenCatalog) onOpenCatalog()
                else window.location.assign(APP_CATALOG_URL)
              }}
              className="inline-flex items-center gap-2 rounded-[2px] border border-delos-cream/45 px-6 py-3.5 text-[11px] font-medium uppercase tracking-[0.18em] text-delos-cream transition-colors duration-300 hover:border-delos-gold hover:text-delos-gold"
            >
              {t('heroCtaCatalog')}
              <ArrowRight className="h-3.5 w-3.5 rtl:rotate-180" />
            </a>
          </div>
        </div>

        <div className="max-w-3xl">
          <div className="grid max-w-2xl grid-cols-2 gap-x-6 gap-y-6 border-t border-delos-gold/25 pt-6 sm:grid-cols-4">
            {stats.map((stat) => (
              <div key={stat.label}>
                <span className="block font-serif text-3xl font-light leading-none text-delos-cream xl:text-4xl">
                  {stat.value}
                </span>
                <span className="mt-2 block text-[9px] font-medium uppercase tracking-[0.22em] text-delos-cream/50">
                  {stat.label}
                </span>
              </div>
            ))}
          </div>

          <div className="mt-7 flex flex-wrap items-center gap-x-3 gap-y-2">
            <span className="text-[10px] font-semibold uppercase tracking-[0.3em] text-delos-gold/90">
              {t('trustLion')}
            </span>
            <Diamond className="h-2 w-2 fill-current text-delos-gold/60" />
            <span className="text-[10px] font-medium uppercase tracking-[0.18em] text-delos-cream/55">
              {t('heroCities')}
            </span>
          </div>
        </div>
      </div>
    </section>
  )
}
