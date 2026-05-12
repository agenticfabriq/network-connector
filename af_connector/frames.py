"""
JSON-over-WebSocket frame protocol — connector side.

Kept as a standalone copy so the connector has zero dependency on af_gateway.
Must stay in sync with af_gateway/network_connector/frames.py.
"""

import dataclasses
import json
from dataclasses import dataclass, field
from typing import Any, Dict, Optional

MAX_FRAME_BYTES = 10 * 1024 * 1024

HELLO = "hello"
HELLO_ACK = "hello_ack"
HTTP_REQUEST = "http_request"
HTTP_RESPONSE = "http_response"
HEARTBEAT = "heartbeat"
ERROR = "error"


@dataclass
class HelloFrame:
    connector_id: str
    jwt: str
    frame_type: str = HELLO


@dataclass
class HelloAckFrame:
    session_id: str
    server_time: str
    frame_type: str = HELLO_ACK


@dataclass
class HttpRequestFrame:
    req_id: str
    method: str
    url: str
    headers: Dict[str, str] = field(default_factory=dict)
    body_b64: Optional[str] = None
    frame_type: str = HTTP_REQUEST


@dataclass
class HttpResponseFrame:
    req_id: str
    status_code: int
    headers: Dict[str, str] = field(default_factory=dict)
    body_b64: Optional[str] = None
    frame_type: str = HTTP_RESPONSE


@dataclass
class HeartbeatFrame:
    direction: str = "ping"
    frame_type: str = HEARTBEAT


@dataclass
class ErrorFrame:
    code: str
    message: str
    req_id: Optional[str] = None
    frame_type: str = ERROR


_TYPE_MAP = {
    HELLO: HelloFrame,
    HELLO_ACK: HelloAckFrame,
    HTTP_REQUEST: HttpRequestFrame,
    HTTP_RESPONSE: HttpResponseFrame,
    HEARTBEAT: HeartbeatFrame,
    ERROR: ErrorFrame,
}


def frame_to_bytes(frame: Any) -> bytes:
    return json.dumps(dataclasses.asdict(frame)).encode("utf-8")


def frame_from_json(data: bytes) -> Any:
    try:
        obj = json.loads(data)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON: {exc}") from exc
    frame_type = obj.get("frame_type")
    if frame_type not in _TYPE_MAP:
        raise ValueError(f"Unknown frame_type: {frame_type!r}")
    cls = _TYPE_MAP[frame_type]
    known = {f.name for f in dataclasses.fields(cls)}
    return cls(**{k: v for k, v in obj.items() if k in known})
