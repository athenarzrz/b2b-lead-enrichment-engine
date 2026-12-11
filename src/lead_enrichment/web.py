from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse
from pydantic import BaseModel, Field

from lead_enrichment.config import get_settings
from lead_enrichment.models import EnrichedLead, RunRecord, RunSummary
from lead_enrichment.pipeline import run_pipeline
from lead_enrichment.storage import LeadStorage
from lead_enrichment.transport import HAS_CURL_CFFI

app = FastAPI(
    title="B2B Lead Intelligence & Enrichment Engine",
    version="0.2.0",
    description=(
        "Live niche discovery, multi-page anti-bot scraping (curl_cffi), "
        "DNS MX verification, 4-axis AI/ICP scoring, cold email drafting, and n8n webhook API."
    ),
)


class WebhookEnrichRequest(BaseModel):
    """Payload accepted by UI controls, n8n, Make, or curl."""

    urls: list[str] = Field(default_factory=list)
    query: str | None = None
    limit: int = Field(default=8, ge=1, le=25)
    demo: bool = False
    concurrency: int | None = None


@app.get("/health")
async def health() -> dict[str, str]:
    """Liveness probe."""
    return {"status": "ok", "version": "0.2.0"}


@app.get("/api/stats")
async def get_stats() -> dict[str, object]:
    """Return KPI aggregates and engine capability flags."""
    settings = get_settings()
    stats = LeadStorage(settings.lead_db_path).get_stats()
    stats["capabilities"] = {
        "chrome_tls": HAS_CURL_CFFI,
        "mx_verification": settings.verify_mx,
        "llm_configured": bool(settings.openai_api_key),
    }
    return stats


@app.get("/api/runs", response_model=list[RunRecord])
async def list_runs(limit: int = Query(default=15, ge=1, le=50)) -> list[RunRecord]:
    """Return recent pipeline execution logs."""
    settings = get_settings()
    return LeadStorage(settings.lead_db_path).list_runs(limit=limit)


@app.get("/api/leads", response_model=list[EnrichedLead])
async def list_leads(
    min_score: int = Query(default=0, ge=0, le=100),
    q: str = Query(default=""),
    industry: str = Query(default=""),
    mx_only: bool = Query(default=False),
) -> list[EnrichedLead]:
    """List enriched leads from SQLite with optional filters."""
    settings = get_settings()
    return LeadStorage(settings.lead_db_path).list_leads(
        min_score=min_score,
        query=q,
        industry=industry,
        mx_only=mx_only,
    )


@app.get("/api/leads/{domain}", response_model=EnrichedLead)
async def get_lead(domain: str) -> EnrichedLead:
    """Get a single lead by domain."""
    settings = get_settings()
    lead = LeadStorage(settings.lead_db_path).get_lead(domain)
    if lead is None:
        raise HTTPException(status_code=404, detail="Lead not found")
    return lead


@app.delete("/api/leads/{domain}")
async def delete_lead(domain: str) -> dict[str, bool]:
    """Delete a lead by domain."""
    settings = get_settings()
    deleted = LeadStorage(settings.lead_db_path).delete_lead(domain)
    if not deleted:
        raise HTTPException(status_code=404, detail="Lead not found")
    return {"deleted": True}


@app.post("/api/webhook/enrich", response_model=RunSummary)
async def webhook_enrich(payload: WebhookEnrichRequest) -> RunSummary:
    """Trigger live discovery, batch scraping, or demo pipeline."""
    settings = get_settings()
    return await run_pipeline(
        payload.urls,
        query=payload.query,
        limit=payload.limit,
        demo=payload.demo,
        concurrency=payload.concurrency,
        settings=settings,
    )


@app.get("/api/export/csv")
async def export_csv(min_score: int = Query(default=0, ge=0, le=100)) -> PlainTextResponse:
    """Download leads as CSV."""
    settings = get_settings()
    csv_text = LeadStorage(settings.lead_db_path).export_csv(min_score=min_score)
    return PlainTextResponse(
        content=csv_text,
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="enriched_leads.csv"'},
    )


