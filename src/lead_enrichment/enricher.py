import json
import re

import httpx

from lead_enrichment.config import Settings
from lead_enrichment.models import ColdEmailDraft, EnrichedLead, RawCompanySignal, ScoreBreakdown

INDUSTRY_KEYWORDS: dict[str, tuple[str, ...]] = {
    "Logistics & Freight": ("freight", "customs", "logistics", "carrier", "shipping"),
    "Healthcare / Clinics": ("clinic", "dental", "medspa", "patient", "appointment"),
    "B2B Agency / RevOps": ("revops", "outbound", "hubspot", "agency", "prospect", "staffing", "recruiting"),
    "E-Commerce": ("shopify", "e-commerce", "marketplace", "wholesale", "catalog"),
    "Legal & Compliance": ("law", "legal", "due diligence", "paralegal", "contracts"),
    "Web3 / Crypto Quant": ("on-chain", "dex", "liquidity", "whale", "crypto", "protocol"),
    "SaaS & Tech": ("saas", "platform", "api", "software", "automation"),
}


def _infer_company_name(signal: RawCompanySignal) -> str:
    if signal.jsonld_org_name:
        return signal.jsonld_org_name[:60]
    if signal.og_site_name:
        return signal.og_site_name[:60]
    if signal.title:
        for sep in (" — ", " - ", " | ", " : "):
            if sep in signal.title:
                return signal.title.split(sep, 1)[0].strip()[:60]
        return signal.title[:60]
    return signal.domain


def _infer_industry(signal: RawCompanySignal, corpus: str) -> str:
    if signal.jsonld_industry:
        return signal.jsonld_industry[:40]
    low = corpus.lower()
    for industry, markers in INDUSTRY_KEYWORDS.items():
        if any(m in low for m in markers):
            return industry
    return "General B2B"


def _build_cold_email(
    company_name: str,
    industry: str,
    signal: RawCompanySignal,
    pain_points: list[str],
    outreach_angle: str,
) -> ColdEmailDraft:
    stack_hint = f" ({', '.join(signal.tech_stack[:2])})" if signal.tech_stack else ""
    role_hint = signal.hiring_roles[0] if signal.hiring_roles else "manual ops"
    pain_line = pain_points[0].lower() if pain_points else "repetitive research and data workflows"

    if signal.hiring_roles:
        subject = f"Automating {role_hint} workflows at {company_name}"
    elif signal.tech_stack:
        subject = f"Quick automation idea for {company_name}{stack_hint}"
    else:
        subject = f"Cutting manual {industry.lower()} ops for {company_name}"

    body = (
        f"Hi team at {company_name},\n\n"
        f"Noticed {company_name} is handling {pain_line}"
        f"{f' alongside {stack_hint.strip()}' if stack_hint else ''}. "
        f"{outreach_angle}\n\n"
        f"I build production Python scrapers, AI agents, and n8n/FastAPI pipelines that eliminate "
        f"manual data work and push clean, verified records straight into your CRM.\n\n"
        f"Happy to send a 2-minute prototype tailored to your current workflow—worth a quick look?"
    )
    return ColdEmailDraft(subject=subject, body=body)


def _heuristic_enrich(signal: RawCompanySignal) -> EnrichedLead:
    corpus = f"{signal.title} {signal.description} {signal.text_snippet}".strip()
    low = corpus.lower()
    company_name = _infer_company_name(signal)
    industry = _infer_industry(signal, corpus)

    pain_points: list[str] = []
    fit = 10
    if any(k in low for k in ("manual", "manually", "spreadsheets", "verify", "review")):
        fit += 15
        pain_points.append("Manual data processing & spreadsheet bottlenecks")
    if any(k in low for k in ("prospect", "candidates", "competitor", "aggregating", "40+ retail", "lists")):
        fit += 10
        pain_points.append("High-volume external data research & monitoring")
    elif industry != "General B2B":
        fit += 6
    fit = max(0, min(35, fit))

    tech = 0
    if signal.tech_stack:
        tech += min(18, 6 + len(signal.tech_stack) * 4)
    if signal.booking_tools:
        tech += 7
    tech = max(0, min(25, tech))

    growth = 0
    if signal.has_careers_page:
        growth += 7
    if signal.hiring_roles:
        growth += 8
        pain_points.append(f"Hiring operational roles ({', '.join(signal.hiring_roles[:2])})")
    if signal.has_pricing_page:
        growth += 5
    growth = max(0, min(20, growth))

    contact = 0
    if signal.mx_valid is True:
        contact += 6
    if signal.emails:
        has_dm = any(e.category in ("decision_maker", "sales_ops") for e in signal.emails)
        contact += 10 if has_dm else 6
    if signal.social_links:
        contact += min(4, len(signal.social_links) * 2)
    contact = max(0, min(20, contact))

    breakdown = ScoreBreakdown(
        fit_signals=fit,
        tech_maturity=tech,
        growth_signals=growth,
        contactability=contact,
    )
    total_score = fit + tech + growth + contact

    if not pain_points:
        pain_points.append("Lead qualification & CRM data enrichment")

    if industry == "Logistics & Freight":
        angle = f"Automate document/quote extraction & carrier workflows for {company_name} with Python + AI."
    elif industry == "Healthcare / Clinics":
        angle = f"Deploy an AI intake & missed-call booking agent across {company_name}'s locations."
    elif industry == "B2B Agency / RevOps":
        angle = f"Replace manual list verification with an automated scraping + LLM enrichment pipeline for {company_name}."
    elif industry == "E-Commerce":
        angle = f"Set up automated competitor price & supplier catalog monitoring for {company_name}."
    elif industry == "Web3 / Crypto Quant":
        angle = f"Build real-time multi-source Web3/social data pipelines & anomaly alerts for {company_name}."
    elif industry == "Legal & Compliance":
        angle = f"Build an AI intake triage & contract pre-review workflow for {company_name}."
    else:
        angle = f"Deploy a custom scraping & AI workflow pipeline to cut manual ops for {company_name}."

    summary = signal.description or (
        signal.text_snippet[:190] + ("..." if len(signal.text_snippet) > 190 else "")
    )
    if not summary:
        summary = f"Company website {signal.domain}."

    cold_email = _build_cold_email(company_name, industry, signal, pain_points, angle)

    return EnrichedLead(
        domain=signal.domain,
        url=signal.url,
        company_name=company_name,
        industry=industry,
        summary=summary,
        pages_crawled=signal.pages_crawled,
        emails=signal.emails,
        social_links=signal.social_links,
        tech_stack=signal.tech_stack,
        booking_tools=signal.booking_tools,
        hiring_roles=signal.hiring_roles,
        pain_points=pain_points,
        mx_valid=signal.mx_valid,
        mx_provider=signal.mx_provider,
        icp_score=total_score,
        score_breakdown=breakdown,
        outreach_angle=angle,
        cold_email=cold_email,
        source_mode="heuristic",
    )


