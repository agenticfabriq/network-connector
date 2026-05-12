"""
Network Connector WebSocket client.

Connects to AF's tunnel endpoint, authenticates via HelloFrame + HS256 JWT,
then enters a read loop dispatching HttpRequestFrames to the local proxy.
Reconnects automatically with exponential backoff on any disconnect.
"""

import asyncio
import logging
import time
from datetime import datetime, timedelta, timezone
from typing import Optional

import jwt as pyjwt
import websockets
from websockets.exceptions import ConnectionClosed

from af_connector.frames import (
    HelloFrame, HelloAckFrame, HttpRequestFrame, HeartbeatFrame, ErrorFrame,
    frame_from_json, frame_to_bytes, MAX_FRAME_BYTES,
    HELLO_ACK, HTTP_REQUEST, HEARTBEAT, ERROR,
)
from af_connector.proxy import execute_request

logger = logging.getLogger(__name__)

_BACKOFF_CAP = 60.0
_HEARTBEAT_INTERVAL = 20.0


def _build_hello_jwt(connector_id: str, agent_secret: str) -> str:
    """Mint a short-lived HS256 JWT for tunnel authentication."""
    now = datetime.now(tz=timezone.utc)
    payload = {
        "sub": connector_id,
        "iat": now,
        "exp": now + timedelta(seconds=60),
    }
    return pyjwt.encode(payload, agent_secret, algorithm="HS256")


class ConnectorClient:
    def __init__(self, af_host: str, connector_id: str, agent_secret: str) -> None:
        self.af_host = af_host.rstrip("/")
        self.connector_id = connector_id
        self.agent_secret = agent_secret
        self._running = True

    def stop(self) -> None:
        self._running = False

    async def run(self) -> None:
        """Main reconnection loop with exponential backoff."""
        backoff = 1.0
        while self._running:
            try:
                await self._connect_and_loop()
                backoff = 1.0  # reset on clean disconnect
            except Exception as exc:
                logger.warning("Connector disconnected: %s. Reconnecting in %.0fs…", exc, backoff)
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, _BACKOFF_CAP)

    async def _connect_and_loop(self) -> None:
        tunnel_url = f"{self.af_host}/api/v1/connector/tunnel"
        logger.info("Connecting to %s", tunnel_url)

        async with websockets.connect(tunnel_url, max_size=MAX_FRAME_BYTES) as ws:
            # Send HelloFrame
            hello_jwt = _build_hello_jwt(self.connector_id, self.agent_secret)
            hello = HelloFrame(connector_id=self.connector_id, jwt=hello_jwt)
            await ws.send(frame_to_bytes(hello))

            # Await HelloAckFrame
            raw = await asyncio.wait_for(ws.recv(), timeout=15.0)
            ack_frame = frame_from_json(raw if isinstance(raw, bytes) else raw.encode())
            if not isinstance(ack_frame, HelloAckFrame):
                raise RuntimeError(f"Expected HelloAckFrame, got {type(ack_frame).__name__}")
            logger.info("Connected. Session: %s", ack_frame.session_id)

            # Start heartbeat sender
            heartbeat_task = asyncio.create_task(self._heartbeat_loop(ws))

            try:
                async for message in ws:
                    raw_bytes = message if isinstance(message, bytes) else message.encode()
                    if len(raw_bytes) > MAX_FRAME_BYTES:
                        logger.warning("Received oversized frame — ignoring")
                        continue
                    try:
                        frame = frame_from_json(raw_bytes)
                    except ValueError as exc:
                        logger.warning("Invalid frame: %s", exc)
                        continue

                    if isinstance(frame, HttpRequestFrame):
                        asyncio.create_task(self._handle_request(ws, frame))
                    elif isinstance(frame, HeartbeatFrame):
                        if frame.direction == "ping":
                            pong = HeartbeatFrame(direction="pong")
                            await ws.send(frame_to_bytes(pong))
                    elif isinstance(frame, ErrorFrame):
                        logger.warning("Error from AF: code=%s message=%s", frame.code, frame.message)
            finally:
                heartbeat_task.cancel()

    async def _handle_request(self, ws, frame: HttpRequestFrame) -> None:
        """Execute an incoming HttpRequestFrame and send back the response."""
        try:
            resp = await execute_request(frame)
            await ws.send(frame_to_bytes(resp))
        except Exception as exc:
            logger.error("Failed to handle request %s: %s", frame.req_id, exc)

    async def _heartbeat_loop(self, ws) -> None:
        while True:
            await asyncio.sleep(_HEARTBEAT_INTERVAL)
            try:
                ping = HeartbeatFrame(direction="ping")
                await ws.send(frame_to_bytes(ping))
            except Exception:
                break
