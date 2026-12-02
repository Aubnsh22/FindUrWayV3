"""Bounded retry for transient provider failures."""
import asyncio
import httpx


async def request_with_backoff(client: httpx.AsyncClient, method: str, url: str, **kwargs) -> httpx.Response:
    for attempt in range(3):
        try:
            response = await client.request(method, url, **kwargs)
            response.raise_for_status()
            return response
        except (httpx.TimeoutException, httpx.TransportError, httpx.HTTPStatusError) as exc:
            if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code not in (429, 500, 502, 503, 504):
                raise
            if attempt == 2:
                raise
            await asyncio.sleep(min(2 ** attempt, 4))
    raise RuntimeError("unreachable")
