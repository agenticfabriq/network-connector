"""
Local HTTP proxy — executes an HttpRequestFrame against the private tool
and returns an HttpResponseFrame.
"""

import base64
import logging
from typing import Optional

import httpx

from af_connector.frames import HttpRequestFrame, HttpResponseFrame, MAX_FRAME_BYTES

logger = logging.getLogger(__name__)

_RESPONSE_LIMIT = MAX_FRAME_BYTES


async def execute_request(frame: HttpRequestFrame) -> HttpResponseFrame:
    """
    Execute the HTTP request described in frame and return the response frame.

    Enforces the 10 MB response body limit. Streaming (SSE/chunked) is not
    supported in v1 — the response is read fully into memory.
    """
    body_bytes: Optional[bytes] = base64.b64decode(frame.body_b64) if frame.body_b64 else None

    try:
        async with httpx.AsyncClient(timeout=30.0, follow_redirects=True) as client:
            response = await client.request(
                method=frame.method,
                url=frame.url,
                headers=frame.headers,
                content=body_bytes,
            )

        resp_body = response.content
        if len(resp_body) > _RESPONSE_LIMIT:
            logger.warning("Response for req_id=%s exceeds 10 MB limit", frame.req_id)
            return HttpResponseFrame(
                req_id=frame.req_id,
                status_code=502,
                headers={},
                body_b64=base64.b64encode(b"response exceeded 10MB connector limit").decode(),
            )

        return HttpResponseFrame(
            req_id=frame.req_id,
            status_code=response.status_code,
            headers=dict(response.headers),
            body_b64=base64.b64encode(resp_body).decode() if resp_body else None,
        )

    except httpx.TimeoutException:
        return HttpResponseFrame(
            req_id=frame.req_id,
            status_code=504,
            headers={},
            body_b64=base64.b64encode(b"upstream request timed out").decode(),
        )
    except httpx.HTTPError as exc:
        return HttpResponseFrame(
            req_id=frame.req_id,
            status_code=502,
            headers={},
            body_b64=base64.b64encode(str(exc).encode()).decode(),
        )
