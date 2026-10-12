import asyncio
import logging
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from pydantic import ValidationError

from config import AppConfig, load_config
from filters.arithmetic import arithmetic_check
from ingestion.clients import GeckoTerminalClient, MarketDataResponseError
from models.contracts import Network
from models.schemas import NormalizationError, NormalizedToken, RawPool
from utils.address import normalize_address
from utils.clock import Clock, SystemClock
from utils.http import PermanentError, SharedHttpClient, TransientError

logger = logging.getLogger(__name__)


class PoolSource(Protocol):
    async def get_pools(self, network: Network, page: int = 1) -> list[dict[str, object]]: ...


@dataclass(frozen=True)
class PaperScanReport:
    fetched_pool_count: int
    normalized_pool_count: int
    market_filter_pass_count: int
    candidates: tuple[NormalizedToken, ...]
    rejected_counts: dict[str, int]
    provider_failure_count: int


def load_paper_config(config_path: Path | None = None) -> AppConfig:
    """Load configuration with all environment credentials excluded and paper mode forced."""
    path = config_path or Path(__file__).resolve().parents[1] / "config.yaml"
    config = load_config(path, env={"PAPER_TRADING": "true"})
    if not config.mode.paper_trading:
        raise RuntimeError("Refusing to start the scanner unless paper mode is enabled.")
    return config


def configure_paper_logging(config: AppConfig) -> None:
    log_level = logging.getLevelNamesMapping().get(config.runtime.log_level.upper())
    if log_level is None:
        raise ValueError(f"Invalid configured log level: {config.runtime.log_level}")
    logging.basicConfig(
        level=log_level,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )


class PaperScanner:
    """Read-only GeckoTerminal scanner; reports market-filter matches but never places orders."""

    def __init__(
        self,
        config: AppConfig,
        pool_source: PoolSource,
        clock: Clock | None = None,
    ) -> None:
        self.config = config
        self.pool_source = pool_source
        self.clock = clock or SystemClock()
        self.networks = tuple(dict.fromkeys(Network(name) for name in config.runtime.networks))
        if not self.networks:
            raise ValueError("At least one network must be configured for scanning.")

    async def scan_once(self) -> PaperScanReport:
        now = self.clock.now()
        fetched_pool_count = 0
        normalized_pool_count = 0
        market_filter_pass_count = 0
        provider_failure_count = 0
        rejected: Counter[str] = Counter()
        best_by_token: dict[tuple[Network, str], NormalizedToken] = {}

        for network in self.networks:
            page_count = self.config.ingestion.new_pools_pages.get(network.value)
            if page_count is None or page_count < 1:
                raise ValueError(
                    f"No positive GeckoTerminal page count configured for {network.value}."
                )

            for page in range(1, page_count + 1):
                try:
                    pool_records = await self.pool_source.get_pools(network, page)
                except (TransientError, PermanentError, MarketDataResponseError) as exc:
                    provider_failure_count += 1
                    logger.error(
                        "GeckoTerminal request failed for network=%s page=%s: %s",
                        network.value,
                        page,
                        exc,
                    )
                    continue

                fetched_pool_count += len(pool_records)
                for pool_record in pool_records:
                    raw_pool = RawPool(
                        network=network,
                        source="geckoterminal",
                        retrieval_ts=now,
                        raw_payload={"data": pool_record},
                    )
                    try:
                        token = NormalizedToken.from_raw(raw_pool, now)
                    except NormalizationError as exc:
                        rejected[f"normalization:{exc.reason.value}"] += 1
                        continue
                    except ValidationError:
                        rejected["invalid_schema"] += 1
                        continue

                    normalized_pool_count += 1
                    try:
                        address = normalize_address(token.network, token.address)
                        pool_address = normalize_address(token.network, token.pool_address)
                    except ValueError:
                        rejected["invalid_address"] += 1
                        continue

                    token = token.model_copy(
                        update={"address": address, "pool_address": pool_address}
                    )
                    result = arithmetic_check(token, self.config.filters)
                    if not result.passed:
                        reason = result.reason.value if result.reason is not None else "rejected"
                        rejected[reason] += 1
                        continue

                    market_filter_pass_count += 1
                    key = (network, address)
                    previous = best_by_token.get(key)
                    if (
                        previous is None
                        or token.liquidity_usd > previous.liquidity_usd
                        or (
                            token.liquidity_usd == previous.liquidity_usd
                            and token.pool_address < previous.pool_address
                        )
                    ):
                        best_by_token[key] = token

        candidates = sorted(
            best_by_token.values(),
            key=lambda token: (
                -(token.volume_5m_usd / token.liquidity_usd) if token.liquidity_usd > 0 else 0.0,
                -token.liquidity_usd,
                token.network.value,
                token.address,
            ),
        )[: self.config.runtime.max_candidates_per_cycle]

        return PaperScanReport(
            fetched_pool_count=fetched_pool_count,
            normalized_pool_count=normalized_pool_count,
            market_filter_pass_count=market_filter_pass_count,
            candidates=tuple(candidates),
            rejected_counts=dict(rejected),
            provider_failure_count=provider_failure_count,
        )

    async def run(self, *, once: bool = False) -> None:
        while True:
            cycle_started = self.clock.monotonic()
            try:
                async with asyncio.timeout(self.config.runtime.cycle_timeout_seconds):
                    report = await self.scan_once()
            except TimeoutError:
                logger.error(
                    "Paper scan cycle exceeded its %s-second deadline.",
                    self.config.runtime.cycle_timeout_seconds,
                )
                if once:
                    raise
            else:
                rejected = ", ".join(
                    f"{reason}={count}" for reason, count in sorted(report.rejected_counts.items())
                )
                logger.info(
                    "Paper scan complete: fetched=%d normalized=%d market_filter_pass=%d "
                    "reported=%d provider_failures=%d rejected={%s}",
                    report.fetched_pool_count,
                    report.normalized_pool_count,
                    report.market_filter_pass_count,
                    len(report.candidates),
                    report.provider_failure_count,
                    rejected,
                )
                for token in report.candidates:
                    logger.info(
                        "Market-filter match only (not a safety review or trade signal): "
                        "network=%s ticker=%s address=%s liquidity_usd=%.2f "
                        "volume_24h_usd=%.2f price_usd=%.12g",
                        token.network.value,
                        token.ticker,
                        token.address,
                        token.liquidity_usd,
                        token.volume_24h_usd,
                        token.price_usd,
                    )

            if once:
                return

            remaining = self.config.runtime.scan_interval_seconds - (
                self.clock.monotonic() - cycle_started
            )
            await self.clock.sleep(max(0.0, remaining))


def create_paper_scanner(config: AppConfig, http_client: SharedHttpClient) -> PaperScanner:
    pool_source = GeckoTerminalClient(
        http_client,
        base_url=config.ingestion.geckoterminal_base_url,
        user_agent=config.http.user_agent,
    )
    return PaperScanner(config, pool_source)


async def run_paper_scanner(*, once: bool = False) -> None:
    config = load_paper_config()
    configure_paper_logging(config)

    http_client = SharedHttpClient.from_config(config)
    await http_client.start()
    try:
        scanner = create_paper_scanner(config, http_client)
        logger.info(
            "Starting read-only paper scanner for %s; no wallet credentials, order signing, "
            "or transaction broadcasting are used.",
            ", ".join(network.value for network in scanner.networks),
        )
        logger.info(
            "This scanner applies market-data filters only; it does not run contract-security, "
            "social, or LLM review."
        )
        await scanner.run(once=once)
    finally:
        await http_client.close()
