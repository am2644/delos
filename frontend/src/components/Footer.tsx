import { useI18n } from '../i18n/I18nContext'

export default function Footer() {
  const { t } = useI18n()

  return (
    <footer className="border-t border-delos-dark/10 bg-delos-cream">
      <div className="mx-auto flex max-w-[1400px] flex-col items-center justify-between gap-2 px-5 py-6 text-center sm:flex-row lg:px-12">
        <p className="text-[9.5px] font-medium uppercase tracking-[0.22em] text-delos-muted">
          {t('footerLeft')}
        </p>
        <p className="text-[9.5px] font-medium uppercase tracking-[0.22em] text-delos-gold/90">
          {t('footerDemo')}
        </p>
      </div>
    </footer>
  )
}
