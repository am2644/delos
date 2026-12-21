import { Diamond } from 'lucide-react'

const BRANDS = [
  'LUBE',
  'CREO',
  'FAER AMBIENTI',
  'FRIGERIO',
  'VITTORIA FRIGERIO',
  'CANTORI',
  'SKEMA',
]

export default function BrandStrip() {
  return (
    <section
      aria-label="Italian brand partners"
      className="marquee-shell overflow-hidden border-b border-delos-dark/10 bg-delos-cream py-6"
    >
      <div className="marquee-track">
        {[0, 1].map((copy) => (
          <div key={copy} className="flex items-center" aria-hidden={copy === 1}>
            {BRANDS.map((brand) => (
              <span key={`${copy}-${brand}`} className="flex items-center">
                <span className="whitespace-nowrap px-6 font-serif text-2xl font-light uppercase tracking-[0.18em] text-delos-dark/35 lg:text-3xl">
                  {brand}
                </span>
                <Diamond className="h-2 w-2 shrink-0 fill-current text-delos-gold/50" />
              </span>
            ))}
          </div>
        ))}
      </div>
    </section>
  )
}
