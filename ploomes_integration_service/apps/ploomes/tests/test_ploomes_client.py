"""Testes unitários do cliente async com mock HTTP (httpx.MockTransport)."""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest

from apps.ploomes.clients.ploomes_client import AsyncPloomesClient, PloomesAPIError


@pytest.mark.asyncio
async def test_get_deals_pagination_merges_pages():
    def handler(request: httpx.Request) -> httpx.Response:
        qs = str(request.url.query)
        if "$skip=0" in qs and "$top=1" in qs:
            return httpx.Response(200, json={"value": [{"Id": 1, "Title": "A"}]})
        if "$skip=1" in qs and "$top=1" in qs:
            return httpx.Response(200, json={"value": [{"Id": 2, "Title": "B"}]})
        if "$skip=2" in qs:
            return httpx.Response(200, json={"value": []})
        return httpx.Response(400, text=f"unexpected query: {qs}")

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as raw_client:
        client = AsyncPloomesClient(
            "test-key",
            base_url="https://api.test",
            timeout_s=5.0,
            max_retries=2,
            page_size=1,
            activities_path="InteractionRecords",
            max_pages=5,
        )
        client._client = raw_client  # noqa: SLF001 — injeção para teste
        rows = await client.get_deals()
        assert [r["Id"] for r in rows] == [1, 2]


@pytest.mark.asyncio
async def test_retry_on_503_then_success(monkeypatch):
    async def _no_sleep(_delay: float) -> None:
        return None

    monkeypatch.setattr(asyncio, "sleep", _no_sleep)

    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(503, text="upstream")
        return httpx.Response(200, json={"value": [{"Id": 9}]})

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as raw_client:
        client = AsyncPloomesClient(
            "test-key",
            base_url="https://api.test",
            timeout_s=5.0,
            max_retries=3,
            page_size=100,
            activities_path="InteractionRecords",
        )
        client._client = raw_client  # noqa: SLF001
        rows = await client._fetch_all_pages("Deals")  # noqa: SLF001
        assert rows[0]["Id"] == 9
        assert calls["n"] == 2


@pytest.mark.asyncio
async def test_401_raises_without_retry():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, text=json.dumps({"error": "auth"}))

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as raw_client:
        client = AsyncPloomesClient(
            "bad-key",
            base_url="https://api.test",
            timeout_s=5.0,
            max_retries=3,
            page_size=100,
            activities_path="InteractionRecords",
        )
        client._client = raw_client  # noqa: SLF001
        with pytest.raises(PloomesAPIError) as ei:
            await client._fetch_all_pages("Contacts")  # noqa: SLF001
        assert ei.value.status_code == 401
