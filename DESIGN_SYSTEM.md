# Delos International — Design System

> Extracted directly from the official Delos International website
> (`https://www.delos-international.net/en`, inspected `about`, `branches`, `brands`,
> `services`, `projects`, `contact`, and the compiled `app-CGDP9iYR.css`).
> This document is the single source of truth for the Delos AI Design Concierge demo.
> Every token below is taken from the live site — do not "reinterpret" them.

---

## 1. Brand Essence

| Item | Value |
|---|---|
| Brand | Delos International — Italian Luxury Solutions in Iraq |
| Founded | 2020, Erbil (single showroom on 60m Street → 4 showrooms today) |
| Tagline | "Trust The Lion" (lion emblem = strength, protection, trust) |
| Positioning lines | "Italian Luxury Solutions" · "Where Italian craft meets Iraqi homes." · "Concept to Completion" |
| Scale claims | 900+ projects · 7 Italian brands · 4 showrooms · Est. 2020 |
| Partners | **LUBE** (kitchens, est. 1967 Treia) · **CREO Kitchens** (Gruppo LUBE) · **FAER Ambienti** (bedrooms & wardrobes, Gruppo LUBE) · **Frigerio** (furniture, est. 1938 Brianza) · **Vittoria Frigerio** (contemporary luxury, since 2012) · **CANTORI** (artisan furniture, est. 1976 Camerano) · **SKEMA** (premium flooring, est. 1992) |
| Featured models | LUBE *Brera* · CREO *Maxima* · Frigerio *Dao Soft* · CANTORI *George* |
| Services | Italian Kitchens · Dressing Rooms · Laundry Rooms · Italian Furniture · Italian Parquet · Turnkey ("Others") |
| Languages (live site) | EN · AR · IT · KU — **demo scope: EN, AR (Iraqi), KU (Sorani)** |

### Showrooms (real data, used in seed)

| City | Est. | Address | Phone | Hours |
|---|---|---|---|---|
| Erbil | 2020 | Gulan Street, Opposite the Chamber of Commerce | 0750 200 1003 | Sat–Thu 9:00–21:00 |
| Kirkuk | 2021 | Arafa — opposite of Hi city | 0750 600 8200 | Sat–Thu 9:00–22:00 |
| Sulaymaniyah | 2022 | Main street of Malik Mahmood — Near Kobane Bridge | 0772 665 6363 | Sat–Thu 9:00–20:00 |
| Baghdad | 2024 | Karada street 7 — AL-Kasour | 0774 021 0099 | Sat–Thu 10:00–19:00 |

---

## 2. Color Palette (exact tokens from the site's CSS)

| Token | Hex | Role |
|---|---|---|
| `delos-dark` | `#3d2e2a` | Primary brand espresso — dark panels, headings on light, user bubbles |
| `delos-dark-2` | `#2c2220` | Deepest espresso — header/footer bars, hero panel base |
| `delos-gold` | `#c49a7a` | Signature bronze-gold — accents, overlines, hairlines, CTA fills, hovers |
| `delos-gold-light` | `#d4b49a` | Soft gold — gradients, secondary accents, glows on dark |
| `delos-cream` | `#f8f4ef` | Primary light background (page canvas) |
| `delos-ivory` | `#ede7df` | Secondary surface — cards, alternating sections, assistant bubbles |
| `delos-text` | `#1a1614` | Primary text on light |
| `delos-muted` | `#7a6b65` | Secondary text — captions, metadata, helper copy |

**Usage rules**

- The site is built on warm neutrals — **no pure white, no pure black, no cool grays**.
- Gold is used **sparingly and with intent**: 1px hairline borders (`gold/25`–`gold/40`),
  uppercase micro-labels, hover/focus states, primary CTA fill with dark text.
- Dark sections (`delos-dark-2`) pair with cream text + gold accents; light sections use
  cream background + espresso text. Section rhythm alternates dark ↔ cream.
- The `◆` diamond glyph is the brand's separator motif (marquee strip, partner lists).
- Meta theme-color on the live site: `#3d2f25`.

---

## 3. Typography

### Font stacks (loaded from Google Fonts on the live site)

| Role | Font | Weights used |
|---|---|---|
| Display / headings | **Cormorant Garamond** (serif) | 300, 400, 500, 600 + italic 300–400 |
| Body / UI | **Inter** (sans) | 300, 400, 500, 600 |
| Arabic headings & UI | **Cairo** | 300–700 (Amiri serif fallback) |
| Kurdish headings | **Noto Naskh Arabic** | 400–700 |
| Kurdish UI | **Noto Sans Arabic** | 300–700 |

### Type patterns (mirrored from live classes)

- **Overline label** (`.text-overline`): Inter, `0.6875rem` (11px), weight 600,
  `text-transform: uppercase`, `letter-spacing: 0.45em`, colored `delos-gold/60`.
- **Nav links**: Inter, 11px, weight 500, uppercase, `letter-spacing: 0.18em`,
  animated 1px gold underline (`nav-underline`).
- **Marquee / brand strip**: Cormorant Garamond, light (300), uppercase,
  `tracking-wider`, `cream/40` at rest → `gold` on hover, with `gold/20` ◆ separators.
- **Headlines (H1/H2)**: Cormorant Garamond light/regular, large (clamp ~2.5–4.5rem),
  often two-line editorial breaks, optionally one word in *italic*.
