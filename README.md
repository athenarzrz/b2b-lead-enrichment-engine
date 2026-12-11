# B2B Lead Intelligence & Enrichment Engine (v2.0)

Production-grade outbound intelligence pipeline that **discovers real B2B companies by niche query**, crawls multiple internal pages with **Chrome TLS impersonation (`curl_cffi`)**, decodes **Cloudflare-obfuscated emails**, verifies **DNS MX mail providers**, scores **4-axis ICP fit**, drafts **personalized cold emails**, and exposes an interactive **FastAPI SaaS dashboard + n8n webhook API**.

---

## Architecture

```mermaid
flowchart LR
    A[Niche Query / Domain List / n8n] --> B[Discovery Engine\nSerper / DuckDuckGo + Aggregator Filter]
    B --> C[Multi-Page Anti-Bot Scraper\ncurl_cffi Chrome TLS + httpx Fallback]
    C --> D[Signal & DNS MX Extractor\ncfemail XOR · JSON-LD · 28 Tech Signatures · MX]
    D --> E[4-Axis AI / Heuristic Scorer\nFit · Tech · Growth · Contactability + Cold Email]
    E --> F[(SQLite WAL\nleads + runs)]
    F --> G[FastAPI SaaS Dashboard\nLive Discovery · Lead Inspector · CSV/JSON]
    E --> H[n8n Webhook Response\nHigh-ICP Routing to Slack / HubSpot]
```

---

## Key Capabilities

- **Live Niche Discovery (`discover`):** Finds real company websites from a plain-English query (`"B2B hubspot revops agency"`), automatically filtering out directories/aggregators (`linkedin.com`, `clutch.co`, `g2.com`, `upwork.com`, etc.). Supports optional `SERPER_API_KEY` or zero-key DuckDuckGo (`ddgs` + HTML fallback).
- **Anti-Bot Multi-Page Crawler (`SmartFetcher`):** Uses `curl_cffi` (`impersonate="chrome"`) with proxy rotation (`ProxyPool` + failure cooldown) and automatic `httpx` fallback. Crawls the homepage plus prioritized subpages (`/contact`, `/about`, `/pricing`, `/careers`).
- **Deep Contact & Signal Extraction:**
  - Decodes Cloudflare `data-cfemail` & `/cdn-cgi/l/email-protection#...` XOR strings and `[at]`/`[dot]` obfuscations.
  - Classifies contacts (`decision_maker`, `sales_ops`, `general`, `support`) with source page tracking.
  - Parses `application/ld+json` (`Organization`), `og:site_name`, 28+ tech stack markers, booking tools (`Calendly`, `Cal.com`, `Chili Piper`), and operational hiring roles.
- **Async DNS MX Verification (`dnspython`):** Confirms deliverable mail servers and identifies providers (`Google Workspace`, `Microsoft 365`, `Zoho Mail`, `Proton Mail`, etc.).
- **Transparent 4-Axis ICP Scoring & Cold Email Drafting:** Breaks score (`0–100`) into `Fit Signals (0–35)`, `Tech Maturity (0–25)`, `Growth Signals (0–20)`, and `Contactability (0–20)`, and generates a ready-to-send `Subject + Body` email.

---

## Quickstart

Requires [uv](https://docs.astral.sh/uv/) and Python 3.12+.

```bash
# 1. Install dependencies
uv sync

# 2. Live discovery on real companies (no API keys required)
uv run lead-engine discover "B2B hubspot revops agency" --limit 5

# 3. Inspect any lead's 4-axis breakdown & cold email draft
uv run lead-engine inspect <domain>

# 4. Launch the interactive SaaS dashboard
uv run lead-engine web --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000` in your browser to run live niche discovery, batch scrape URLs, filter by ICP/MX/industry, inspect score breakdowns, copy cold emails, and export CSV/JSON.

---

## CLI Reference

```bash
# Live niche discovery
uv run lead-engine discover "custom freight forwarding USA" --limit 8

# Batch scrape from URLs or file, or run built-in offline demo dataset
uv run lead-engine run --url https://example.com
uv run lead-engine run --input domains.txt --concurrency 5
uv run lead-engine run --demo

# Inspect a stored lead
uv run lead-engine inspect northstarrevops.co

# Export stored leads
uv run lead-engine export --format csv --min-score 75 --output exports/hot_leads.csv
```

---

## n8n / Webhook Integration

Import [`workflows/n8n_lead_enrichment_workflow.json`](workflows/n8n_lead_enrichment_workflow.json) into n8n or trigger via HTTP:

```bash
curl -X POST http://127.0.0.1:8000/api/webhook/enrich \
  -H "Content-Type: application/json" \
  -d '{"query": "B2B lead generation agency HubSpot", "limit": 5}'
```

---

## Verification & Docker

```bash
uv run ruff check src tests
uv run pytest -v
docker compose up --build -d
```
