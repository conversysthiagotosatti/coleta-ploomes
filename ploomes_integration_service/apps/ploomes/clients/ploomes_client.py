"""Cliente HTTP assíncrono Ploomes (User-Key + OData), espelhando o padrão do Conversys."""

from __future__ import annotations

import asyncio
import logging
import random
from collections.abc import AsyncIterator
from typing import Any

import httpx

from core.http.ploomes_rate_limit import get_ploomes_http_rate_limiter
from core.http.retry_async import is_retryable_status
from core.utils.payload import rows_from_ploomes_payload

log = logging.getLogger("ploomes.client")


class PloomesAPIError(Exception):
    def __init__(self, status_code: int, body: str):
        self.status_code = status_code
        self.body = body
        super().__init__(f"Ploomes HTTP {status_code}")

    def __str__(self) -> str:
        base = f"Ploomes HTTP {self.status_code}"
        if not self.body or not str(self.body).strip():
            return base
        sn = summarize_ploomes_error_body(self.body, max_len=1200) or str(self.body).strip()[:1200]
        return f"{base} — {sn}"


def summarize_ploomes_error_body(body: str | None, max_len: int = 2000) -> str | None:
    if not body or not str(body).strip():
        return None
    b = str(body).strip()
    low = b[:200].lower()
    if "<!doctype" in low or b.lstrip().lower().startswith("<html"):
        return (
            "Resposta HTML de erro (gateway/Cloudflare). Tente novamente mais tarde; "
            "não indica erro de configuração local."
        )
    return b[:max_len]