@app.get("/api/export/json")
async def export_json(min_score: int = Query(default=0, ge=0, le=100)) -> JSONResponse:
    """Download leads as JSON."""
    settings = get_settings()
    leads = LeadStorage(settings.lead_db_path).list_leads(min_score=min_score)
    return JSONResponse(content=[lead.model_dump(mode="json") for lead in leads])


DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>B2B Lead Intelligence Engine v2.0</title>
  <style>
    :root {
      --bg:#080c17; --card:#101729; --card2:#151f36; --border:#233152;
      --text:#e8eeff; --muted:#8e9dc4; --accent:#5b8cff; --green:#4ade80;
      --yellow:#facc15; --red:#f87171;
    }
    * { box-sizing:border-box; }
    body { margin:0; font-family:Inter,system-ui,-apple-system,sans-serif; background:var(--bg); color:var(--text); padding:24px; }
    .wrap { max-width:1320px; margin:0 auto; }
    .topbar { display:flex; flex-wrap:wrap; justify-content:space-between; align-items:center; gap:16px; margin-bottom:20px; }
    h1 { margin:0; font-size:22px; letter-spacing:-0.01em; }
    .sub { color:var(--muted); font-size:13px; margin-top:4px; }
    .badges { display:flex; gap:8px; flex-wrap:wrap; margin-top:8px; }
    .pill { font-size:11px; padding:3px 9px; border-radius:999px; border:1px solid var(--border); background:var(--card2); color:var(--muted); }
    .pill.on { border-color:#1f513b; color:var(--green); background:#0f291e; }
    .actions { display:flex; gap:10px; flex-wrap:wrap; }
    .btn { background:var(--accent); color:#fff; border:none; padding:9px 14px; border-radius:8px; cursor:pointer; font-weight:600; font-size:13px; text-decoration:none; display:inline-flex; align-items:center; gap:6px; }
    .btn:disabled { opacity:.55; cursor:not-allowed; }
    .btn.sec { background:var(--card2); border:1px solid var(--border); color:var(--text); }
    .btn.danger { background:#3a1821; border:1px solid #6b2434; color:#fca5a5; }
    .panel { background:var(--card); border:1px solid var(--border); border-radius:12px; padding:16px; margin-bottom:18px; }
    .tabs { display:flex; gap:8px; margin-bottom:12px; }
    .tab { padding:7px 12px; border-radius:8px; background:var(--card2); border:1px solid var(--border); color:var(--muted); cursor:pointer; font-size:13px; font-weight:600; }
    .tab.active { background:var(--accent); border-color:var(--accent); color:#fff; }
    .row { display:flex; gap:10px; flex-wrap:wrap; align-items:center; }
    input, select, textarea { background:var(--card2); border:1px solid var(--border); color:var(--text); padding:9px 12px; border-radius:8px; font-size:13px; font-family:inherit; }
    input[type="text"] { flex:1; min-width:240px; }
    textarea { width:100%; min-height:76px; resize:vertical; }
    .kpis { display:grid; grid-template-columns:repeat(auto-fit,minmax(175px,1fr)); gap:12px; margin-bottom:18px; }
    .kpi { background:var(--card); border:1px solid var(--border); border-radius:10px; padding:14px 16px; }
    .kpi .label { color:var(--muted); font-size:11px; text-transform:uppercase; letter-spacing:.05em; }
    .kpi .val { font-size:25px; font-weight:700; margin-top:6px; }
    .status-bar { font-size:12px; color:var(--muted); margin-top:10px; min-height:18px; }
    table { width:100%; border-collapse:collapse; background:var(--card); border:1px solid var(--border); border-radius:12px; overflow:hidden; margin-bottom:18px; }
    th, td { padding:11px 13px; text-align:left; border-bottom:1px solid var(--border); font-size:13px; vertical-align:top; }
    th { color:var(--muted); font-weight:600; font-size:11px; text-transform:uppercase; background:var(--card2); }
    .company { font-weight:600; }
    .domain a { color:var(--accent); text-decoration:none; font-size:12px; }
    .meta { color:var(--muted); font-size:11px; margin-top:2px; }
    .score { display:inline-block; padding:3px 9px; border-radius:999px; font-weight:700; font-size:12px; }
    .score-high { background:#123c2d; color:var(--green); }
    .score-mid { background:#3d3012; color:var(--yellow); }
    .score-low { background:#3a1821; color:var(--red); }
    .tag { display:inline-block; background:var(--card2); border:1px solid var(--border); padding:2px 7px; border-radius:6px; font-size:11px; margin:2px 4px 2px 0; }
    .mx-ok { color:var(--green); font-weight:600; font-size:12px; }
    .mx-bad { color:var(--red); font-size:12px; }
    .empty { text-align:center; padding:30px; color:var(--muted); }
    .modal-bg { position:fixed; inset:0; background:rgba(3,6,14,.78); display:none; align-items:center; justify-content:center; padding:20px; z-index:50; }
    .modal-bg.open { display:flex; }
    .modal { background:var(--card); border:1px solid var(--border); border-radius:14px; max-width:780px; width:100%; max-height:90vh; overflow-y:auto; padding:22px; }
    .modal-head { display:flex; justify-content:space-between; align-items:flex-start; gap:12px; margin-bottom:14px; }
    .bars { display:grid; grid-template-columns:1fr 1fr; gap:10px; margin:12px 0 16px; }
    .bar-box { background:var(--card2); border:1px solid var(--border); border-radius:8px; padding:10px; }
    .bar-track { height:7px; background:#090d18; border-radius:999px; overflow:hidden; margin-top:6px; }
    .bar-fill { height:100%; background:var(--accent); }
    .email-box { background:#090d18; border:1px solid var(--border); border-radius:10px; padding:14px; font-size:13px; white-space:pre-wrap; line-height:1.5; }
    .section-title { font-size:12px; text-transform:uppercase; letter-spacing:.05em; color:var(--muted); margin:14px 0 6px; font-weight:700; }
  </style>
</head>
<body>
  <div class="wrap">
    <div class="topbar">
      <div>
        <h1>B2B Lead Intelligence &amp; Enrichment Engine</h1>
        <div class="sub">Live Niche Discovery &rarr; Multi-Page Anti-Bot Scraper &rarr; DNS MX &rarr; 4-Axis AI Scoring</div>
        <div class="badges" id="cap-badges"></div>
      </div>
      <div class="actions">
        <a class="btn sec" href="/api/export/csv">Export CSV</a>
        <a class="btn sec" href="/api/export/json">Export JSON</a>
      </div>
    </div>

    <div class="panel">
      <div class="tabs">
        <button class="tab active" onclick="switchTab('discover', this)">Live Niche Discovery</button>
        <button class="tab" onclick="switchTab('batch', this)">Batch Domains</button>
      </div>

      <div id="tab-discover">
        <div class="row">
          <input type="text" id="discover-query" placeholder='e.g. "B2B lead generation agency HubSpot" or "custom freight forwarding USA"' />
          <input type="number" id="discover-limit" value="5" min="1" max="20" style="width:86px" title="Max companies" />
          <button class="btn" id="btn-discover" onclick="runDiscover()">Discover &amp; Enrich</button>
          <button class="btn sec" id="btn-demo" onclick="runDemo()">Load Demo Dataset</button>
        </div>
      </div>

      <div id="tab-batch" style="display:none">
        <textarea id="batch-urls" placeholder="Enter company domains or URLs (one per line)&#10;https://example.com"></textarea>
        <div class="row" style="margin-top:10px">
          <button class="btn" id="btn-batch" onclick="runBatch()">Scrape &amp; Enrich URLs</button>
        </div>
      </div>
      <div class="status-bar" id="status-bar">Ready.</div>
    </div>

    <div class="kpis">
      <div class="kpi"><div class="label">Total Leads</div><div class="val" id="kpi-total">0</div></div>
      <div class="kpi"><div class="label">High-ICP (&ge; 75)</div><div class="val" id="kpi-high">0</div></div>
      <div class="kpi"><div class="label">MX Verified</div><div class="val" id="kpi-mx">0</div></div>
      <div class="kpi"><div class="label">Avg ICP Score</div><div class="val" id="kpi-avg">0</div></div>
      <div class="kpi"><div class="label">Pipeline Runs</div><div class="val" id="kpi-runs">0</div></div>
    </div>

    <div class="panel" style="padding:12px 16px">
      <div class="row">
        <input type="text" id="filter-q" placeholder="Filter by company, domain, stack, or email..." oninput="loadLeads()" />
        <select id="filter-industry" onchange="loadLeads()"><option value="">All Industries</option></select>
        <input type="number" id="filter-min" value="0" min="0" max="100" style="width:90px" onchange="loadLeads()" title="Min ICP Score" />
        <label style="font-size:13px; color:var(--muted); display:flex; align-items:center; gap:6px; cursor:pointer">
          <input type="checkbox" id="filter-mx" onchange="loadLeads()" /> MX Verified only
        </label>
      </div>
    </div>

    <table>
      <thead>
        <tr>
          <th>Company</th>
          <th>Industry</th>
          <th>ICP</th>
          <th>MX / Provider</th>
          <th>Tech Stack</th>
          <th>Top Contact</th>
          <th>Action</th>
        </tr>
      </thead>
      <tbody id="leads-body"></tbody>
    </table>

    <div class="section-title">Recent Pipeline Runs</div>
    <table>
      <thead>
        <tr><th>ID</th><th>Mode</th><th>Query / Source</th><th>Targets</th><th>Succeeded</th><th>High-ICP</th><th>Duration</th></tr>
      </thead>
      <tbody id="runs-body"></tbody>
    </table>
  </div>

  <div class="modal-bg" id="modal-bg" onclick="if(event.target===this) closeModal()">
    <div class="modal" id="modal-content"></div>
  </div>

  <script>
    let currentLeads = [];

    function esc(s) {
      return String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
    }

    function switchTab(name, btn) {
      document.querySelectorAll('.tab').forEach(t => t.classList.remove('active'));
      btn.classList.add('active');
      document.getElementById('tab-discover').style.display = name === 'discover' ? 'block' : 'none';
      document.getElementById('tab-batch').style.display = name === 'batch' ? 'block' : 'none';
    }

    function setBusy(busy, msg) {
      ['btn-discover', 'btn-demo', 'btn-batch'].forEach(id => {
        const el = document.getElementById(id);
        if (el) el.disabled = busy;
      });
      document.getElementById('status-bar').textContent = msg;
    }

    async function runDiscover() {
      const q = document.getElementById('discover-query').value.trim();
      const limit = parseInt(document.getElementById('discover-limit').value || '5', 10);
      if (!q) { setBusy(false, 'Enter a niche search query first.'); return; }
      setBusy(true, `Discovering up to ${limit} real companies for "${q}" (multi-page crawl + MX check)...`);
      try {
        const res = await fetch('/api/webhook/enrich', {
          method: 'POST', headers: {'Content-Type':'application/json'},
          body: JSON.stringify({query: q, limit})
        });
        const data = await res.json();
        setBusy(false, `Done in ${data.duration_ms}ms: ${data.succeeded}/${data.total_targets} enriched, ${data.high_icp_count} high-ICP.`);
        await refreshAll();
      } catch (e) { setBusy(false, 'Error: ' + e); }
    }

    async function runBatch() {
      const raw = document.getElementById('batch-urls').value;
      const urls = raw.split(/\\n+/).map(s => s.trim()).filter(Boolean);
      if (!urls.length) { setBusy(false, 'Paste at least one URL.'); return; }
      setBusy(true, `Scraping ${urls.length} domains...`);
      try {
        const res = await fetch('/api/webhook/enrich', {
          method: 'POST', headers: {'Content-Type':'application/json'},
          body: JSON.stringify({urls})
        });
        const data = await res.json();
        setBusy(false, `Done in ${data.duration_ms}ms: ${data.succeeded}/${data.total_targets} enriched.`);
        await refreshAll();
      } catch (e) { setBusy(false, 'Error: ' + e); }
    }

    async function runDemo() {
      setBusy(true, 'Running built-in B2B demo dataset...');
      try {
        const res = await fetch('/api/webhook/enrich', {
          method: 'POST', headers: {'Content-Type':'application/json'},
          body: JSON.stringify({urls: [], demo: true})
        });
        const data = await res.json();
        setBusy(false, `Demo loaded in ${data.duration_ms}ms: ${data.succeeded} leads (${data.high_icp_count} high-ICP).`);
        await refreshAll();
      } catch (e) { setBusy(false, 'Error: ' + e); }
    }

    async function loadStats() {
      const res = await fetch('/api/stats');
      const s = await res.json();
      document.getElementById('kpi-total').textContent = s.total_leads;
      document.getElementById('kpi-high').textContent = s.high_icp_count;
      document.getElementById('kpi-mx').textContent = s.mx_verified_count;
      document.getElementById('kpi-avg').textContent = s.avg_icp_score;
      document.getElementById('kpi-runs').textContent = s.total_runs;

      const cap = s.capabilities || {};
      document.getElementById('cap-badges').innerHTML = [
        `<span class="pill ${cap.chrome_tls ? 'on' : ''}">Chrome TLS (curl_cffi): ${cap.chrome_tls ? 'ON' : 'OFF'}</span>`,
        `<span class="pill ${cap.mx_verification ? 'on' : ''}">DNS MX Check: ${cap.mx_verification ? 'ON' : 'OFF'}</span>`,
        `<span class="pill ${cap.llm_configured ? 'on' : ''}">Scoring Mode: ${cap.llm_configured ? 'LLM + Heuristic' : '4-Axis Heuristic'}</span>`,
      ].join('');

      const sel = document.getElementById('filter-industry');
      const prev = sel.value;
      sel.innerHTML = '<option value="">All Industries</option>' +
        (s.industries || []).map(ind => `<option value="${esc(ind)}">${esc(ind)}</option>`).join('');
      sel.value = prev;
    }

    async function loadLeads() {
      const q = document.getElementById('filter-q').value;
      const min = document.getElementById('filter-min').value || '0';
      const ind = document.getElementById('filter-industry').value;
      const mx = document.getElementById('filter-mx').checked;
      const params = new URLSearchParams({min_score: min, q, industry: ind, mx_only: mx});
      const res = await fetch('/api/leads?' + params.toString());
      currentLeads = await res.json();

      const tbody = document.getElementById('leads-body');
      if (!currentLeads.length) {
        tbody.innerHTML = '<tr><td colspan="7" class="empty">No leads match current filters. Run Live Niche Discovery or Load Demo Dataset.</td></tr>';
        return;
      }

      tbody.innerHTML = currentLeads.map((l, idx) => {
        const cls = l.icp_score >= 75 ? 'score-high' : (l.icp_score >= 55 ? 'score-mid' : 'score-low');
        const mxHtml = l.mx_valid === true
          ? `<span class="mx-ok">&#10003; ${esc(l.mx_provider)}</span>`
          : (l.mx_valid === false ? `<span class="mx-bad">&#10007; ${esc(l.mx_provider)}</span>` : `<span class="meta">${esc(l.mx_provider)}</span>`);
        const stack = (l.tech_stack || []).slice(0, 4).map(t => `<span class="tag">${esc(t)}</span>`).join('') || '<span class="meta">—</span>';
        const topEmail = l.emails && l.emails.length
          ? `<div>${esc(l.emails[0].email)}</div><div class="meta">${esc(l.emails[0].category)} (${esc(l.emails[0].source_page)})</div>`
          : '<span class="meta">None found</span>';
        return `<tr>
          <td>
            <div class="company">${esc(l.company_name)}</div>
            <div class="domain"><a href="${esc(l.url)}" target="_blank" rel="noopener">${esc(l.domain)}</a></div>
            <div class="meta">${(l.pages_crawled || []).length} page(s) crawled</div>
          </td>
          <td>${esc(l.industry)}</td>
          <td><span class="score ${cls}">${l.icp_score}</span></td>
          <td>${mxHtml}</td>
          <td>${stack}</td>
          <td>${topEmail}</td>
          <td><button class="btn sec" onclick="openLead(${idx})">Inspect &amp; Email</button></td>
        </tr>`;
      }).join('');
    }

    async function loadRuns() {
      const res = await fetch('/api/runs');
      const runs = await res.json();
      const tbody = document.getElementById('runs-body');
      if (!runs.length) {
        tbody.innerHTML = '<tr><td colspan="7" class="empty">No pipeline runs recorded yet.</td></tr>';
        return;
      }
      tbody.innerHTML = runs.map(r => `<tr>
        <td>#${r.id}</td>
        <td><span class="tag">${esc(r.mode)}</span></td>
        <td>${esc(r.query_or_source)}</td>
        <td>${r.total_targets}</td>
        <td>${r.succeeded}</td>
        <td>${r.high_icp_count}</td>
        <td>${r.duration_ms} ms</td>
      </tr>`).join('');
    }

    function openLead(idx) {
      const l = currentLeads[idx];
      const sb = l.score_breakdown;
      const bar = (label, val, max) => `
        <div class="bar-box">
          <div style="display:flex;justify-content:space-between;font-size:12px"><span>${label}</span><b>${val}/${max}</b></div>
          <div class="bar-track"><div class="bar-fill" style="width:${Math.round((val/max)*100)}%"></div></div>
        </div>`;
      const emailText = `Subject: ${l.cold_email.subject}\\n\\n${l.cold_email.body}`;
      document.getElementById('modal-content').innerHTML = `
        <div class="modal-head">
          <div>
            <h2 style="margin:0;font-size:19px">${esc(l.company_name)} (${l.icp_score}/100)</h2>
            <div class="meta">${esc(l.domain)} &bull; ${esc(l.industry)} &bull; MX: ${esc(l.mx_provider)}</div>
          </div>
          <button class="btn sec" onclick="closeModal()">Close</button>
        </div>
        <div style="font-size:13px;color:var(--muted)">${esc(l.summary)}</div>
        <div class="bars">
          ${bar('Fit Signals', sb.fit_signals, 35)}
          ${bar('Tech Maturity', sb.tech_maturity, 25)}
          ${bar('Growth Signals', sb.growth_signals, 20)}
          ${bar('Contactability', sb.contactability, 20)}
        </div>
        <div class="section-title">Pages Crawled &amp; Signals</div>
        <div style="font-size:12px">
          <b>Pages:</b> ${(l.pages_crawled || []).map(esc).join(', ')}<br>
          <b>Booking:</b> ${(l.booking_tools || []).map(esc).join(', ') || 'None'} &nbsp;|&nbsp;
          <b>Hiring:</b> ${(l.hiring_roles || []).map(esc).join(', ') || 'None'}<br>
          <b>Emails:</b> ${(l.emails || []).map(e => `${esc(e.email)} [${esc(e.category)}]`).join(', ') || 'None'}
        </div>
        <div class="section-title">Outreach Angle &amp; Ready-to-Send Cold Email</div>
        <div class="email-box" id="cold-email-text">${esc(emailText)}</div>
        <div class="row" style="margin-top:12px; justify-content:space-between">
          <button class="btn" onclick="copyEmail()">Copy Cold Email</button>
          <button class="btn danger" onclick="deleteLead('${esc(l.domain)}')">Delete Lead</button>
        </div>
      `;
      document.getElementById('modal-bg').classList.add('open');
    }

    function closeModal() { document.getElementById('modal-bg').classList.remove('open'); }

    async function copyEmail() {
      const txt = document.getElementById('cold-email-text').textContent;
      await navigator.clipboard.writeText(txt);
      setBusy(false, 'Cold email copied to clipboard.');
    }

    async function deleteLead(domain) {
      await fetch('/api/leads/' + encodeURIComponent(domain), {method: 'DELETE'});
      closeModal();
      await refreshAll();
    }

    async function refreshAll() {
      await loadStats();
      await loadLeads();
      await loadRuns();
    }

    refreshAll();
  </script>
</body>
</html>"""


@app.get("/", response_class=HTMLResponse)
async def dashboard() -> HTMLResponse:
    """Serve the interactive SaaS dashboard."""
    return HTMLResponse(content=DASHBOARD_HTML)
