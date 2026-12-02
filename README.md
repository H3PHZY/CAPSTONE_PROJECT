# EcoLoop

**EcoLoop** is a B2B industrial waste marketplace for manufacturing SMEs in Lagos, Nigeria (Ogba, Ikeja, Isolo, and Apapa industrial clusters). It connects waste-generating SMEs directly with nearby recyclers and off-takers—combining **automated AI material classification**, **proximity-based discovery**, **in-app price negotiation**, **locked Paystack checkout**, and **verifiable CO2e diversion records** that help SMEs document sustainability compliance and unlock green procurement opportunities.

---

## Links & Live Deployment

- **GitHub Repository:** https://github.com/H3PHZY/CAPSTONE_PROJECT
- **Live Web Application (Vercel):** https://ecoloop-hephzibah1.vercel.app/
- **Live REST API & OpenAPI Docs (Render):** https://ecoloop-api-zw79.onrender.com/api/docs/
- **Video Demonstration:** https://www.youtube.com/watch?v=w7FzwgZITX0
- **Capstone Technical Report:** [EcoLoop_Technical_Report.pdf](./EcoLoop_Technical_Report.pdf)

---

## Core Value Proposition & Defense-Feedback Enhancements

1. **Marketplace-First Problem Alignment (Connected to Carbon Impact):**
   - **Core Problem:** Manufacturing SMEs in Lagos lose revenue discarding reusable offcuts (plastic, metal, glass, rubber, wood/cardboard) due to fragmented buyer discovery and opaque pricing.
   - **How Carbon Tracking Connects to SME Value:** Every completed exchange automatically generates an immutable `CarbonRecord` (using material-specific LCA emission factors). Rather than an isolated metric, this gives SMEs verifiable environmental diversion proof for corporate buyer ESG audits, LASEPA/LAWMA compliance reporting, and future carbon-credit readiness.
2. **Local Zero-Shot Vision Classifier (`MobileCLIP2-S0` ONNX) with Out-of-Distribution Rejection:**
   - Uses Apple's pretrained **MobileCLIP2-S0** (`plhery/mobileclip2-onnx`, `s0/vision_model.onnx`, ~45.5 MB) running locally via `onnxruntime` against precomputed industrial-waste text embeddings (`backend/api/ai_models/waste_prompts.npz`).
   - **Why MobileCLIP2-S0:** Eliminates external Hugging Face Inference API credit exhaustion (`402 Payment Required`), runs in ~200 ms on CPU without PyTorch's heavy RAM footprint, classifies bulk industrial scrap accurately across EcoLoop's 5 categories (**Plastic, Metal, Glass, Rubber, Biodegradable**), and explicitly flags unrelated/random photos (`notWaste: true`, `lowConfidence: true`) rather than guessing a default category.
3. **Negotiated Price Updates & Database-Level Payment Locking:**
   - Sellers can adjust an agreed listing price directly inside the **Messages** negotiation thread (`Update price`) or **Manage Listing** page before payment settles; unpaid `Transaction` records sync automatically so the buyer's Paystack checkout reflects the negotiated amount.
   - Checkout concurrency is enforced at the database layer via `select_for_update()`, a PostgreSQL/SQLite partial unique constraint (`one_active_deal_per_listing`), and an immutable `PaymentAttempt` ledger with 30-minute hold expiry.

---

## Tech Stack & Architecture

| Layer | Technology | Purpose |
|---|---|---|
| **Frontend** | Next.js 16 (App Router), React 19, TypeScript, Tailwind CSS 4 | Responsive UI, auth session context, Paystack inline checkout |
| **Backend API** | Django 5.2, Django REST Framework, SimpleJWT, drf-spectacular | REST endpoints, JWT auth/refresh, OpenAPI/Swagger docs |
| **Database** | PostgreSQL (Render production) / SQLite (local dev & tests) | Relational schema, check constraints, partial unique deal lock |
| **AI Classification** | `onnxruntime`, `numpy`, `Pillow`, MobileCLIP2-S0 (`vision_model.onnx`) | Local zero-shot waste classification & OOD non-waste guard |
| **Media Storage** | Cloudinary (`django-cloudinary-storage`) / local `/media/` in dev | Validated listing photos, avatars, and message attachments |
| **Payments** | Paystack API (Test/Sandbox Mode) | Server-issued references, amount/currency verification, webhook |
| **Geocoding & Maps** | Geoapify Geocoding API (`/api/geocode`) + OpenStreetMap embeds | Address-to-coordinate lookup with zone centroid fallback |

