import asyncio
from typing import Any, Sequence

import aiosqlite

SCHEMA_V1 = """
CREATE TABLE IF NOT EXISTS active_position (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    ticker TEXT NOT NULL,
    token_address TEXT NOT NULL UNIQUE,
    network TEXT NOT NULL,
    opened_at INTEGER NOT NULL,
    entry_price REAL NOT NULL,
    peak_price REAL NOT NULL,
    size_usd REAL NOT NULL,
    tokens_held REAL NOT NULL,
    trailing_stop_price REAL NOT NULL,
    stage TEXT NOT NULL DEFAULT 'RUNNING'
        CHECK (stage IN ('ENTERING','RUNNING','TP1_HIT','TP2_HIT','EXITING')),
    initial_tokens REAL NOT NULL DEFAULT 0,
    realized_proceeds_usd REAL NOT NULL DEFAULT 0,
    fees_usd REAL NOT NULL DEFAULT 0,
    entry_liquidity_usd REAL NOT NULL DEFAULT 0,
    entry_tx TEXT,
    is_paper INTEGER NOT NULL DEFAULT 1 CHECK (is_paper IN (0,1)),
    updated_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS bench (
    network TEXT NOT NULL,
    token_address TEXT NOT NULL,
    ticker TEXT,
    reason TEXT NOT NULL,
    category TEXT NOT NULL CHECK (category IN ('permanent','medium','floating')),
    benched_at INTEGER NOT NULL,
    until_timestamp INTEGER NOT NULL,
    PRIMARY KEY (network, token_address)
);
CREATE INDEX IF NOT EXISTS idx_bench_lookup ON bench (network, token_address, until_timestamp);

CREATE TABLE IF NOT EXISTS trade_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    token_address TEXT NOT NULL,
    ticker TEXT NOT NULL,
    network TEXT NOT NULL,
    opened_at INTEGER NOT NULL,
    closed_at INTEGER NOT NULL,
    entry_price REAL NOT NULL,
    exit_price REAL NOT NULL,
    size_usd REAL NOT NULL,
    pnl_usd REAL NOT NULL,
    pnl_percent REAL NOT NULL,
    exit_reason TEXT NOT NULL,
    fees_usd REAL NOT NULL DEFAULT 0,
    holding_seconds INTEGER NOT NULL DEFAULT 0,
    entry_tx TEXT,
    exit_tx TEXT,
    is_paper INTEGER NOT NULL DEFAULT 1 CHECK (is_paper IN (0,1))
);
CREATE INDEX IF NOT EXISTS idx_trade_closed ON trade_history (closed_at);

CREATE TABLE IF NOT EXISTS position_event (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts INTEGER NOT NULL,
    kind TEXT NOT NULL,
    token_address TEXT NOT NULL,
    price REAL,
    tokens REAL,
    usd REAL,
    tx TEXT,
    note TEXT
);

CREATE TABLE IF NOT EXISTS order_intent (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    side TEXT NOT NULL CHECK (side IN ('BUY','SELL')),
    network TEXT NOT NULL,
    token_address TEXT NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('CREATED','SUBMITTED','CONFIRMED','FAILED','ABANDONED')),
    signature TEXT,
    size_usd REAL,
    tokens REAL,
    slippage_bps INTEGER,
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL,
    detail_json TEXT
);

CREATE TABLE IF NOT EXISTS system_state (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS bankroll_snapshot (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts INTEGER NOT NULL,
    bankroll_usd REAL NOT NULL,
    is_paper INTEGER NOT NULL CHECK (is_paper IN (0,1))
);
CREATE INDEX IF NOT EXISTS idx_bankroll_ts ON bankroll_snapshot (ts);

CREATE TABLE IF NOT EXISTS candidate_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts INTEGER NOT NULL,
    network TEXT NOT NULL,
    token_address TEXT NOT NULL,
    ticker TEXT,
    stage TEXT NOT NULL,
    outcome TEXT NOT NULL,
    reason TEXT,
    metrics_json TEXT
);
"""

