import asyncio
import json
import re
from typing import Literal
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

from lead_enrichment.demo_data import DEMO_HTML_FIXTURES
from lead_enrichment.dns_verify import verify_domain_mx
from lead_enrichment.models import ContactEmail, RawCompanySignal
from lead_enrichment.transport import ProxyPool, SmartFetcher

EMAIL_RE = re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")
OBFUSCATED_EMAIL_RE = re.compile(
    r"([a-zA-Z0-9._%+-]+)\s*(?:\[at\]|\(at\)|@)\s*([a-zA-Z0-9.-]+)\s*(?:\[dot\]|\(dot\)|\.)\s*([a-zA-Z]{2,})",
    re.I,
)
IGNORED_EMAIL_EXTENSIONS = (".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".css", ".js", ".woff")
IGNORED_EMAIL_PREFIXES = ("noreply@", "no-reply@", "donotreply@", "mailer-daemon@", "privacy@", "abuse@")
IGNORED_EMAIL_DOMAINS = ("example.com", "sentry.io", "wixpress.com", "schema.org", "w3.org")

TECH_SIGNATURES: dict[str, tuple[str, ...]] = {
    "HubSpot": ("hs-scripts.com", "hubspot", "hsforms"),
    "Salesforce": ("salesforce.com", "force.com", "pardot"),
    "Pipedrive": ("pipedrive.com", "pipedrivewebforms"),
    "Intercom": ("intercom.io", "intercomcdn"),
    "Zendesk": ("zdassets.com", "zendesk"),
    "Drift": ("js.driftt.com", "drift.com"),
    "Crisp": ("client.crisp.chat",),
    "GoHighLevel": ("leadconnectorhq.com", "msgsndr.com"),
    "Klaviyo": ("klaviyo.com", "static.klaviyo"),
    "ActiveCampaign": ("activehosted.com", "activecampaign"),
    "Marketo": ("mktoresp.com", "marketo"),
    "Shopify": ("cdn.shopify.com", "shopify"),
    "WooCommerce": ("woocommerce", "wc-ajax"),
    "Webflow": ("website-files.com", "webflow"),
    "Framer": ("framerusercontent.com", "framer.com"),
    "WordPress": ("wp-content", "wp-includes"),
    "Next.js": ("_next/static", "__next"),
    "React": ("react-root", "data-reactroot"),
    "Squarespace": ("squarespace.com", "sqsp"),
    "Stripe": ("js.stripe.com", "stripe"),
    "GTM": ("googletagmanager.com",),
    "GA4": ("google-analytics.com/g/", "gtag("),
    "Segment": ("cdn.segment.com",),
    "PostHog": ("posthog.com", "us.i.posthog"),
    "Mixpanel": ("mixpanel.com",),
    "Hotjar": ("static.hotjar.com",),
    "Meta Pixel": ("connect.facebook.net", "fbq("),
    "LinkedIn Insight": ("snap.licdn.com",),
}

BOOKING_SIGNATURES: dict[str, tuple[str, ...]] = {
    "Calendly": ("calendly.com",),
    "Cal.com": ("cal.com/", "app.cal.com"),
    "Chili Piper": ("chilipiper.com",),
    "HubSpot Meetings": ("meetings.hubspot.com",),
    "Acuity": ("acuityscheduling.com",),
}

HIRING_ROLE_PATTERNS: dict[str, tuple[str, ...]] = {
    "Operations Coordinator": ("operations coordinator", "ops coordinator"),
    "SDR / Outbound": ("sdr", "sales development"),
    "Lead Researcher": ("lead researcher", "data researcher", "list building"),
    "Data Entry": ("data entry", "manual entry"),
    "RevOps": ("revops", "revenue operations"),
    "Customer Support": ("customer support", "support specialist"),
    "Paralegal": ("paralegal", "legal assistant"),
    "Recruiter": ("recruiter", "talent sourcer"),
    "Account Executive": ("account executive",),
}


def decode_cfemail(hex_str: str) -> str:
    """Decode Cloudflare XOR-obfuscated email string."""
    cleaned = hex_str.strip()
    if len(cleaned) < 4 or len(cleaned) % 2 != 0:
        return ""
    try:
        key = int(cleaned[:2], 16)
        chars = [chr(int(cleaned[i : i + 2], 16) ^ key) for i in range(2, len(cleaned), 2)]
        decoded = "".join(chars)
        return decoded if EMAIL_RE.fullmatch(decoded) else ""
    except ValueError:
        return ""


def normalize_url(raw_url: str) -> str:
    """Ensure a URL has an HTTPS scheme."""
    cleaned = raw_url.strip()
    if not cleaned:
        return ""
    if not cleaned.startswith(("http://", "https://")):
        return f"https://{cleaned}"
    return cleaned


def extract_domain(url: str) -> str:
    """Extract lowercase hostname without www prefix."""
    host = urlparse(url).netloc.lower().split(":")[0]
    return host[4:] if host.startswith("www.") else host


def classify_email(email: str) -> Literal["decision_maker", "sales_ops", "general", "support"]:
    """Categorize extracted email address by local-part intent."""
    local = email.split("@", 1)[0].lower()
    if any(k in local for k in ("founder", "ceo", "cto", "partner", "owner", "exec", "director")):
        return "decision_maker"
    if any(k in local for k in ("sales", "growth", "ops", "revops", "bizdev", "talent", "intake", "wholesale")):
        return "sales_ops"
    if any(k in local for k in ("support", "help", "care")):
        return "support"
    return "general"


def _is_valid_business_email(email: str) -> bool:
    low = email.lower().strip()
    if not EMAIL_RE.fullmatch(low):
        return False
    if low.endswith(IGNORED_EMAIL_EXTENSIONS):
        return False
    if low.startswith(IGNORED_EMAIL_PREFIXES):
        return False
    domain_part = low.split("@", 1)[1]
    return not any(domain_part == d or domain_part.endswith(f".{d}") for d in IGNORED_EMAIL_DOMAINS)


def _extract_jsonld(soup: BeautifulSoup) -> tuple[str, str, list[str], list[str]]:
    org_name = ""
    industry = ""
    emails: list[str] = []
    same_as: list[str] = []

    for script in soup.find_all("script", attrs={"type": re.compile(r"ld\+json", re.I)}):
        raw = script.string or script.get_text()
        if not raw:
            continue
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            continue
        items = payload if isinstance(payload, list) else [payload]
        for item in items:
            if not isinstance(item, dict):
                continue
            item_type = str(item.get("@type", ""))
            if any(t in item_type for t in ("Organization", "LocalBusiness", "Corporation")):
                org_name = org_name or str(item.get("name", "")).strip()
                industry = industry or str(item.get("industry", "")).strip()
                if item.get("email"):
                    emails.append(str(item["email"]).replace("mailto:", "").strip())
                raw_same = item.get("sameAs", [])
                if isinstance(raw_same, list):
                    same_as.extend(str(x) for x in raw_same if x)
                elif isinstance(raw_same, str):
                    same_as.append(raw_same)
    return org_name, industry, emails, same_as


def parse_company_html(url: str, html: str, *, page_path: str = "/") -> RawCompanySignal:
    """Parse a single HTML page into structured company signals."""
    domain = extract_domain(url)
    soup = BeautifulSoup(html, "html.parser")

    title = soup.title.string.strip() if soup.title and soup.title.string else ""
    meta_desc = ""
    meta_tag = soup.find("meta", attrs={"name": re.compile(r"^description$", re.I)})
    if meta_tag and meta_tag.get("content"):
        meta_desc = str(meta_tag["content"]).strip()

    og_site_name = ""
    og_tag = soup.find("meta", attrs={"property": re.compile(r"^og:site_name$", re.I)})
    if og_tag and og_tag.get("content"):
        og_site_name = str(og_tag["content"]).strip()

    jsonld_org, jsonld_ind, jsonld_emails, jsonld_same_as = _extract_jsonld(soup)

    raw_text = " ".join(soup.get_text(" ", strip=True).split())
    text_snippet = raw_text[:700]

    candidate_emails: set[str] = set(EMAIL_RE.findall(raw_text))
    candidate_emails.update(jsonld_emails)

    for m in OBFUSCATED_EMAIL_RE.finditer(raw_text):
        candidate_emails.add(f"{m.group(1)}@{m.group(2)}.{m.group(3)}")

    for tag in soup.select("[data-cfemail]"):
        decoded = decode_cfemail(str(tag.get("data-cfemail", "")))
        if decoded:
            candidate_emails.add(decoded)

    for anchor in soup.find_all("a", href=True):
        href = str(anchor["href"]).strip()
        if "/cdn-cgi/l/email-protection#" in href:
            hex_part = href.split("#", 1)[1].split("?", 1)[0]
            decoded = decode_cfemail(hex_part)
            if decoded:
                candidate_emails.add(decoded)
        elif href.lower().startswith("mailto:"):
            candidate_emails.add(href[7:].split("?")[0].strip())

    contacts = [
        ContactEmail(email=e.lower(), category=classify_email(e), source_page=page_path)
        for e in sorted(candidate_emails)
        if _is_valid_business_email(e)
    ]

    social_links: dict[str, str] = {}
    has_pricing = False
    has_careers = False
    has_contact = False

    all_links = [str(a["href"]).strip() for a in soup.find_all("a", href=True)] + jsonld_same_as
    for href in all_links:
        low = href.lower()
        if "linkedin.com/" in low and "linkedin" not in social_links:
            social_links["linkedin"] = href
        elif ("x.com/" in low or "twitter.com/" in low) and "x" not in social_links:
            social_links["x"] = href
        elif "github.com/" in low and "github" not in social_links:
            social_links["github"] = href
        elif ("t.me/" in low or "telegram.me/" in low) and "telegram" not in social_links:
            social_links["telegram"] = href
        if "pricing" in low:
            has_pricing = True
        if "career" in low or "jobs" in low:
            has_careers = True
        if "contact" in low:
            has_contact = True

    html_lower = html.lower()
    tech_stack = [
        tech for tech, markers in TECH_SIGNATURES.items() if any(m in html_lower for m in markers)
    ]
    booking_tools = [
        tool for tool, markers in BOOKING_SIGNATURES.items() if any(m in html_lower for m in markers)
    ]

    corpus_lower = f"{title} {meta_desc} {raw_text}".lower()
    hiring_roles = [
        role for role, patterns in HIRING_ROLE_PATTERNS.items() if any(p in corpus_lower for p in patterns)
    ]

    return RawCompanySignal(
        url=url,
        domain=domain,
        title=title,
        description=meta_desc,
        text_snippet=text_snippet,
        og_site_name=og_site_name,
        jsonld_org_name=jsonld_org,
        jsonld_industry=jsonld_ind,
        pages_crawled=[page_path],
        emails=contacts,
        social_links=social_links,
        tech_stack=tech_stack,
        booking_tools=booking_tools,
        hiring_roles=hiring_roles,
        has_pricing_page=has_pricing,
        has_careers_page=has_careers,
        has_contact_page=has_contact,
        fetch_ok=True,
    )


def discover_priority_subpages(base_url: str, html: str, max_subpages: int = 3) -> list[str]:
    """Select high-signal internal pages (contact, about, pricing, careers) on the same domain."""
    if max_subpages <= 0:
        return []
    base_domain = extract_domain(base_url)
    soup = BeautifulSoup(html, "html.parser")
    priority_groups: list[tuple[int, str]] = []
    seen_paths: set[str] = {"", "/"}

    for anchor in soup.find_all("a", href=True):
        href = str(anchor["href"]).strip()
        if not href or href.startswith(("#", "mailto:", "tel:", "javascript:")):
            continue
        full = urljoin(base_url, href).split("#", 1)[0].split("?", 1)[0]
        if extract_domain(full) != base_domain:
            continue
        path = urlparse(full).path.rstrip("/") or "/"
        if path in seen_paths:
            continue
        low = f"{path} {anchor.get_text(' ', strip=True)}".lower()
        rank: int | None = None
        if any(k in low for k in ("contact", "get-in-touch", "reach-us")):
            rank = 0
        elif any(k in low for k in ("about", "team", "company")):
            rank = 1
        elif any(k in low for k in ("pricing", "plans")):
            rank = 2
        elif any(k in low for k in ("career", "jobs", "hiring")):
            rank = 3
        if rank is not None:
            seen_paths.add(path)
            priority_groups.append((rank, full))

    priority_groups.sort(key=lambda item: item[0])
    return [url for _, url in priority_groups[:max_subpages]]


def _merge_signals(primary: RawCompanySignal, extras: list[RawCompanySignal]) -> RawCompanySignal:
    """Merge multi-page signals into a single deduplicated company signal."""
    all_signals = [primary, *extras]
    email_map: dict[str, ContactEmail] = {}
    social_links: dict[str, str] = {}
    tech_set: set[str] = set()
    booking_set: set[str] = set()
    hiring_set: set[str] = set()
    pages: list[str] = []
    snippets: list[str] = []

    for sig in all_signals:
        for p in sig.pages_crawled:
            if p not in pages:
                pages.append(p)
        for email_obj in sig.emails:
            email_map.setdefault(email_obj.email, email_obj)
        for net, link in sig.social_links.items():
            social_links.setdefault(net, link)
        tech_set.update(sig.tech_stack)
        booking_set.update(sig.booking_tools)
        hiring_set.update(sig.hiring_roles)
        if sig.text_snippet:
            snippets.append(sig.text_snippet)

    return primary.model_copy(
        update={
            "pages_crawled": pages,
            "emails": list(email_map.values()),
            "social_links": social_links,
            "tech_stack": sorted(tech_set),
            "booking_tools": sorted(booking_set),
            "hiring_roles": sorted(hiring_set),
            "text_snippet": " | ".join(snippets)[:1200],
            "has_pricing_page": any(s.has_pricing_page for s in all_signals),
            "has_careers_page": any(s.has_careers_page for s in all_signals),
            "has_contact_page": any(s.has_contact_page for s in all_signals),
        }
    )


async def _scrape_domain(
    fetcher: SmartFetcher,
    semaphore: asyncio.Semaphore,
    url: str,
    *,
    max_pages: int,
    verify_mx: bool,
) -> RawCompanySignal:
    async with semaphore:
        root_res = await fetcher.fetch(url)
        domain = extract_domain(root_res.url or url)
        if not root_res.ok:
            return RawCompanySignal(
                url=url,
                domain=domain,
                http_status=root_res.status_code,
                transport=root_res.transport,
                fetch_ok=False,
                error=root_res.error or "Failed to fetch root page",
            )

        primary = parse_company_html(root_res.url, root_res.html, page_path="/")
        primary.http_status = root_res.status_code
        primary.transport = root_res.transport

        subpages = discover_priority_subpages(
            root_res.url, root_res.html, max_subpages=max(0, max_pages - 1)
        )
        extras: list[RawCompanySignal] = []
        if subpages:
            sub_results = await asyncio.gather(*(fetcher.fetch(sub) for sub in subpages))
            for sub_url, sub_res in zip(subpages, sub_results, strict=True):
                if sub_res.ok:
                    path = urlparse(sub_res.url or sub_url).path or "/"
                    extras.append(parse_company_html(sub_res.url, sub_res.html, page_path=path))

        merged = _merge_signals(primary, extras)
        if verify_mx:
            mx_valid, mx_provider = await verify_domain_mx(merged.domain)
            merged.mx_valid = mx_valid
            merged.mx_provider = mx_provider
        return merged


async def scrape_targets(
    urls: list[str],
    *,
    demo: bool = False,
    concurrency: int = 5,
    timeout_sec: float = 15.0,
    max_pages: int = 4,
    verify_mx: bool = True,
    proxy_pool: ProxyPool | None = None,
) -> list[RawCompanySignal]:
    """Scrape built-in demo fixtures or live multi-page target URLs."""
    if demo:
        signals: list[RawCompanySignal] = []
        for url, payload in DEMO_HTML_FIXTURES.items():
            sig = parse_company_html(url, str(payload["html"]), page_path="/")
            sig.mx_valid = bool(payload["mx_valid"])
            sig.mx_provider = str(payload["mx_provider"])
            sig.transport = "demo"
            sig.http_status = 200
            signals.append(sig)
        return signals

    normalized = [normalize_url(u) for u in urls if u.strip()]
    if not normalized:
        return []

    semaphore = asyncio.Semaphore(max(1, concurrency))
    async with SmartFetcher(timeout_sec=timeout_sec, proxy_pool=proxy_pool) as fetcher:
        tasks = [
            _scrape_domain(
                fetcher,
                semaphore,
                u,
                max_pages=max_pages,
                verify_mx=verify_mx,
            )
            for u in normalized
        ]
        return await asyncio.gather(*tasks)