```text
Browser (Next.js UI + Paystack Pop-up + OSM Map)
   │  HTTPS / JWT Bearer + Geoapify proxy (/api/geocode)
   ▼
Next.js 16 Frontend (Vercel / localhost:3000)
   │  REST API requests (/api/*)
   ▼
Django 5.2 + DRF Backend (Render / localhost:8000)
   ├── PostgreSQL / SQLite (Users, Listings, Transactions, PaymentAttempts, CarbonRecords, Disputes)
   ├── MobileCLIP2-S0 ONNX (Local zero-shot classification + OOD guard)
   ├── Cloudinary (Persistent image & attachment storage)
   └── Paystack API & Webhook (Reference initialization, verification, settlement)
```

---

## Prerequisites

Ensure the following tools are installed on your machine before running the project:

- **Python** `3.11` or `3.12` (with `pip` and `venv`)
- **Node.js** `20.x` or newer (with `npm`)
- **Git**

---

## Local Installation & Running Step-by-Step

You need **two terminals**: one for the Django backend (`http://127.0.0.1:8000`) and one for the Next.js frontend (`http://localhost:3000`).

### 1. Clone the Repository

```bash
git clone https://github.com/H3PHZY/CAPSTONE_PROJECT.git
cd CAPSTONE_PROJECT
```

### 2. Backend Setup (Django REST API)

#### On Windows (PowerShell):

```powershell
cd backend
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
python manage.py migrate
```

#### On macOS / Linux (Bash):

```bash
cd backend
python3 -m venv venv
source venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
cp .env.example .env
python manage.py migrate
```

#### Pre-download the AI Vision Model (~45.5 MB, optional — also auto-downloads on first classify request):

```bash
python -c "from api.classify import ensure_vision_model; print('Model cached at:', ensure_vision_model())"
```

#### Seed Demo Data & Create Admin (Optional):

```bash
python manage.py seed_demo_data --password "DemoPassword123!"
python manage.py createsuperuser
```

This creates two demo accounts (`seller@ecoloop.ng` and `buyer@ecoloop.ng`) with sample Lagos industrial listings so you can test the full buyer/seller flow immediately.

#### Start the Django Server:

```bash
python manage.py runserver 127.0.0.1:8000
```

The API is now live at `http://127.0.0.1:8000/api/` and interactive Swagger docs are at `http://127.0.0.1:8000/api/docs/`.

---

### 3. Frontend Setup (Next.js)

Open a **second terminal** at the project root (`CAPSTONE_PROJECT`):

#### On Windows (PowerShell):

```powershell
npm install
Copy-Item .env.example .env.local
```

#### On macOS / Linux (Bash):

```bash
npm install
cp .env.example .env.local
```

Open `.env.local` and verify the backend URL is set:

```env
NEXT_PUBLIC_DJANGO_API_URL=http://127.0.0.1:8000/api
NEXT_PUBLIC_PAYSTACK_PUBLIC_KEY=pk_test_29571cee47495758f538fc8384ba18b70f527a83
# Optional for address search geocoding:
GEOAPIFY_API_KEY=your_geoapify_key
```

#### Start the Next.js Development Server:

```bash
npm run dev
```

Open **http://localhost:3000** in your browser.

> **Paystack Test Mode:** When testing checkout locally or on the live demo, use Paystack's test card `4084 0840 8408 4081`, CVV `408`, and any future expiry date (or select "Success" in the Paystack test modal).

---

## Environment Variables Reference

### Backend (`backend/.env`)

| Variable | Required Locally? | Description |
|---|---|---|
| `DEBUG` | No (default `True`) | Set `False` in production |
| `SECRET_KEY` | No (dev default) | Required strong secret when `DEBUG=False` |
| `DATABASE_URL` | No (SQLite default) | PostgreSQL connection string for production |
| `CORS_ALLOWED_ORIGINS` | No (localhost default) | Exact frontend origin(s) |
| `PAYSTACK_SECRET_KEY` | No (test key default) | Paystack secret key for server-side verification |
| `PAYSTACK_PUBLIC_KEY` | No (test key default) | Paystack public key returned to checkout UI |
| `CLOUDINARY_CLOUD_NAME` / `API_KEY` / `API_SECRET` | No (local `/media/` default) | Required in production for persistent media |
| `HF_TOKEN` | No | Optional fallback token; primary AI runs locally via ONNX |