SCHEMA_V2 = """
ALTER TABLE active_position ADD COLUMN position_key TEXT;
ALTER TABLE active_position ADD COLUMN version INTEGER;
ALTER TABLE active_position ADD COLUMN tokens_held_raw TEXT;
ALTER TABLE active_position ADD COLUMN initial_tokens_raw TEXT;
ALTER TABLE active_position ADD COLUMN token_decimals INTEGER;
ALTER TABLE active_position ADD COLUMN tp2_completed INTEGER;
ALTER TABLE active_position ADD COLUMN tp2_target_raw TEXT;
ALTER TABLE active_position ADD COLUMN tp2_sold_raw TEXT;
ALTER TABLE active_position ADD COLUMN pending_intent_id INTEGER;
ALTER TABLE active_position ADD COLUMN stop_policy TEXT;

CREATE UNIQUE INDEX IF NOT EXISTS idx_active_position_key ON active_position (position_key);

ALTER TABLE order_intent ADD COLUMN position_key TEXT;
ALTER TABLE order_intent ADD COLUMN action TEXT;
ALTER TABLE order_intent ADD COLUMN parent_intent_id INTEGER;
ALTER TABLE order_intent ADD COLUMN expected_version INTEGER;

ALTER TABLE trade_history ADD COLUMN position_key TEXT;
ALTER TABLE trade_history ADD COLUMN intent_id INTEGER;

ALTER TABLE position_event ADD COLUMN position_key TEXT;
ALTER TABLE position_event ADD COLUMN intent_id INTEGER;

CREATE TABLE IF NOT EXISTS execution_fill (
    intent_id INTEGER PRIMARY KEY REFERENCES order_intent(id),
    network TEXT NOT NULL,
    token_address TEXT NOT NULL,
    side TEXT NOT NULL,
    tokens_raw TEXT NOT NULL,
    decimals INTEGER NOT NULL,
    price_usd TEXT NOT NULL,
    usd_value TEXT NOT NULL,
    fees_usd TEXT NOT NULL,
    tx_id TEXT,
    ts INTEGER NOT NULL,
    is_paper INTEGER NOT NULL CHECK (is_paper IN (0,1)),
    evidence_json TEXT
);

CREATE TABLE IF NOT EXISTS execution_cost (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    intent_id INTEGER NOT NULL REFERENCES order_intent(id),
    position_key TEXT NOT NULL,
    cost_kind TEXT NOT NULL,
    amount_native TEXT NOT NULL,
    amount_usd TEXT NOT NULL,
    conversion_evidence_json TEXT,
    tx_id TEXT,
    ts INTEGER NOT NULL
);
"""

SCHEMA_V3 = """
CREATE TABLE IF NOT EXISTS equity_snapshots (
    ts INTEGER PRIMARY KEY,
    equity_usd REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS order_intents (
    intent_id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    token_address TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    tx_ref TEXT,
    detail TEXT
);
"""