async def _llm_enrich(signal: RawCompanySignal, settings: Settings) -> EnrichedLead | None:
    """Call OpenAI-compatible chat completions endpoint; return None on any failure."""
    if not settings.openai_api_key:
        return None

    baseline = _heuristic_enrich(signal)
    prompt = (
        f"Target ICP: {settings.icp_target_description}\n"
        "Analyze this company and return ONLY valid JSON with keys:\n"
        "company_name (str), industry (str), summary (str), pain_points (list[str]), "
        "fit_signals (int 0-35), tech_maturity (int 0-25), growth_signals (int 0-20), "
        "contactability (int 0-20), outreach_angle (str), "
        "cold_email_subject (str), cold_email_body (str, 70-100 words).\n\n"
        f"Domain: {signal.domain}\nTitle: {signal.title}\n"
        f"Description: {signal.description}\nSnippet: {signal.text_snippet[:700]}\n"
        f"Tech stack: {signal.tech_stack}\nBooking tools: {signal.booking_tools}\n"
        f"Hiring roles: {signal.hiring_roles}\nMX: {signal.mx_provider} (valid={signal.mx_valid})\n"
        f"Emails found: {[e.email for e in signal.emails]}"
    )

    endpoint = f"{settings.openai_base_url.rstrip('/')}/chat/completions"
    headers = {
        "Authorization": f"Bearer {settings.openai_api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": settings.llm_model,
        "temperature": 0.2,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": "You are a senior B2B revenue intelligence analyst. Output strict JSON."},
            {"role": "user", "content": prompt},
        ],
    }

    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.post(endpoint, headers=headers, json=payload)
            resp.raise_for_status()
            content = resp.json()["choices"][0]["message"]["content"]
            match = re.search(r"\{.*\}", content, re.DOTALL)
            data = json.loads(match.group(0) if match else content)

        breakdown = ScoreBreakdown(
            fit_signals=max(0, min(35, int(data.get("fit_signals", baseline.score_breakdown.fit_signals)))),
            tech_maturity=max(0, min(25, int(data.get("tech_maturity", baseline.score_breakdown.tech_maturity)))),
            growth_signals=max(0, min(20, int(data.get("growth_signals", baseline.score_breakdown.growth_signals)))),
            contactability=max(0, min(20, int(data.get("contactability", baseline.score_breakdown.contactability)))),
        )
        total = (
            breakdown.fit_signals
            + breakdown.tech_maturity
            + breakdown.growth_signals
            + breakdown.contactability
        )

        return baseline.model_copy(
            update={
                "company_name": str(data.get("company_name") or baseline.company_name),
                "industry": str(data.get("industry") or baseline.industry),
                "summary": str(data.get("summary") or baseline.summary),
                "pain_points": [str(x) for x in data.get("pain_points", baseline.pain_points)][:4],
                "icp_score": total,
                "score_breakdown": breakdown,
                "outreach_angle": str(data.get("outreach_angle") or baseline.outreach_angle),
                "cold_email": ColdEmailDraft(
                    subject=str(data.get("cold_email_subject") or baseline.cold_email.subject),
                    body=str(data.get("cold_email_body") or baseline.cold_email.body),
                ),
                "source_mode": "llm",
            }
        )
    except (httpx.HTTPError, KeyError, ValueError, TypeError):
        return None


async def enrich_signal(signal: RawCompanySignal, settings: Settings) -> EnrichedLead:
    """Enrich a scraped signal via LLM when configured, else deterministic 4-axis heuristic."""
    if settings.openai_api_key:
        llm_result = await _llm_enrich(signal, settings)
        if llm_result is not None:
            return llm_result
    return _heuristic_enrich(signal)