### Frontend (`.env.local`)

| Variable | Required Locally? | Description |
|---|---|---|
| `NEXT_PUBLIC_DJANGO_API_URL` | Yes | Base URL of Django API ending in `/api` (e.g. `http://127.0.0.1:8000/api`) |
| `NEXT_PUBLIC_PAYSTACK_PUBLIC_KEY` | Recommended | Paystack public test key for inline checkout |
| `GEOAPIFY_API_KEY` | Optional | Server-side key for `/api/geocode` address lookup (falls back to Lagos zone centroids if omitted) |

---

## Running Automated Tests & Verification

### Frontend Checks (TypeScript, ESLint, Vitest, Production Build)

```bash
npx tsc --noEmit
npm run lint
npm run test -- --run
npm run build
```

### Backend Checks (Django System Check, Migrations, Unit/Integration Tests, Coverage)

```bash
cd backend
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test api
coverage run --source=api --omit="api/tests.py,api/migrations/*" manage.py test api
coverage report -m
```

---

## API Endpoints Overview

- **Auth:** `POST /api/auth/signup/`, `POST /api/auth/login/`, `POST /api/auth/refresh/`, `POST /api/auth/logout/`, `GET/PATCH /api/auth/me/`, `POST /api/auth/password-reset/`
- **Listings:** `GET/POST /api/listings/`, `GET/PATCH/DELETE /api/listings/{id}/`, `GET /api/listings/mine/`, `POST /api/listings/{id}/publish/`
- **AI & Media:** `POST /api/media/upload/`, `POST /api/classify/`
- **Messaging:** `GET /api/messages/inbox/`, `GET /api/messages/thread/`, `POST /api/messages/`
- **Transactions & Carbon:** `GET /api/transactions/`, `POST /api/transactions/mark_agreed/`, `POST /api/transactions/mark_completed/`, `POST /api/transactions/{id}/cancel/`, `GET /api/impact/`
- **Payments & Disputes:** `POST /api/pay/initialize/`, `POST /api/pay/verify/`, `POST /api/pay/webhook/`, `GET/POST /api/disputes/`
- **Health:** `GET /api/health/`

---

## Production Deployment

- **Backend (Render):** Defined in `render.yaml`. Uses `pip install -r requirements.txt`, pre-caches the MobileCLIP2-S0 ONNX model during build, runs `collectstatic` and `migrate`, and starts Gunicorn (`--workers 1 --threads 4` for 512 MB free-tier memory efficiency).
- **Frontend (Vercel):** Connects directly to the `main` branch with `NEXT_PUBLIC_DJANGO_API_URL` pointing to the Render API.

---

## Project Structure

```text
app/                    Next.js App Router pages and /api/geocode route
backend/
  ├── api/
  │   ├── ai_models/    Precomputed MobileCLIP2-S0 prompt embeddings (waste_prompts.npz)
  │   ├── classify.py   Local ONNX MobileCLIP2-S0 zero-shot waste classifier + OOD guard
  │   ├── models.py     Profile, Listing, Classification, Transaction, PaymentAttempt, CarbonRecord, Dispute
  │   ├── payments.py   Idempotent Paystack settlement & reconciliation logic
  │   ├── permissions.py Object-level permissions
  │   ├── serializers.py DRF serializers & coordinate/distance computation
  │   ├── signals.py    Auto-interest creation, listing sync, and CarbonRecord generation
  │   ├── views.py      REST API viewsets & endpoints
  │   └── tests.py      Automated backend unit & integration test suite
  └── ecoloop/          Django settings & URL routing
components/             React UI components (marketplace, listings, messages, transactions, dashboard)
docs/                   Architecture & Mermaid diagrams (architecture.md)
lib/                    API clients, auth context, payment & transaction helpers
tests/                  Frontend Vitest test suites
render.yaml             Render deployment blueprint
```