class Database:
    def __init__(self, db_path: str, busy_timeout_ms: int = 5000) -> None:
        self.db_path = db_path
        self.busy_timeout_ms = busy_timeout_ms
        self.write_lock = asyncio.Lock()
        self.write_conn: aiosqlite.Connection | None = None
        self.read_conn: aiosqlite.Connection | None = None

    async def _set_pragmas(self, conn: aiosqlite.Connection) -> None:
        await conn.execute("PRAGMA journal_mode=WAL")
        await conn.execute("PRAGMA synchronous=NORMAL")
        await conn.execute("PRAGMA foreign_keys=ON")
        await conn.execute(f"PRAGMA busy_timeout={int(self.busy_timeout_ms)}")
        await conn.commit()

    async def init(self) -> None:
        if not self.write_conn:
            self.write_conn = await aiosqlite.connect(self.db_path, isolation_level=None)
            await self._set_pragmas(self.write_conn)

        if not self.read_conn:
            self.read_conn = await aiosqlite.connect(self.db_path)
            self.read_conn.row_factory = aiosqlite.Row
            await self._set_pragmas(self.read_conn)

        async with self.write_lock:
            # Check version
            async with self.write_conn.execute("PRAGMA user_version") as cursor:
                row = await cursor.fetchone()
                version = row[0] if row else 0

            if version < 1:
                try:
                    if self.write_conn:
                        await self.write_conn.executescript(SCHEMA_V1)
                        await self.write_conn.execute("PRAGMA user_version = 1")
                    version = 1
                except Exception:
                    raise

            if version < 2:
                try:
                    if self.write_conn:
                        await self.write_conn.executescript(SCHEMA_V2)
                        await self.write_conn.execute("PRAGMA user_version = 2")
                    version = 2
                except Exception:
                    raise

            if version < 3:
                try:
                    if self.write_conn:
                        # 1. Add additive columns to active_position if missing
                        async with self.write_conn.execute(
                            "PRAGMA table_info(active_position)"
                        ) as cursor:
                            cols = {row[1] for row in await cursor.fetchall()}
                        if "initial_size_usd" not in cols:
                            await self.write_conn.execute(
                                "ALTER TABLE active_position ADD COLUMN "
                                "initial_size_usd REAL NOT NULL DEFAULT 0.0"
                            )
                        if "realized_usd" not in cols:
                            await self.write_conn.execute(
                                "ALTER TABLE active_position ADD COLUMN "
                                "realized_usd REAL NOT NULL DEFAULT 0.0"
                            )
                        # Backfill if active_position had rows
                        await self.write_conn.execute(
                            "UPDATE active_position SET initial_size_usd = size_usd "
                            "WHERE initial_size_usd = 0.0 AND size_usd > 0.0"
                        )

                        # 2. Additive tables: equity_snapshots and order_intents
                        await self.write_conn.executescript(SCHEMA_V3)
                        # Backfill equity_snapshots from bankroll_snapshot if present
                        await self.write_conn.execute(
                            "INSERT OR IGNORE INTO equity_snapshots (ts, equity_usd) "
                            "SELECT ts, bankroll_usd FROM bankroll_snapshot"
                        )

                        # 3. Check bench primary key: migrate to token_address PRIMARY KEY if needed
                        async with self.write_conn.execute("PRAGMA table_info(bench)") as cursor:
                            bench_cols = await cursor.fetchall()
                            pk_cols = [r[1] for r in bench_cols if r[5] > 0]
                        if pk_cols != ["token_address"]:
                            await self.write_conn.executescript("""
                                CREATE TABLE IF NOT EXISTS bench_v3 (
                                    token_address TEXT PRIMARY KEY,
                                    ticker TEXT,
                                    network TEXT,
                                    reason TEXT NOT NULL,
                                    category TEXT,
                                    benched_at INTEGER NOT NULL,
                                    until_timestamp INTEGER NOT NULL
                                );
                                INSERT OR REPLACE INTO bench_v3 (
                                    token_address, ticker, network, reason,
                                    category, benched_at, until_timestamp
                                )
                                SELECT
                                    token_address, ticker, network, reason,
                                    category, benched_at, MAX(until_timestamp)
                                FROM bench GROUP BY token_address;
                                DROP TABLE bench;
                                ALTER TABLE bench_v3 RENAME TO bench;
                                CREATE INDEX IF NOT EXISTS idx_bench_lookup
                                ON bench (token_address, until_timestamp);
                            """)

                        await self.write_conn.execute("PRAGMA user_version = 3")
                    version = 3
                except Exception:
                    raise

            if version > 3:
                raise ValueError(f"Unknown newer database schema version: {version}")

    async def integrity_check(self) -> bool:
        """[[DB-01]] PRAGMA integrity_check must return ok."""
        assert self.read_conn is not None
        async with self.read_conn.execute("PRAGMA integrity_check") as cursor:
            row = await cursor.fetchone()
            return row is not None and row[0] == "ok"

    async def fetch_one(self, sql: str, params: Sequence[Any] = ()) -> aiosqlite.Row | None:
        assert self.read_conn is not None
        async with self.read_conn.execute(sql, params) as cursor:
            return await cursor.fetchone()

    async def fetch_all(self, sql: str, params: Sequence[Any] = ()) -> list[aiosqlite.Row]:
        assert self.read_conn is not None
        async with self.read_conn.execute(sql, params) as cursor:
            rows = await cursor.fetchall()
            return list(rows)

    async def close(self) -> None:
        if self.write_conn:
            await self.write_conn.close()
            self.write_conn = None
        if self.read_conn:
            await self.read_conn.close()
            self.read_conn = None
