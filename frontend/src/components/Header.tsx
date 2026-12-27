import { useI18n } from '../i18n/I18nContext'
import { LANG_META, type Lang } from '../i18n/translations'
import { APP_CATALOG_URL, APP_HOME_URL, assetUrl, navigateTo } from '../lib/url'

const NAV_ITEMS = [
  { key: 'navBrands', path: 'brands' },
  { key: 'navServices', path: 'services' },
  { key: 'navShowrooms', path: 'branches' },
  { key: 'navContact', path: 'contact' },
] as const

interface HeaderProps {
  onOpenCatalog?: () => void
}

export default function Header({ onOpenCatalog }: HeaderProps) {
  const { t, lang, setLang } = useI18n()
  const openCatalog = () => {
    if (onOpenCatalog) onOpenCatalog()
    else navigateTo(APP_CATALOG_URL)
  }

  return (
    <header className="bg-delos-dark-2 text-delos-cream">
      <div className="mx-auto flex max-w-[1400px] flex-wrap items-center justify-between gap-x-6 gap-y-3 px-5 py-3.5 lg:px-12">
        <a
          href={APP_HOME_URL}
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
            const homePath = APP_HOME_URL.replace(/\/$/, '') || '/'
            const current = window.location.pathname.replace(/\/$/, '') || '/'
            event.preventDefault()
            if (current === homePath) {
              window.scrollTo({ top: 0, behavior: 'smooth' })
            } else {
              navigateTo(APP_HOME_URL)
              window.scrollTo({ top: 0 })
            }
          }}
          className="flex items-center gap-3"
        >
          <img
            src={assetUrl('/images/logo.jpg')}
            alt={t('logoAlt')}
            className="h-10 w-10 rounded-full object-cover ring-1 ring-delos-gold/50"
          />
          <span className="leading-none">
            <span className="block font-serif text-[21px] font-medium tracking-[0.22em] text-delos-cream">
              DELOS
            </span>
            <span className="mt-1 block text-[8.5px] font-medium tracking-[0.4em] text-delos-gold">
              INTERNATIONAL
            </span>
          </span>
        </a>

        <nav className="hidden items-center gap-7 xl:flex" aria-label="Delos International">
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
              openCatalog()
            }}
            className={`group relative font-medium uppercase tracking-[0.18em] text-delos-cream/80 transition-colors duration-300 hover:text-delos-gold ${
              lang === 'en' ? 'text-[11px]' : 'text-[14px]'
            }`}
          >
            {t('navCatalog')}
            <span className="absolute -bottom-1 start-0 h-px w-0 bg-delos-gold transition-all duration-300 group-hover:w-full" />
          </a>
          {NAV_ITEMS.map((item) => (
            <a
              key={item.path}
              href={`https://www.delos-international.net/${lang}/${item.path}`}
              target="_blank"
              rel="noopener noreferrer"
              className={`group relative font-medium uppercase tracking-[0.18em] text-delos-cream/80 transition-colors duration-300 hover:text-delos-gold ${
                lang === 'en' ? 'text-[11px]' : 'text-[14px]'
              }`}
            >
              {t(item.key)}
              <span className="absolute -bottom-1 start-0 h-px w-0 bg-delos-gold transition-all duration-300 group-hover:w-full" />
            </a>
          ))}
        </nav>

        <div className="flex items-center gap-3">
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
              openCatalog()
            }}
            className={`font-medium uppercase tracking-[0.16em] text-delos-cream/80 transition-colors duration-300 hover:text-delos-gold xl:hidden ${
              lang === 'en' ? 'text-[10px]' : 'text-[13px]'
            }`}
          >
            {t('navCatalog')}
          </a>
          <div className="flex items-center gap-0.5" role="group" aria-label="Language">
            {(Object.keys(LANG_META) as Lang[]).map((code) => (
              <button
                key={code}
                type="button"
                onClick={() => setLang(code)}
                aria-pressed={lang === code}
                className={`border-b px-1.5 py-1 text-[11px] font-medium tracking-[0.14em] transition-colors duration-300 ${
                  lang === code
                    ? 'border-delos-gold text-delos-gold'
                    : 'border-transparent text-delos-cream/55 hover:text-delos-gold'
                }`}
              >
                {LANG_META[code].label}
              </button>
            ))}
          </div>
        </div>
      </div>
    </header>
  )
}