- **Body**: Inter light/regular, relaxed leading, `delos-muted` for secondary copy.
- **Buttons & chips**: Inter, 11–12px, weight 500–600, uppercase, wide tracking.

### Arabic / Kurdish (RTL) rules — important

- Set `dir="rtl"` and `lang="ar"` / `lang="ku"` on `<html>`.
- **Letter-spacing must be reset to `0`** for Arabic-script text — tracking breaks
  joined Arabic letterforms. Keep uppercase-logic only where it's harmless.
- Swap `Cormorant Garamond → Cairo` for display and `Inter → Cairo` for UI on Arabic
  (`html[lang="ar"]`); Kurdish (`html[lang="ku"]`) uses Noto Naskh Arabic for display and
  Noto Sans Arabic for UI — matching the live site's stacks.
- Keep **Western (Latin) numerals** for prices/areas — standard for Iraqi luxury retail.
- Mirror layout with logical properties (`ps/pe`, `ms/me`, `start/end`, flex/grid auto-flip).
  WhatsApp/phone numbers and brand names (LUBE, CREO…) stay LTR (wrap with `dir="ltr"`).

---

## 4. Layout, Shape & Motion

- **Container**: `max-width: 1400px`, horizontal padding `1.5rem` (mobile) → `3rem` (lg).
- **Aesthetic**: editorial Italian architectural luxury — generous negative space,
  oversized light serif headlines, thin gold hairlines, calm imagery. **Not** a SaaS
  dashboard, not rounded "chat bubble app" styling.
- **Corners**: predominantly sharp or nearly sharp (0–6px) for imagery and panels;
  `rounded-full` only for icon buttons, pills and chips.
- **Borders**: 1px, `gold/30` on dark, `dark/10` on light. Hairlines, never heavy strokes.
- **Icon buttons**: 36–40px circle, 1px gold/30 border, hover fills gold + icon turns dark.
- **Buttons**:
  - Primary — solid `delos-gold` fill, `delos-dark` text, uppercase tracked, sharp/2px radius.
  - Secondary — transparent, 1px `gold/40` border, cream/gold text, hover fill gold.
- **Imagery**: warm interior photography (oak, marble, amber lighting), full-bleed crops,
  subtle dark gradient overlays for text legibility. Showroom-at-dusk facade is the hero image.
- **Motion**: slow and restrained — 300–500ms ease transitions, underline slide-ins,
  gentle fade-up reveals. No bouncy animations.
- **Chat surface adaptation**: the concierge is presented as a spacious, architectural
  panel (cream canvas, ivory assistant surfaces, espresso user surface, gold hairlines) —
  it must feel like a page of the Delos editorial site, not a widget.

---

## 5. Concierge Demo — Component Tokens

| Element | Treatment |
|---|---|
| Header | `delos-dark-2` bar, stacked serif wordmark `DELOS / INTERNATIONAL`, 11px tracked uppercase nav, gold/30 hairline borders |
| Announcement strip | Uppercase 10px tracked strip: "Italian Luxury Solutions ◆ 4 Showrooms Across Iraq ◆ Trust The Lion" |
| View switcher | Hairline segmented control (Customer Experience / Sales CRM · Demo) |
| Language switch | `EN · AR · KU` — active item gold with underline |
| Quick chips | Transparent pills, 1px `gold/40` border, hover fills gold; uppercase tracked 11px |
| User message | `delos-dark` fill, cream text, sharp corners with one clipped corner |
| Assistant message | `delos-ivory` surface, espresso text, 1px `dark/8` border |
| Catalog card | Cream card, image 16:10, overline brand in gold, serif model name, style + price-tier meta, thin gold hairline footer |
| Estimate card | Dark espresso card, gold overline "INDICATIVE ESTIMATE", large serif range, area/style meta row, muted disclaimer |
| Showroom card | Ivory card, serif city name + est. badge, address/phone/hours rows, gold WhatsApp CTA + directions link |
| CRM table | Cream canvas, espresso header overline row, hairline row dividers, gold status accents, slide-over detail drawer in dark espresso |
| Status tones | `new` = gold, `qualified` = espresso/cream, `hot` = copper/terracotta accent `#b4582f` (derived warm tone, used only for status) |

---

## 6. Voice & Tone

Refined, warm, assured, never salesy or exclamatory. Short editorial sentences.
Think "private design atelier", not "support bot". Trilingual microcopy should sound
native: Iraqi Arabic (colloquial-friendly, e.g. "هلا بيك", "شلون أقدر أساعدك؟") and
Sorani Kurdish (e.g. "بەخێربێیت", "چۆن یارمەتیت بدەم؟"). Brand and model names stay in
Latin script (LUBE, CREO Maxima, Cantori George) in all languages.

---

## 7. Sources

- Home: https://www.delos-international.net/en
- About: https://www.delos-international.net/en/about
- Branches: https://www.delos-international.net/en/branches
- Brands: https://www.delos-international.net/en/brands
- Services: https://www.delos-international.net/en/services
- Projects: https://www.delos-international.net/en/projects
- Contact: https://www.delos-international.net/en/contact
- Theme CSS: https://www.delos-international.net/build/assets/app-CGDP9iYR.css
- Google Fonts: Cormorant Garamond + Inter (and Cairo / Amiri for AR, Noto Sans Arabic / Noto Naskh Arabic for KU)
