import asyncio
from urllib.parse import parse_qs, quote_plus, unquote, urlparse

import httpx
from bs4 import BeautifulSoup
from ddgs import DDGS

from lead_enrichment.config import Settings
from lead_enrichment.transport import ProxyPool, SmartFetcher

AGGREGATOR_DOMAINS: frozenset[str] = frozenset(
    {
        "linkedin.com",
        "facebook.com",
        "instagram.com",
        "x.com",
        "twitter.com",
        "youtube.com",
        "tiktok.com",
        "pinterest.com",
        "clutch.co",
        "g2.com",
        "capterra.com",
        "trustpilot.com",
        "yelp.com",
        "indeed.com",
        "glassdoor.com",
        "wikipedia.org",
        "reddit.com",
        "medium.com",
        "substack.com",
        "forbes.com",
        "techcrunch.com",
        "upwork.com",
        "fiverr.com",
        "freelancer.com",
        "contra.com",
        "goodfirms.co",
        "designrush.com",
        "sortlist.com",
        "crunchbase.com",
        "apollo.io",
        "zoominfo.com",
        "github.com",
        "gitlab.com",
        "google.com",
        "bing.com",
        "duckduckgo.com",
        "amazon.com",
        "apple.com",
        "microsoft.com",
        "hubspot.com",
        "salesforce.com",
        "shopify.com",
    }
)


def _normalize_host(url: str) -> str:
    host = urlparse(url).netloc.lower().split(":")[0]
    return host[4:] if host.startswith("www.") else host


def is_company_domain(url: str) -> bool:
    """Return True if URL points to a standalone company domain rather than a directory/social site."""
    host = _normalize_host(url)
    if not host or "." not in host:
        return False
    return not any(host == agg or host.endswith(f".{agg}") for agg in AGGREGATOR_DOMAINS)


def extract_root_url(url: str) -> str | None:
    """Extract clean https://<host> root URL if valid company domain."""
    parsed = urlparse(url if url.startswith(("http://", "https://")) else f"https://{url}")
    host = _normalize_host(parsed.geturl())
    if not host or "." not in host:
        return None
    root = f"https://{host}"
    return root if is_company_domain(root) else None


async def _search_serper(query: str, limit: int, api_key: str) -> list[str]:
    async with httpx.AsyncClient(timeout=12.0) as client:
        resp = await client.post(
            "https://google.serper.dev/search",
            headers={"X-API-KEY": api_key, "Content-Type": "application/json"},
            json={"q": query, "num": min(30, limit * 3)},
        )
        resp.raise_for_status()
        data = resp.json()
    return [item["link"] for item in data.get("organic", []) if "link" in item]


def _search_ddgs_sync(query: str, max_results: int) -> list[str]:
    results = DDGS().text(query, max_results=max_results)
    urls: list[str] = []
    for row in results:
        href = row.get("href") or row.get("link") or ""
        if href:
            urls.append(str(href))
    return urls


async def _search_ddg_html(query: str, settings: Settings) -> list[str]:
    search_url = f"https://html.duckduckgo.com/html/?q={quote_plus(query)}"
    pool = ProxyPool.from_config(settings.proxy_list, settings.proxies_file)
    async with SmartFetcher(timeout_sec=settings.scraper_timeout_sec, proxy_pool=pool) as fetcher:
        res = await fetcher.fetch(search_url)
    if not res.ok:
        return []

    soup = BeautifulSoup(res.html, "html.parser")
    urls: list[str] = []
    for anchor in soup.select("a.result__a, a.result__url"):
        href = str(anchor.get("href", "")).strip()
        if not href:
            continue
        if "uddg=" in href:
            parsed = parse_qs(urlparse(href).query)
            if "uddg" in parsed and parsed["uddg"]:
                urls.append(unquote(parsed["uddg"][0]))
        elif href.startswith(("http://", "https://")):
            urls.append(href)
    return urls


async def discover_company_urls(
    query: str,
    *,
    limit: int = 10,
    settings: Settings | None = None,
) -> list[str]:
    """Discover real company root URLs for a niche query, filtering directories and duplicates."""
    cfg = settings or Settings()
    raw_urls: list[str] = []

    if cfg.serper_api_key:
        try:
            raw_urls = await _search_serper(query, limit, cfg.serper_api_key)
        except httpx.HTTPError:
            raw_urls = []

    if not raw_urls:
        try:
            raw_urls = await asyncio.to_thread(_search_ddgs_sync, query, min(50, limit * 4))
        except Exception:
            raw_urls = []

    if not raw_urls:
        raw_urls = await _search_ddg_html(query, cfg)

    seen_domains: set[str] = set()
    clean_urls: list[str] = []
    for candidate in raw_urls:
        root = extract_root_url(candidate)
        if not root:
            continue
        host = _normalize_host(root)
        if host in seen_domains:
            continue
        seen_domains.add(host)
        clean_urls.append(root)
        if len(clean_urls) >= limit:
            break

    return clean_urls
