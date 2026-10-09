from pathlib import Path
from typing import Any

import pytest
from aiohttp.test_utils import TestClient, TestServer

from config import load_config
from dashboard import create_dashboard_app
from ingestion.paper_scanner import PaperScanner
from models.contracts import Network


class EmptyPoolSource:
    def __init__(self) -> None:
        self.calls: list[tuple[Network, int]] = []

    async def get_pools(self, network: Network, page: int = 1) -> list[dict[str, Any]]:
        self.calls.append((network, page))
        return []


@pytest.mark.asyncio
async def test_dashboard_serves_ui_and_runs_scan() -> None:
    config = load_config(
        Path(__file__).resolve().parents[1] / "config.yaml",
        env={"PAPER_TRADING": "true"},
    )
    config = config.model_copy(
        update={
            "runtime": config.runtime.model_copy(update={"networks": ["solana"]}),
            "ingestion": config.ingestion.model_copy(
                update={"new_pools_pages": {"solana": 1}}
            ),
        }
    )
    source = EmptyPoolSource()
    scanner = PaperScanner(config, source)
    client = TestClient(TestServer(create_dashboard_app(scanner)))
    await client.start_server()
    try:
        page = await client.get("/")
        page_text = await page.text()
        assert page.status == 200
        assert "Market Observatory" in page_text

        script = await client.get("/assets/dashboard.js")
        assert script.status == 200
        assert "Run market scan" in await script.text()

        initial_status = await client.get("/api/status")
        assert (await initial_status.json())["report"] is None

        scan_response = await client.post("/api/scan")
        scan_status = await scan_response.json()
        assert scan_response.status == 200
        assert scan_status["scanning"] is False
        assert scan_status["report"]["fetched_pool_count"] == 0
        assert scan_status["report"]["candidates"] == []
        assert scan_status["last_scan_at"]
        assert len(scan_status["history"]) == 1
        assert source.calls == [(Network.solana, 1)]

        saved_status = await client.get("/api/status")
        assert (await saved_status.json())["report"]["reported_count"] == 0
    finally:
        await client.close()
