import asyncio
import time
from typing import Literal

from lead_enrichment.config import Settings, get_settings
from lead_enrichment.discovery import discover_company_urls
from lead_enrichment.enricher import enrich_signal
from lead_enrichment.models import EnrichedLead, RunSummary
from lead_enrichment.scraper import scrape_targets
from lead_enrichment.storage import LeadStorage
from lead_enrichment.transport import ProxyPool


async def run_pipeline(
    urls: list[str] | None = None,
    *,
    query: str | None = None,
    limit: int = 10,
    demo: bool = False,
    concurrency: int | None = None,
    settings: Settings | None = None,
) -> RunSummary:
    """Execute end-to-end discovery, multi-page scraping, MX check, AI enrichment, and SQLite persistence."""
    started = time.perf_counter()
    cfg = settings or get_settings()
    workers = concurrency or cfg.scraper_concurrency

    mode: Literal["discover", "batch", "demo"] = "demo" if demo else ("discover" if query else "batch")
    query_or_source = "built-in-demo" if demo else (query or f"{len(urls or [])} urls")

    target_urls = list(urls or [])
    if not demo and query:
        target_urls = await discover_company_urls(query, limit=limit, settings=cfg)

    proxy_pool = ProxyPool.from_config(cfg.proxy_list, cfg.proxies_file)
    signals = await scrape_targets(
        target_urls,
        demo=demo,
        concurrency=workers,
        timeout_sec=cfg.scraper_timeout_sec,
        max_pages=cfg.max_pages_per_domain,
        verify_mx=cfg.verify_mx,
        proxy_pool=proxy_pool,
    )

    ok_signals = [s for s in signals if s.fetch_ok]
    failed_count = len(signals) - len(ok_signals)

    enriched: list[EnrichedLead] = []
    if ok_signals:
        enriched = list(
            await asyncio.gather(*(enrich_signal(sig, cfg) for sig in ok_signals))
        )
        enriched.sort(key=lambda item: item.icp_score, reverse=True)

    storage = LeadStorage(cfg.lead_db_path)
    if enriched:
        storage.upsert_many(enriched)

    duration_ms = int((time.perf_counter() - started) * 1000)
    high_icp_count = sum(1 for item in enriched if item.icp_score >= 75)

    run_id = storage.save_run(
        mode=mode,
        query_or_source=query_or_source,
        total_targets=len(signals),
        succeeded=len(enriched),
        failed=failed_count,
        high_icp_count=high_icp_count,
        duration_ms=duration_ms,
    )

    return RunSummary(
        run_id=run_id,
        mode=mode,
        query_or_source=query_or_source,
        duration_ms=duration_ms,
        total_targets=len(signals),
        succeeded=len(enriched),
        failed=failed_count,
        high_icp_count=high_icp_count,
        leads=enriched,
    )
