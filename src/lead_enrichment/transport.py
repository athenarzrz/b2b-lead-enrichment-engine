import asyncio
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import httpx

try:
    from curl_cffi.requests import AsyncSession as CurlAsyncSession

    HAS_CURL_CFFI = True
except ImportError:  # pragma: no cover - fallback if curl_cffi is unavailable
    CurlAsyncSession = None  # type: ignore[assignment]
    HAS_CURL_CFFI = False

MAX_HTML_BYTES = 2 * 1024 * 1024
DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


class ProxyPool:
    """Round-robin proxy pool with temporary cooldown for failed proxies."""

    def __init__(self, proxies: list[str] | None = None, cooldown_sec: float = 60.0) -> None:
        self._proxies = [p.strip() for p in (proxies or []) if p.strip()]
        self._cooldown_sec = cooldown_sec
        self._failed_until: dict[str, float] = {}
        self._idx = 0

    @classmethod
    def from_config(cls, proxy_list: str = "", proxies_file: Path | None = None) -> "ProxyPool":
        items: list[str] = []
        if proxy_list.strip():
            items.extend(p.strip() for p in proxy_list.split(",") if p.strip())
        if proxies_file and proxies_file.exists():
            for line in proxies_file.read_text(encoding="utf-8").splitlines():
                stripped = line.strip()
                if stripped and not stripped.startswith("#"):
                    items.append(stripped)
        return cls(items)

    def next_proxy(self) -> str | None:
        if not self._proxies:
            return None
        now = time.monotonic()
        total = len(self._proxies)
        for _ in range(total):
            candidate = self._proxies[self._idx % total]
            self._idx += 1
            if self._failed_until.get(candidate, 0.0) <= now:
                return candidate
        return self._proxies[0]

    def mark_failed(self, proxy: str | None) -> None:
        if proxy:
            self._failed_until[proxy] = time.monotonic() + self._cooldown_sec

    def __len__(self) -> int:
        return len(self._proxies)


@dataclass
class FetchResult:
    """Result of fetching an HTML document."""

    url: str
    html: str = ""
    status_code: int | None = None
    transport: Literal["curl_cffi", "httpx"] = "httpx"
    error: str | None = None

    @property
    def ok(self) -> bool:
        return bool(self.html) and self.error is None


class SmartFetcher:
    """Async fetcher using curl_cffi Chrome TLS impersonation with httpx fallback."""

    def __init__(
        self,
        *,
        timeout_sec: float = 15.0,
        proxy_pool: ProxyPool | None = None,
        prefer_curl_cffi: bool = True,
    ) -> None:
        self.timeout_sec = timeout_sec
        self.proxy_pool = proxy_pool or ProxyPool()
        self.prefer_curl_cffi = prefer_curl_cffi and HAS_CURL_CFFI
        self._curl_session: object | None = None
        self._httpx_client: httpx.AsyncClient | None = None

    async def __aenter__(self) -> "SmartFetcher":
        if self.prefer_curl_cffi and CurlAsyncSession is not None:
            self._curl_session = CurlAsyncSession(
                impersonate="chrome",
                timeout=self.timeout_sec,
                allow_redirects=True,
            )
        self._httpx_client = httpx.AsyncClient(
            timeout=self.timeout_sec,
            follow_redirects=True,
            headers={
                "User-Agent": DEFAULT_USER_AGENT,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "en-US,en;q=0.9",
            },
        )
        return self

    async def __aexit__(self, *args: object) -> None:
        if self._curl_session is not None:
            await self._curl_session.close()  # type: ignore[attr-defined]
        if self._httpx_client is not None:
            await self._httpx_client.aclose()

    async def _fetch_curl(self, url: str, proxy: str | None) -> FetchResult:
        assert self._curl_session is not None
        kwargs: dict[str, object] = {}
        if proxy:
            kwargs["proxies"] = {"http": proxy, "https": proxy}
        resp = await self._curl_session.get(url, **kwargs)  # type: ignore[attr-defined]
        status = int(resp.status_code)
        ctype = str(resp.headers.get("content-type", "")).lower()
        if status >= 400:
            return FetchResult(url=str(resp.url), status_code=status, transport="curl_cffi", error=f"HTTP {status}")
        if ctype and not any(t in ctype for t in ("text/html", "application/xhtml", "text/plain")):
            return FetchResult(
                url=str(resp.url),
                status_code=status,
                transport="curl_cffi",
                error=f"Unsupported content-type: {ctype}",
            )
        text = resp.text[:MAX_HTML_BYTES]
        return FetchResult(url=str(resp.url), html=text, status_code=status, transport="curl_cffi")

    async def _fetch_httpx(self, url: str) -> FetchResult:
        assert self._httpx_client is not None
        resp = await self._httpx_client.get(url)
        status = resp.status_code
        ctype = resp.headers.get("content-type", "").lower()
        if status >= 400:
            return FetchResult(url=str(resp.url), status_code=status, transport="httpx", error=f"HTTP {status}")
        if ctype and not any(t in ctype for t in ("text/html", "application/xhtml", "text/plain")):
            return FetchResult(
                url=str(resp.url),
                status_code=status,
                transport="httpx",
                error=f"Unsupported content-type: {ctype}",
            )
        return FetchResult(
            url=str(resp.url),
            html=resp.text[:MAX_HTML_BYTES],
            status_code=status,
            transport="httpx",
        )

    async def fetch(self, url: str) -> FetchResult:
        """Fetch URL with retry/backoff, proxy rotation, and httpx fallback."""
        last_result = FetchResult(url=url, error="Fetch failed")
        for attempt in range(2):
            proxy = self.proxy_pool.next_proxy()
            if self.prefer_curl_cffi and self._curl_session is not None:
                try:
                    res = await self._fetch_curl(url, proxy)
                    if res.ok:
                        return res
                    last_result = res
                    if res.status_code in (403, 429):
                        self.proxy_pool.mark_failed(proxy)
                except Exception as exc:
                    self.proxy_pool.mark_failed(proxy)
                    last_result = FetchResult(url=url, transport="curl_cffi", error=str(exc))

            if self._httpx_client is not None:
                try:
                    res = await self._fetch_httpx(url)
                    if res.ok:
                        return res
                    last_result = res
                except httpx.HTTPError as exc:
                    last_result = FetchResult(url=url, transport="httpx", error=str(exc))

            if attempt == 0:
                await asyncio.sleep(0.45)

        return last_result
