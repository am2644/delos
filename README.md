# Delos International — AI Design Concierge (Phase 2)

A luxury, trilingual (**English · Iraqi Arabic · Sorani Kurdish**) AI Sales & Design
Concierge for **Delos International** — Italian luxury kitchens, wardrobes and living
collections in Iraq.

**Phase 1** delivered the UI/UX, data model and a mocked conversational agent.
**Phase 2** replaces the mock with a modular, production-grade **LangGraph AI agent**
featuring tool calling, SQLite FTS5 catalog retrieval, **lead scoring & labeling**,
**admin notifications**, and **strict least-privilege data access** — while keeping the
entire Customer Experience UI and card contracts intact.

Catalog retrieval now uses **SQLite as the single source of truth** (`CatalogItem` +
`catalog_fts`), pricing is **quote-only** (no fabricated list prices anywhere), and
catalog cards expose a **multi-image WebP lightbox gallery**.

See [`DESIGN_SYSTEM.md`](./DESIGN_SYSTEM.md) for the brand analysis extracted from
[delos-international.net](https://www.delos-international.net/en).

---

## Architecture

```
POST /api/chat
      │
      ▼
  FastAPI router (UUIDv4 check · 2000-char cap · per-IP rate limit · locale hint)
      │
      ▼
  get_agent_service()  ── AGENT_MODE=mock (or no LLM key) ──► MockAgentService
      │                                                       (offline fallback)
      ▼ AGENT_MODE=llm
  LangGraphAgentService  (backend/app/agent/ — zero FastAPI imports)
      │
      ▼  StateGraph (async ainvoke)
  load_context ─► concierge_agent ◄─► tool_executor   (max 4 tool iterations)
                        │                   │
                        │                   ├─ search_catalog_rag ──► BaseCatalogRetriever
                        │                   │        └─ SQLiteFTSCatalogRetriever (catalog_fts · bm25 + SQL filters)
                        │                   ├─ calculate_price_estimate ─► estimate_service
                        │                   └─ find_nearest_showroom ─► ReadOnlyShowroomRepo
                        ▼
               analyze_and_score_lead (.with_structured_output)
                        │  persists ONLY via ScopedLeadRepo.upsert_current_lead
                        ▼
              notify_admin (if status hot/vip OR intent_score ≥ 75)
                        │  ScopedLeadRepo.claim_admin_notification() — atomic once-only
                        ▼
              NotificationService ─► DatabaseNotifier (+ optional WebhookNotifier)
```

**Key properties**

- **Channel-agnostic engine:** everything under `backend/app/agent/` has zero FastAPI
  imports — reusable for WhatsApp / Instagram Direct / CLI workers later.
- **Least-privilege data access:** LLM tools receive only narrow repositories injected
  through LangGraph `RunnableConfig` (never as LLM-controlled tool arguments). The
  conversational LLM has **no raw DB or write tools**; lead persistence happens only in
  the dedicated analyzer node.
- **SQLite FTS5 retrieval (single source of truth):** `CatalogItem` rows store the rich
  English description, `subcategory`, `pricing_mode`, `search_text` and
  `gallery_images_json`. A contentful `catalog_fts` FTS5 table mirrors them 1:1
  (`rowid == catalog_items.id`, kept in sync by SQLite triggers) and is queried with
  `bm25` ranking plus SQL filters (`brand`, `category`, `style`, `subcategory`). If FTS
  yields no match the retriever falls back to a clean LIKE/filter search over
  `CatalogItem`. `BaseCatalogRetriever` stays intact for a future vector retriever.
- **Quote-only pricing (no fabricated list prices):** Delos does not publish list prices
  online, so `CatalogItem` stores no price columns. `calculate_price_estimate` and
  `POST /api/estimate` return structured `quote_required` guidance (every piece is
  quoted individually after a site survey and 3D design session); no `estimate_card` is
  ever emitted. Standalone furniture (`per_unit`: tables, chairs, benches, sideboards,
  sofas, armchairs, beds, night sets, mirrors, lighting, decorations) is quoted by
  dimensions, finish and quantity — never m²; for architectural spaces (`per_sqm`:
  kitchens, wardrobes, flooring, walk-in closets, compositions) approximate area is
  helpful context for the showroom team.
- **Multi-image gallery lightbox:** `CatalogCard` shows an image-count pill (`1 / 5`) and
  opens an RTL-safe espresso/gold lightbox with prev/next controls, thumbnails, keyboard
  arrows, Escape/backdrop close and up to 5 WebP images per model.
- **No invented pricing:** the LLM can never state, guess or imply a price — the pricing
  tool always returns structured quote-required guidance; final quotes come from a
  Delos showroom after a site survey and 3D design session.
- **Idempotent admin alerts:** high-value leads (`hot`/`vip` or `intent_score ≥ 75`)
  trigger exactly one notification via an atomic SQL claim.

---

## Repository layout

```
.
├── DESIGN_SYSTEM.md                 # Brand tokens & design rules (from the live Delos site)
├── README.md
├── catalog/                         # Scraped brand catalogues → catalog_items.jsonl (all brands)
│   ├── manifest.json                # LUBE scrape category tree + counts
│   ├── catalog_items.jsonl          # Merged DB-ready rows (subcategory, pricing_mode, search_text, gallery_images)
│   ├── errors.log
│   ├── cucine-lube/<category>/<subcategory>/<model>/{metadata.json, description.md, images/*.webp}
│   ├── frigerio/                    # Frigerio (frigerio.com)
│   ├── vittoria-frigerio/           # Vittoria Frigerio (vittoriafrigerio.it)
│   ├── cantori/                     # CANTORI (cantori.it)
│   ├── skema/                       # SKEMA (skema.eu)
│   ├── creo/                        # CREO Kitchens (creokitchens.it)
│   └── faer/                        # FAER Ambienti (faer.it)
├── scripts/
│   ├── scrape_cucine_lube.py        # Polite, resumable Cucine LUBE scraper → catalog/
│   ├── scrape_brands.py             # Polite, resumable partner-brand scraper → catalog/<brand>/
│   └── ingest_catalog.py            # DB upsert + frontend WebP assets + catalog_fts rebuild
├── backend/                         # FastAPI + SQLAlchemy (SQLite) + Pydantic v2
│   ├── requirements.txt
│   ├── pytest.ini
│   ├── .env.example                 # All supported environment variables
│   ├── scripts/
│   │   └── reindex_catalog.py       # Rebuild catalog_fts (SQLite FTS5) from CatalogItem
│   ├── tests/                       # 23 offline pytest tests (zero real API calls)
│   └── app/
│       ├── main.py                  # FastAPI app, CORS, lifespan (tables + seed + auto-index)
│       ├── config.py                # pydantic-settings (all env vars centralized)
│       ├── database.py              # Engine / session / Base + SQLite schema migration helper
│       ├── validation.py            # Pure UUIDv4 session-id validation
│       ├── security.py              # Per-IP rate limiter + optional X-Admin-Key dependency
│       ├── models.py                # CatalogItem (+ subcategory, pricing_mode, search_text, gallery_images_json), ...
│       ├── catalog_utils.py         # Subcategory/pricing defaults, search_text builder, legacy backfill
│       ├── schemas.py               # Pydantic API + card schemas (gallery_images, pricing_mode); hardened ChatRequest
│       ├── seed.py                  # Real Delos showrooms, brands, featured models
│       ├── repositories/            # Restricted data-access layer (Step 1)
│       │   ├── catalog_repo.py      #   ReadOnlyCatalogRepo (get_all/get_by_id/filter_items)
│       │   ├── showroom_repo.py     #   ReadOnlyShowroomRepo (get_all/find_by_city)
│       │   ├── lead_repo.py         #   ScopedLeadRepo (get/upsert non-destructive merge/atomic claim)
│       │   └── conversation_repo.py #   ScopedConversationRepo (read-only history)
│       ├── agent/                   # Channel-agnostic AI engine (no FastAPI imports)
│       │   ├── graph.py             # LangGraph StateGraph nodes + edges
│       │   ├── service.py           # LangGraphAgentService(BaseAgentService)
│       │   ├── tools.py             # Pydantic-validated tools + RunnableConfig injection
│       │   ├── state.py             # AgentState + LeadAnalysisSchema
│       │   ├── prompts.py           # Concierge persona + analyzer prompts
│       │   ├── llm.py               # OpenAI/Anthropic/OpenAI-compatible factory (+ test hook)
│       │   ├── normalizers.py       # Canonical category/style/brand/label normalization
│       │   └── rag/                 # Swappable retrieval layer (SQLite FTS5)
│       │       ├── base.py          #   BaseCatalogRetriever contract
│       │       ├── indexer.py       #   catalog_fts schema/triggers, rebuild + 1:1 parity ensure
│       │       └── retriever.py     #   SQLiteFTSCatalogRetriever (bm25 + SQL filters + LIKE fallback)
│       ├── routers/
│       │   ├── chat.py              # POST /api/chat, GET /api/chat/{session_id}
│       │   ├── catalog.py           # GET  /api/catalog?style=&category=
│       │   ├── showrooms.py         # GET  /api/showrooms
│       │   ├── estimate.py          # POST /api/estimate (structured quote guidance)
│       │   ├── leads.py             # GET  /api/leads (X-Admin-Key when configured)
│       │   └── notifications.py     # GET /api/notifications, POST /api/notifications/{id}/read
│       └── services/
│           ├── agent_service.py     # BaseAgentService + MockAgentService + get_agent_service()
│           ├── estimate_service.py  # quote guidance (no list prices; per-unit/per-m² wording)
│           └── notification_service.py # BaseNotifier, DatabaseNotifier, WebhookNotifier
└── frontend/                        # React 19 + Vite + TypeScript + Tailwind CSS v4 + lucide-react
    ├── public/images/               # Optimized imagery from the official Delos site
    └── src/
        ├── App.tsx                  # Customer Experience / Sales CRM view switch
        ├── i18n/                    # EN / AR-IQ / KU translations + RTL context
        ├── lib/                     # Typed API client (admin key), types, formatters, labels
        └── components/              # Header, EditorialPanel, ConciergeWidget, cards/*, CrmView, LeadDrawer
```

---

## Run locally

**Prerequisites:** Python 3.10+ and Node.js 18+.

### 1. Backend (FastAPI — port 8000)

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # optional — fill in LLM_API_KEY to enable the real LLM agent
uvicorn app.main:app --reload --port 8000
```

- **Upgrading from Phase 1:** the `Lead` table gained new columns
  (`intent_score`, `budget_tier`, `labels_json`, `admin_notified`, `channel`) and a new
  `admin_notifications` table. Delete the old demo database once so it is recreated with
  the new schema:

  ```bash
  rm -f backend/delos.db
  ```

  On next start `delos.db` is created/migrated, seeded with the 4 real showrooms and 13
  catalog pieces, and the SQLite FTS5 `catalog_fts` index is ensured/auto-synced from
  `CatalogItem` (no external vector store).

- **Load the full scraped brand catalogues** (857 scraped models → 866 catalog rows:
  LUBE 203 · CANTORI 284 · Vittoria Frigerio 144 · Frigerio 132 · FAER Ambienti 52 ·
  SKEMA 35 · CREO 16; categories: Kitchen, Wardrobe, Living, Bedroom, Flooring, Outdoor).
  Run from the project root (using the backend virtualenv):

  ```bash
  backend/.venv/bin/python scripts/scrape_cucine_lube.py   # LUBE catalogue (201 models; resumable)
  backend/.venv/bin/python scripts/scrape_brands.py        # Frigerio · Vittoria Frigerio · CANTORI · SKEMA · CREO · FAER
  backend/.venv/bin/python scripts/scrape_brands.py --merge-only  # re-merge catalog/<brand>/catalog_items.jsonl
  backend/.venv/bin/python scripts/ingest_catalog.py       # gallery assets + DB upsert + catalog_fts rebuild
  ```

- **Agent modes:** `AGENT_MODE=llm` (default) uses the LangGraph agent. If no
  `LLM_API_KEY` / `LLM_BASE_URL` is configured, the backend logs a warning and
  transparently falls back to `MockAgentService` so the demo still works offline.
  `AGENT_MODE=mock` forces the deterministic mock.
- **Reindex the catalog manually** (rebuilds `catalog_fts` from `CatalogItem`; from
  project root):

  ```bash
  backend/.venv/bin/python backend/scripts/reindex_catalog.py          # rebuild catalog_fts
  backend/.venv/bin/python backend/scripts/reindex_catalog.py --force  # accepted for compatibility
  ```

- Interactive API docs: <http://localhost:8000/docs>
- Health check: <http://localhost:8000/api/health>

### 2. Frontend (Vite — port 5173)

```bash
cd frontend
npm install
npm run dev
```

Open <http://localhost:5173>.

> The frontend calls `http://localhost:8000` by default. To point elsewhere, create
> `frontend/.env.local` with `VITE_API_BASE_URL=http://host:port`.

---

## Configuration

All settings live in [`backend/app/config.py`](./backend/app/config.py) (pydantic-settings)
and are documented in [`backend/.env.example`](./backend/.env.example). Environment
variables override `backend/.env` / project-root `.env`.

| Variable | Default | Purpose |
|---|---|---|
| `DATABASE_URL` | `sqlite:///backend/delos.db` | SQLAlchemy database URL |
| `CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | Comma-separated allowed origins |
| `AGENT_MODE` | `llm` | `llm` (LangGraph) or `mock` (offline fallback) |
| `LLM_PROVIDER` | `openai` | `openai` or `anthropic` |
| `LLM_BASE_URL` | – | OpenAI-compatible gateway URL (e.g. OpenRouter) |
| `LLM_MODEL` | `gpt-4o-mini` | Main concierge chat model |
| `LLM_ANALYZER_MODEL` | – | Optional faster/cheaper lead-analysis model |
| `LLM_API_KEY` | – | Provider API key |
| `LLM_TEMPERATURE` | `0.4` | Sampling temperature |
| `STT_BASE_URL` | `https://api.openai.com/v1` | OpenAI-compatible gateway for voice transcription (`/audio/transcriptions`) |
| `STT_API_KEY` | – | Speech-to-text API key; blank disables voice input |
| `STT_MODEL` | `gpt-4o-mini-transcribe` | Speech-to-text model |
| `STT_TIMEOUT_SECONDS` | `60` | Upstream transcription timeout |
| `STT_MAX_AUDIO_BYTES` | `10485760` | Maximum voice upload size (10 MB) |
| `RAG_TOP_K` | `3` | Default number of FTS5 retrieval results |
| `ADMIN_API_KEY` | – | When set, all admin/CRM endpoints require matching `X-Admin-Key` |
| `ADMIN_WEBHOOK_URL` | – | Optional webhook: Telegram Bot API, Slack, Discord, or n8n |
| `ADMIN_NOTIFY_INTENT_THRESHOLD` | `75` | Intent score threshold for admin alerts |
| `WEBHOOK_TIMEOUT_SECONDS` | `3.0` | Webhook timeout (failures never break chat) |
| `MAX_TOOL_ITERATIONS` | `4` | Tool-call loop cap per turn |
| `HISTORY_MESSAGES_LIMIT` | `12` | Recent messages loaded as conversation context |
| `RATE_LIMIT_PER_MINUTE` | `60` | Per-IP in-memory rate limit for `/api/chat`, `/api/estimate` & voice transcription |

---

## Phase 2 agent details

### LangGraph workflow (`backend/app/agent/graph.py`)

State: `messages`, `session_id`, `channel`, `locale`, `cards`, `lead_profile`,
`tool_iterations`, `should_notify_admin` (+ `user_message`, `max_tool_iterations`,
`reply`).

1. **`load_context`** — loads recent conversation history (`ScopedConversationRepo`) and
   the current lead (`ScopedLeadRepo`) from server-side config. **Resets `cards = []`
   and `tool_iterations = 0` every turn** so old cards are never re-emitted.
2. **`concierge_agent`** — luxury Italian design-consultant persona bound to the three
   tools. Responds in English / Iraqi Arabic / Sorani Kurdish, using `locale` as a
   tie-breaker on short inputs; qualifies the lead naturally. Once `tool_iterations`
   reaches `max_tool_iterations`, tools are unbound to force a final answer.
3. **`tool_executor`** — runs tool calls with repos/retriever/card-sink injected through
   `RunnableConfig`, increments `tool_iterations`, and collects structured cards
   (`catalog_card`, `showroom_card`) without bloating LLM context.
4. **`analyze_and_score_lead`** — calls `.with_structured_output(LeadAnalysisSchema)`
   (using `LLM_ANALYZER_MODEL` when configured) to extract/score `customer_name`,
   `phone`, `city`, `space_type`, `area_sqm`, `preferred_style`, `budget_tier`
   (`unknown|standard|premium|luxury`), `estimated_budget`, `intent_score` (0–100),
   `labels`, `status` (`new|qualified|hot|vip`) and `ai_summary`. Persists **only**
   through `ScopedLeadRepo.upsert_current_lead()` (non-destructive merge).
5. **`notify_admin`** — runs when `status in ("hot", "vip")` OR `intent_score ≥ 75`.
   Calls `ScopedLeadRepo.claim_admin_notification()` (atomic SQL UPDATE); only the
   single caller that wins the claim dispatches via `NotificationService`.

### Tools (`backend/app/agent/tools.py`)

| Tool | Arguments (LLM-controlled) | Behaviour |
|---|---|---|
| `search_catalog_rag` | `query` (English-normalized), optional `brand`, `category`, `style`, `subcategory` | Queries `SQLiteFTSCatalogRetriever` (FTS5 + SQL filters + LIKE fallback); strictly deduplicated `catalog_card`s by item id |
| `calculate_price_estimate` | optional `area_sqm` (context only), optional `catalog_item_id`, `style`, `brand`, `subcategory` | Always returns structured `quote_required` guidance (no prices, no m² math, no `estimate_card`) + `catalog_card`; `per_unit` furniture mentions dimensions/finish/quantity |
| `find_nearest_showroom` | `city` | Uses `ReadOnlyShowroomRepo` (incl. Arabic/Kurdish city aliases), appends `showroom_card` |

### Catalog retrieval & pricing

- **Data model:** `CatalogItem` stores `subcategory`, `pricing_mode`, `search_text` and
  `gallery_images_json` (exposed as `gallery_images: list[str]`, defaulting to `[image_url]`).
  No price columns exist; `CatalogCard` shows **Price on request / Tailored quote**.
- **FTS5 index:** `catalog_fts` is a contentful FTS5 virtual table (`rowid == catalog_items.id`)
  kept in sync by SQLite triggers; `ensure_catalog_fts` verifies 1:1 parity and rebuilds
  when missing/stale/duplicated. Searches use `bm25` column weights (name/brand/category/
  style/subcategory/search_text) with SQL filters and a LIKE/filter fallback.
- **Quote flow:** `pricing_mode` (`per_sqm` for kitchens/wardrobes/integrated living/
  bookcases/partitions/panelling; `per_unit` for tables/chairs/benches/sideboards) shapes
  the quote-required guidance returned by `POST /api/estimate` and the
  `calculate_price_estimate` tool (HTTP 200 structured response — no dollar amounts, no
  `estimate_card`). Standalone furniture never asks for m².
- **Gallery lightbox:** `scripts/ingest_catalog.py` copies each model's hero + up to 4
  gallery WebPs into `frontend/public/images/catalog/`; `CatalogCard` shows a `1 / N`
  pill and an RTL-safe lightbox (arrow buttons, thumbnails, arrow keys, Escape/backdrop).

### Data access (`backend/app/repositories/`)

- **`ReadOnlyCatalogRepo`** — `get_all()`, `get_by_id()`, `filter_items(brand, category, style)`.
- **`ReadOnlyShowroomRepo`** — `get_all()`, `find_by_city()`.
- **`ScopedLeadRepo(session_id)`** — bound to a single session at construction; exposes
  only `get_current_lead()`, `upsert_current_lead()` (ignores `None`/blank/empty values,
  accumulates labels, rejects disallowed fields) and `claim_admin_notification()`
  (`UPDATE leads SET admin_notified = 1 WHERE session_id = :sid AND admin_notified = 0`).
  It cannot read or modify another session's lead.

### Admin notifications

- `DatabaseNotifier` (always enabled) writes to `AdminNotification` rows.
- `WebhookNotifier` (enabled via `ADMIN_WEBHOOK_URL`) posts provider-compatible payloads
  (Telegram Bot API — include `?chat_id=...` in the URL — Slack `text`, Discord
  `content`, generic n8n JSON) with a hard timeout; failures are logged and swallowed.

---

## REST API

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/api/chat` | `{session_id (UUIDv4), message (≤2000 chars), language?}` → reply, rich cards, updated lead. Rate-limited per IP. |
| `GET` | `/api/chat/{session_id}` | Persisted chat history with cards (internal metadata such as `awaiting` is stripped). |
| `GET` | `/api/catalog` | Catalog items, filterable by `style` and `category`. |
| `GET` | `/api/showrooms` | The 4 Delos showrooms. |
| `POST` | `/api/estimate` | `{area_sqm, catalog_item_id}` → structured `quote_required` guidance (no list prices). Rate-limited per IP. |
| `GET` | `/api/leads` | Captured & scored leads (intent, budget tier, labels). Protected by `X-Admin-Key` when `ADMIN_API_KEY` is set. |
| `GET` | `/api/notifications` | Admin alerts (newest first). Protected by `X-Admin-Key` when set. |
| `POST` | `/api/notifications/{id}/read` | Mark an alert as read. Protected by `X-Admin-Key` when set. |

Security hardening (Phase 1 gaps fixed): UUIDv4 session validation, 2000-char message
cap, per-IP rate limiting on chat/estimate, optional `X-Admin-Key` on admin endpoints
(frontend stores the key locally in the CRM tab), metadata whitelisting on history, and
`rel="noopener noreferrer"` + `encodeURIComponent` on external/WhatsApp links.

---

## Tests (offline, zero real API calls)

```bash
cd backend
.venv/bin/python -m pytest -q
```

The suite sets a temporary SQLite DB before importing the app and injects a deterministic
fake LangChain `BaseChatModel` for LLM-mode tests. It covers:

1. `ScopedLeadRepo` isolation across sessions, non-destructive merge, field allowlist,
   and atomic/idempotent `claim_admin_notification()`.
2. SQLite FTS5 retrieval: relevant LUBE models (modern kitchen, Borgo Antico, bookcase,
   dining table) with zero duplicate `catalog_item_id`s, brand/category/style/subcategory
   filters, LIKE fallback when FTS has no matches, 1:1 `catalog_fts` parity and trigger sync.
3. Pricing: `calculate_price_estimate` and `/api/estimate` return structured
   `quote_required` guidance with no dollar amounts and no `estimate_card` for both
   `per_sqm` spaces and `per_unit` furniture; `/api/catalog` exposes no price fields.
4. Gallery assets: `/api/catalog` exposes `gallery_images` (defaulting to `[image_url]`);
   every scraped `gallery_images` path resolves to a real `.webp` file on disk.
5. High-intent/high-budget lead triggering `AdminNotification` **exactly once** across
   repeated turns; low-intent leads never notify; notifier failures are isolated.
6. Full `/api/chat` round-trips (valid `AgentResponse`, per-turn cards) in both `mock`
   mode and `llm` mode with the injected fake model (including per-turn card reset).
7. Security checks: invalid/non-v4 `session_id` rejected, >2000-char message rejected,
   `ADMIN_API_KEY` enforcing `X-Admin-Key` on `/api/leads` and `/api/notifications`,
   and rate limiting on `/api/estimate` and `/api/chat`.

Frontend checks:

```bash
cd frontend
npm run typecheck   # tsc --noEmit
npm run build       # tsc --noEmit && vite build
```

---

## Demo walkthrough (for showing Delos management)

1. **Customer Experience** opens on the full-bleed luxury storefront. Open the concierge
   via the circular **sparkles (AI)** button or the hero CTA.
2. Run a natural conversation (works in `mock` or `llm` mode):
   - **Explore LUBE Kitchens** → brand heritage + 3 rich catalog cards.
   - **Estimate price for my kitchen** → the concierge shares quote guidance (no list
     prices) and offers a tailored showroom quote; no m²-priced estimate card is shown.
   - **Find nearest showroom** → answer `Erbil` → showroom card with WhatsApp (encoded)
     and directions CTAs.
   - **Book a consultation** → name, phone → confirmation + showroom card.
3. Switch to **Sales CRM** → see leads with **Intent** score, **Budget Tier**, and
   **labels** chips, plus the live stats. With `ADMIN_API_KEY` set, the CRM prompts for
   the admin key (stored locally in the browser) before loading leads.
4. Click a lead row → the drawer shows AI summary, intent score, budget tier, label
   chips and the full conversation transcript. Polling pauses while the tab is hidden.
5. High-value leads (LLM mode: `hot`/`vip` status or intent ≥ 75) create exactly one
   alert shown via the **bell badge** in the CRM header; open it to review and mark
   alerts as read. Configure `ADMIN_WEBHOOK_URL` to also push alerts to
   Telegram/Slack/Discord/n8n.
6. Toggle **EN / AR / KU** → full UI + agent language switch with RTL layout.

## Notes

- All brand facts, showroom data, model names and imagery were sourced from the
  official Delos International website (`delos-international.net`) and the official
  brand sites (`cucinelube.it`, `frigerio.com`, `vittoriafrigerio.it`, `cantori.it`,
  `skema.eu`, `creokitchens.it`, `faer.it`) for this demo.
- No prices are stored, scraped or fabricated: the brands do not publish list prices.
  Every piece is quoted individually after a site survey and 3D design session;
  standalone furniture (`per_unit`) quotes depend on dimensions, finish and quantity.
- The scraped catalogues (`catalog/`) are ingested via `scripts/ingest_catalog.py`;
  `CatalogItem` is the single source of truth and `catalog_fts` mirrors it 1:1 (866 rows,
  zero duplicates).
- Product categories now cover Kitchen, Wardrobe, Living, Bedroom, Flooring and Outdoor
  (styles: Modern, Classic, Minimal).
- The backend `MockAgentService` also computes heuristic intent/score/labels so the CRM
  has meaningful data even when running completely offline.
