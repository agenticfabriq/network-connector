"""
af-connector CLI entry point.

Usage:
    af-connector run --af-host wss://dashboard.agenticfabriq.com \
                     --connector-id <UUID> \
                     --agent-secret <secret>

Environment variable fallbacks: AF_HOST, CONNECTOR_ID, CONNECTOR_AGENT_SECRET
"""

import asyncio
import logging
import os
import sys
from typing import Optional

import typer
import uvicorn
from fastapi import FastAPI

from af_connector.client import ConnectorClient

app = typer.Typer(name="af-connector", add_completion=False)
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger(__name__)

# Minimal health API so container orchestrators can probe liveness
_health_app = FastAPI(title="af-connector health")


@_health_app.get("/health")
async def health():
    return {"status": "ok"}


@app.command()
def run(
    af_host: Optional[str] = typer.Option(None, "--af-host", envvar="AF_HOST", help="AF gateway WSS URL"),
    connector_id: Optional[str] = typer.Option(None, "--connector-id", envvar="CONNECTOR_ID"),
    agent_secret: Optional[str] = typer.Option(None, "--agent-secret", envvar="CONNECTOR_AGENT_SECRET"),
    health_port: int = typer.Option(8080, "--health-port", envvar="HEALTH_PORT", help="Port for /health endpoint"),
):
    """Start the network connector tunnel."""
    missing = [name for name, val in [("af-host", af_host), ("connector-id", connector_id), ("agent-secret", agent_secret)] if not val]
    if missing:
        typer.echo(f"Error: missing required options: {', '.join(missing)}", err=True)
        raise typer.Exit(1)

    async def _run():
        # Start health server in background
        config = uvicorn.Config(_health_app, host="0.0.0.0", port=health_port, log_level="warning")
        server = uvicorn.Server(config)
        health_task = asyncio.create_task(server.serve())

        logger.info("af-connector starting — connector_id=%s  af_host=%s", connector_id, af_host)
        client = ConnectorClient(af_host=af_host, connector_id=connector_id, agent_secret=agent_secret)
        try:
            await client.run()
        finally:
            health_task.cancel()

    asyncio.run(_run())


if __name__ == "__main__":
    app()