class AsyncPloomesClient:
    """Cliente async com httpx: token User-Key, retry, timeout e logs estruturados."""

    def __init__(
        self,
        user_key: str,
        *,
        base_url: str,
        timeout_s: float,
        max_retries: int,
        page_size: int,
        activities_path: str,
        max_pages: int = 10_000,
    ) -> None:
        self.user_key = user_key.strip()
        raw = base_url.strip().rstrip("/")
        self.base_url = raw
        self.timeout_s = timeout_s
        self.max_retries = max_retries
        self.page_size = max(1, page_size)
        self.activities_path = activities_path.strip().lstrip("/")
        self.max_pages = max_pages
        self._client: httpx.AsyncClient | None = None

    def _headers(self) -> dict[str, str]:
        return {
            "User-Key": self.user_key,
            "Accept": "application/json",
            "Content-Type": "application/json",
        }

    async def __aenter__(self) -> AsyncPloomesClient:
        self._client = httpx.AsyncClient(timeout=self.timeout_s)
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    def _ensure_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=self.timeout_s)
        return self._client

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    async def _request_json(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
    ) -> Any:
        url = f"{self.base_url}/{path.lstrip('/')}"
        client = self._ensure_client()
        limiter = get_ploomes_http_rate_limiter()
        operation = f"{method} {path}"
        last_exc: PloomesAPIError | None = None

        for attempt in range(max(1, self.max_retries)):
            try:
                await limiter.acquire()
                r = await client.request(method, url, headers=self._headers(), params=params)
                body_preview = (r.text or "")[:8000]
                if r.status_code < 400:
                    try:
                        data = r.json()
                    except ValueError as exc:
                        raise PloomesAPIError(r.status_code, f"Resposta não é JSON: {exc}") from exc
                    log.info(
                        "ploomes_http_ok",
                        extra={
                            "extra_fields": {
                                "method": method,
                                "url": url,
                                "status": r.status_code,
                                "params": params or {},
                            }
                        },
                    )
                    return data
                if r.status_code == 429:
                    await limiter.on_rate_limited()
                if is_retryable_status(r.status_code):
                    raise PloomesAPIError(r.status_code, body_preview)
                raise PloomesAPIError(r.status_code, body_preview)
            except PloomesAPIError as exc:
                last_exc = exc
                if attempt >= self.max_retries - 1:
                    break
                if exc.status_code == 429:
                    log.warning(
                        "ploomes_http_429_retry",
                        extra={
                            "extra_fields": {
                                "operation": operation,
                                "attempt": attempt + 1,
                            }
                        },
                    )
                    continue
                if not is_retryable_status(exc.status_code):
                    break
                delay = min(30.0, 2.0 * (2**attempt))
                sleep_s = delay + random.uniform(0, delay * 0.2)
                log.warning(
                    "retry_scheduled",
                    extra={
                        "extra_fields": {
                            "operation": operation,
                            "attempt": attempt + 1,
                            "sleep_s": round(sleep_s, 3),
                            "error": str(exc),
                        }
                    },
                )
                await asyncio.sleep(sleep_s)

        if last_exc is None:
            raise RuntimeError("ploomes request failed without exception")
        log.error(
            "ploomes_http_error",
            extra={
                "extra_fields": {
                    "method": method,
                    "url": url,
                    "status": last_exc.status_code,
                    "body_preview": summarize_ploomes_error_body(last_exc.body, max_len=1200),
                }
            },
        )
        raise last_exc

    async def _fetch_all_pages(
        self,
        resource_path: str,
        *,
        odata_filter: str | None = None,
        extra_params: dict[str, Any] | None = None,
        orderby: str | None = None,
    ) -> list[dict[str, Any]]:
        collected: list[dict[str, Any]] = []
        skip = 0
        pages_done = 0
        for _page_idx in range(self.max_pages):
            params: dict[str, Any] = {"$skip": skip, "$top": self.page_size}
            if odata_filter:
                params["$filter"] = odata_filter
            if orderby:
                params["$orderby"] = orderby
            if extra_params:
                for k, v in extra_params.items():
                    if k not in params:
                        params[k] = v
            payload = await self._request_json("GET", resource_path, params=params)
            rows = rows_from_ploomes_payload(payload)
            pages_done += 1
            if not rows:
                break
            collected.extend(rows)
            if len(rows) < self.page_size:
                break
            skip += self.page_size
        log.info(
            "ploomes_pagination_complete",
            extra={
                "extra_fields": {
                    "resource": resource_path,
                    "pages": pages_done,
                    "rows": len(collected),
                }
            },
        )
        return collected

    async def iter_resource_batches(
        self,
        resource_path: str,
        *,
        batch_size: int = 50,
        orderby: str = "CreateDate asc, Id asc",
        odata_filter: str | None = None,
        extra_params: dict[str, Any] | None = None,
    ) -> AsyncIterator[list[dict[str, Any]]]:
        """
        Pagina um recurso OData (ex.: ``Deals``, ``Quotes``, ``Quotes@Products``) com ``$top`` fixo.
        Emite um lote por página até página vazia ou lote menor que ``batch_size``.
        """
        path = resource_path.strip().lstrip("/")
        skip = 0
        pages_done = 0
        bs = max(1, batch_size)
        merged_extra: dict[str, Any] = dict(extra_params or {})
        if path.lower() == "deals" and "$expand" not in merged_extra:
            merged_extra["$expand"] = "OtherProperties"
        for _page_idx in range(self.max_pages):
            params: dict[str, Any] = {"$skip": skip, "$top": bs, "$orderby": orderby}
            if odata_filter:
                params["$filter"] = odata_filter
            for k, v in merged_extra.items():
                if k not in params:
                    params[k] = v
            payload = await self._request_json("GET", path, params=params)
            rows = rows_from_ploomes_payload(payload)
            pages_done += 1
            if not rows:
                break
            yield rows
            if len(rows) < bs:
                break
            skip += bs
        log.info(
            "ploomes_resource_batches_complete",
            extra={
                "extra_fields": {
                    "resource": path,
                    "pages": pages_done,
                    "batch_size": bs,
                    "orderby": orderby,
                }
            },
        )

    async def iter_deals_batches(
        self,
        *,
        batch_size: int = 50,
        orderby: str = "CreateDate asc, Id asc",
        odata_filter: str | None = None,
        extra_params: dict[str, Any] | None = None,
    ) -> AsyncIterator[list[dict[str, Any]]]:
        """Pagina ``Deals`` — delega a :meth:`iter_resource_batches`."""
        async for batch in self.iter_resource_batches(
            "Deals",
            batch_size=batch_size,
            orderby=orderby,
            odata_filter=odata_filter,
            extra_params=extra_params,
        ):
            yield batch

    async def get_deals(
        self,
        *,
        odata_filter: str | None = None,
        extra_params: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        merged: dict[str, Any] = dict(extra_params or {})
        if "$expand" not in merged:
            merged["$expand"] = "OtherProperties"
        return await self._fetch_all_pages(
            "Deals",
            odata_filter=odata_filter,
            extra_params=merged,
        )

    async def get_contacts(
        self,
        *,
        odata_filter: str | None = None,
        extra_params: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        merged: dict[str, Any] = dict(extra_params or {})
        if "$expand" not in merged:
            merged["$expand"] = "Owner"
        return await self._fetch_all_pages(
            "Contacts",
            odata_filter=odata_filter,
            extra_params=merged,
        )

    async def get_fields(
        self,
        *,
        odata_filter: str | None = None,
        extra_params: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        return await self._fetch_all_pages("Fields", odata_filter=odata_filter, extra_params=extra_params)

    async def get_activities(
        self,
        *,
        odata_filter: str | None = None,
        extra_params: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        """Atividades / interações — path configurável (padrão InteractionRecords na API v2)."""
        return await self._fetch_all_pages(
            self.activities_path,
            odata_filter=odata_filter,
            extra_params=extra_params,
        )
