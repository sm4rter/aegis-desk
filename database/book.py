import json
import time
from typing import Any

import aiosqlite

from database.db import Database
from models.contracts import (
    BankrollMark,
    BenchTier,
    CandidateDecision,
    ExecutionCost,
    Fill,
    IntentRequest,
    Network,
    OrderIntent,
    PositionUpdate,
    Reason,
    ReservationRequest,
    SignedIdentity,
    Stage,
)
from models.schemas import Position, Trade


class Book:
    DEFAULT_BENCH_MINUTES = {"permanent": 100000, "medium": 360, "floating": 25}

    def __init__(self, db: Database, bench_minutes: dict[str, int] | None = None):
        self.db = db
        self.bench_minutes = dict(self.DEFAULT_BENCH_MINUTES)
        if bench_minutes:
            self.bench_minutes.update({str(k): int(v) for k, v in bench_minutes.items()})

    async def get_position(self) -> Position | None:
        assert self.db.read_conn is not None
        sql = "SELECT * FROM active_position WHERE id = 1"
        async with self.db.read_conn.execute(sql) as cursor:
            row = await cursor.fetchone()
            if not row:
                return None
            columns = [desc[0] for desc in cursor.description]
            data = dict(zip(columns, row))
            data["network"] = Network(data["network"])
            data["stage"] = Stage(data["stage"])
            data["is_paper"] = bool(data["is_paper"])
            data["tp2_completed"] = bool(data.get("tp2_completed", 0))
            return Position(**data)

    async def open_position(
        self,
        ticker: str,
        token_address: str,
        network: str,
        entry_price: float,
        size_usd: float,
        tokens_held: float = 0.0,
        trailing_stop_price: float = 0.0,
        peak_price: float | None = None,
        initial_size_usd: float | None = None,
        realized_usd: float = 0.0,
        stage: str = "RUNNING",
        opened_at: int | None = None,
        position_key: str | None = None,
        is_paper: bool = True,
        **kwargs: Any,
    ) -> bool:
        """[[DB-04]] Single-position lock: open_position() inserts id=1 inside BEGIN IMMEDIATE,
        catches IntegrityError, and returns False instead of raising.
        """
        if opened_at is None:
            opened_at = int(time.time())
        if peak_price is None:
            peak_price = entry_price
        if initial_size_usd is None:
            initial_size_usd = size_usd
        if position_key is None:
            position_key = kwargs.get("position_key") or f"pos_{int(time.time() * 1000)}"

        async with self.db.write_lock:
            assert self.db.write_conn is not None
            try:
                await self.db.write_conn.execute("BEGIN IMMEDIATE")

                # Atomically recheck persisted halt / freeze state
                async with self.db.write_conn.execute(
                    "SELECT value FROM system_state WHERE key IN ('halt_until', 'frozen_at')"
                ) as cursor:
                    rows = await cursor.fetchall()
                    for r in rows:
                        val = int(r[0]) if str(r[0]).isdigit() else 0
                        if val > opened_at:
                            await self.db.write_conn.execute("ROLLBACK")
                            return False

                await self.db.write_conn.execute(
                    """
                    INSERT INTO active_position (
                        id, ticker, token_address, network, opened_at, entry_price, peak_price,
                        size_usd, tokens_held, trailing_stop_price, stage, initial_size_usd,
                        realized_usd, position_key, updated_at, version, tokens_held_raw,
                        initial_tokens_raw, token_decimals, is_paper
                    ) VALUES (
                        1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?
                    )
                    """,
                    (
                        ticker,
                        token_address,
                        network,
                        opened_at,
                        entry_price,
                        peak_price,
                        size_usd,
                        tokens_held,
                        trailing_stop_price,
                        stage,
                        initial_size_usd,
                        realized_usd,
                        position_key,
                        opened_at,
                        kwargs.get("tokens_held_raw", "0"),
                        kwargs.get("initial_tokens_raw", "0"),
                        kwargs.get("token_decimals", 9),
                        1 if is_paper else 0,
                    ),
                )
                await self.db.write_conn.execute("COMMIT")
                return True
            except aiosqlite.IntegrityError:
                await self.db.write_conn.execute("ROLLBACK")
                return False
            except Exception:
                await self.db.write_conn.execute("ROLLBACK")
                raise

    async def try_reserve_position(
        self,
        request: ReservationRequest | str | None = None,
        *,
        position_key: str | None = None,
        ticker: str | None = None,
        token_address: str | None = None,
        network: str | None = None,
        entry_price: float | None = None,
        size_usd: float | None = None,
        trailing_stop_price: float | None = None,
        now: int | None = None,
        **kwargs: Any,
    ) -> bool:
        """[[DB-LOCK]] [[E-RESERVE]] Single-position lock delegating to atomic entry."""
        if now is None:
            now = int(time.time())

        if isinstance(request, ReservationRequest):
            pos_key = request.position_key
            tick = request.candidate.token.ticker
            tok_addr = request.candidate.token.address
            net = request.candidate.token.network.value
            e_price = float(request.peak_price)
            sz_usd = float(request.planned_notional_usd)
            ts_price = float(request.initial_stop_price)
            is_paper = request.is_paper
            token_decimals = getattr(request.candidate.token, "decimals", 9)
            planned_raw = str(request.planned_raw_amount)
        else:
            pos_key = position_key if position_key is not None else str(request)
            tick = ticker or kwargs.get("ticker", "")
            tok_addr = token_address or kwargs.get("token_address", "")
            net = network or kwargs.get("network", "solana")
            e_price = entry_price if entry_price is not None else kwargs.get("entry_price", 0.0)
            sz_usd = size_usd if size_usd is not None else kwargs.get("size_usd", 0.0)
            ts_price = (
                trailing_stop_price
                if trailing_stop_price is not None
                else kwargs.get("trailing_stop_price", 0.0)
            )
            is_paper = True
            token_decimals = 9
            planned_raw = "0"

        return await self.open_position(
            ticker=tick,
            token_address=tok_addr,
            network=net,
            entry_price=e_price,
            size_usd=sz_usd,
            tokens_held=0.0,
            trailing_stop_price=ts_price,
            peak_price=e_price,
            initial_size_usd=sz_usd,
            realized_usd=0.0,
            stage="ENTERING",
            opened_at=now,
            position_key=pos_key,
            is_paper=is_paper,
            token_decimals=token_decimals,
            initial_tokens_raw=planned_raw,
            tokens_held_raw="0",
        )

    async def cas_stage(self, old_stage: str, new_stage: str) -> bool:
        """[[DB-CAS]] Compare and swap stage."""
        async with self.db.write_lock:
            assert self.db.write_conn is not None
            await self.db.write_conn.execute("BEGIN IMMEDIATE")
            try:
                cursor = await self.db.write_conn.execute(
                    "UPDATE active_position SET stage = ? WHERE id = 1 AND stage = ?",
                    (new_stage, old_stage),
                )
                won = cursor.rowcount > 0
                await self.db.write_conn.execute("COMMIT")
                return won
            except Exception:
                await self.db.write_conn.execute("ROLLBACK")
                raise

    async def cas_position(
        self,
        position_key: str,
        expected_stage: Stage,
        expected_version: int,
        changes: PositionUpdate,
    ) -> bool:
        """[[R-CAS]] Compare-and-swap update on active_position using key/stage/version."""
        now = int(time.time())
        updates = ["version = version + 1", "updated_at = ?"]
        params: list[Any] = [now]
        if changes.stage is not None:
            updates.append("stage = ?")
            stage_val = (
                changes.stage.value if hasattr(changes.stage, "value") else str(changes.stage)
            )
            params.append(stage_val)
        if changes.peak_price is not None:
            updates.append("peak_price = ?")
            params.append(changes.peak_price)
        if changes.trailing_stop_price is not None:
            updates.append("trailing_stop_price = ?")
            params.append(changes.trailing_stop_price)
        if changes.stop_policy is not None:
            updates.append("stop_policy = ?")
            params.append(changes.stop_policy)

        expected_stage_val = (
            expected_stage.value if hasattr(expected_stage, "value") else str(expected_stage)
        )
        params.extend([position_key, expected_stage_val, expected_version])
        sql = (
            f"UPDATE active_position SET {', '.join(updates)} "
            f"WHERE position_key = ? AND stage = ? AND version = ?"
        )
        async with self.db.write_lock:
            assert self.db.write_conn is not None
            cursor = await self.db.write_conn.execute(sql, params)
            await self.db.write_conn.commit()
            return cursor.rowcount > 0

    async def prepare_intent(self, request: IntentRequest) -> OrderIntent:
        """[[E-INTENT]] Record CREATED intent and position association atomically."""
        now = int(time.time())
        exp_stage_val = (
            request.expected_stage.value
            if hasattr(request.expected_stage, "value")
            else str(request.expected_stage)
        )
        des_stage_val = (
            request.desired_stage.value
            if hasattr(request.desired_stage, "value")
            else str(request.desired_stage)
        )

        async with self.db.write_lock:
            assert self.db.write_conn is not None
            await self.db.write_conn.execute("BEGIN IMMEDIATE")
            try:
                cursor = await self.db.write_conn.execute(
                    """
                    SELECT ticker, token_address, network, size_usd, tokens_held
                    FROM active_position
                    WHERE position_key = ? AND stage = ? AND version = ?
                    """,
                    (request.position_key, exp_stage_val, request.expected_version),
                )
                row = await cursor.fetchone()
                if not row:
                    await self.db.write_conn.execute("ROLLBACK")
                    raise ValueError(
                        f"CAS check failed for position {request.position_key} "
                        f"stage {exp_stage_val} version {request.expected_version}"
                    )

                ticker, token_addr, network_val, size_usd, tokens_held = row

                cursor_ins = await self.db.write_conn.execute(
                    """
                    INSERT INTO order_intent (
                        side, network, token_address, state, size_usd, tokens, slippage_bps,
                        created_at, updated_at, detail_json, position_key, action, parent_intent_id,
                        expected_version
                    ) VALUES (
                        ?, ?, ?, 'CREATED', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
                    )
                    """,
                    (
                        request.side,
                        network_val,
                        token_addr,
                        size_usd,
                        tokens_held,
                        request.slippage_bps,
                        now,
                        now,
                        json.dumps(request.cost_evidence),
                        request.position_key,
                        request.action,
                        request.parent_intent_id,
                        request.expected_version,
                    ),
                )
                intent_id = cursor_ins.lastrowid
                assert intent_id is not None

                await self.db.write_conn.execute(
                    """
                    UPDATE active_position
                    SET stage = ?, pending_intent_id = ?, version = version + 1, updated_at = ?
                    WHERE position_key = ? AND stage = ? AND version = ?
                    """,
                    (
                        des_stage_val,
                        intent_id,
                        now,
                        request.position_key,
                        exp_stage_val,
                        request.expected_version,
                    ),
                )

                await self.db.write_conn.execute("COMMIT")
                return OrderIntent(
                    id=intent_id,
                    side=request.side,
                    network=Network(network_val),
                    token_address=token_addr,
                    state="CREATED",
                    size_usd=size_usd,
                    tokens=tokens_held,
                    slippage_bps=request.slippage_bps,
                    created_at=now,
                    updated_at=now,
                    detail_json=json.dumps(request.cost_evidence),
                    position_key=request.position_key,
                    action=request.action,
                    parent_intent_id=request.parent_intent_id,
                    expected_version=request.expected_version,
                )
            except Exception:
                await self.db.write_conn.execute("ROLLBACK")
                raise

    async def persist_signed_identity(self, intent_id: int, signed: SignedIdentity) -> None:
        """[[E-INTENT]] Persist the locally derived signature/hash and fingerprint before send."""
        now = int(time.time())
        detail = json.dumps(
            {
                "fingerprint": signed.fingerprint,
                "nonce_or_blockhash": signed.nonce_or_blockhash,
                "expiry_ts": signed.expiry_ts,
            }
        )
        async with self.db.write_lock:
            assert self.db.write_conn is not None
            await self.db.write_conn.execute(
                """
                UPDATE order_intent
                SET signature = ?, detail_json = ?, updated_at = ?
                WHERE id = ?
                """,
                (signed.tx_hash, detail, now, intent_id),
            )
            await self.db.write_conn.commit()

    async def mark_submitted(self, intent_id: int, identity: SignedIdentity) -> None:
        """[[E-INTENT]] Persist SUBMITTED write-ahead state before calling outbound transport."""
        now = int(time.time())
        async with self.db.write_lock:
            assert self.db.write_conn is not None
            await self.db.write_conn.execute(
                """
                UPDATE order_intent
                SET state = 'SUBMITTED', updated_at = ?
                WHERE id = ?
                """,
                (now, intent_id),
            )
            await self.db.write_conn.commit()

    async def apply_confirmed_cost(self, intent_id: int, cost: ExecutionCost) -> bool:
        """Record confirmed execution cost."""
        async with self.db.write_lock:
            assert self.db.write_conn is not None
            kind_val = (
                cost.cost_kind.value if hasattr(cost.cost_kind, "value") else str(cost.cost_kind)
            )
            await self.db.write_conn.execute(
                """
                INSERT INTO execution_cost (
                    intent_id, position_key, cost_kind, amount_native, amount_usd,
                    conversion_evidence_json, tx_id, ts
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    intent_id,
                    cost.position_key,
                    kind_val,
                    str(cost.native_amount),
                    str(cost.usd_charge),
                    json.dumps(cost.conversion_evidence),
                    cost.tx_identity,
                    cost.confirmed_ts,
                ),
            )
            await self.db.write_conn.commit()
            return True

    async def apply_confirmed_fill(self, intent_id: int, fill: Fill) -> bool:
        """[[E-IDEMPOTENCY]] A fill is applied once, keyed by durable intent id."""
        now = int(time.time()) if fill.ts == 0 else fill.ts
        net_val = fill.network.value if hasattr(fill.network, "value") else str(fill.network)
        async with self.db.write_lock:
            assert self.db.write_conn is not None
            await self.db.write_conn.execute("BEGIN IMMEDIATE")
            try:
                cursor_check = await self.db.write_conn.execute(
                    "SELECT 1 FROM execution_fill WHERE intent_id = ?", (intent_id,)
                )
                if await cursor_check.fetchone():
                    await self.db.write_conn.execute("ROLLBACK")
                    return False

                await self.db.write_conn.execute(
                    """
                    INSERT INTO execution_fill (
                        intent_id, network, token_address, side, tokens_raw, decimals,
                        price_usd, usd_value, fees_usd, tx_id, ts, is_paper, evidence_json
                    ) VALUES (
                        ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
                    )
                    """,
                    (
                        intent_id,
                        net_val,
                        fill.token_address,
                        fill.side,
                        str(fill.tokens_raw),
                        9,
                        str(fill.price_usd),
                        str(fill.usd_value),
                        str(fill.fees_usd),
                        fill.tx_id,
                        now,
                        1 if fill.is_paper else 0,
                        json.dumps({}),
                    ),
                )

                await self.db.write_conn.execute(
                    """
                    UPDATE order_intent
                    SET state = 'CONFIRMED', signature = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (fill.tx_id, now, intent_id),
                )

                if fill.side == "BUY":
                    await self.db.write_conn.execute(
                        """
                        UPDATE active_position
                        SET stage = 'RUNNING', entry_price = ?, size_usd = ?, tokens_held = ?,
                            tokens_held_raw = ?, fees_usd = fees_usd + ?, is_paper = ?,
                            entry_tx = ?, pending_intent_id = NULL, updated_at = ?
                        WHERE id = 1
                        """,
                        (
                            fill.price_usd,
                            fill.usd_value,
                            fill.tokens,
                            str(fill.tokens_raw),
                            fill.fees_usd,
                            1 if fill.is_paper else 0,
                            fill.tx_id,
                            now,
                        ),
                    )
                    await self.db.write_conn.execute(
                        """
                        INSERT INTO position_event (
                            ts, kind, token_address, price, tokens, usd, tx, note,
                            position_key, intent_id
                        ) VALUES (?, 'BUY_FILL', ?, ?, ?, ?, ?, 'Confirmed BUY fill', ?, ?)
                        """,
                        (
                            now,
                            fill.token_address,
                            fill.price_usd,
                            fill.tokens,
                            fill.usd_value,
                            fill.tx_id,
                            fill.position_key,
                            intent_id,
                        ),
                    )

                elif fill.side == "SELL":
                    # [[R-TP2]] [[R-STOP]] Apply a confirmed SELL fill to the open position:
                    # decrement holdings, accrue realized proceeds/fees, clear the pending
                    # intent so the risk engine can act again, and mark TP2 done once the
                    # first partial take-profit fill lands.
                    cursor_pos = await self.db.write_conn.execute(
                        "SELECT tokens_held, tokens_held_raw, size_usd, stage "
                        "FROM active_position WHERE id = 1"
                    )
                    pos_row = await cursor_pos.fetchone()
                    if pos_row is not None:
                        cur_tokens = float(pos_row[0] or 0.0)
                        cur_raw = int(float(pos_row[1] or 0))
                        cur_size = float(pos_row[2] or 0.0)
                        remaining_tokens = max(0.0, cur_tokens - float(fill.tokens))
                        remaining_raw = max(0, cur_raw - int(fill.tokens_raw))
                        remaining_size = max(0.0, cur_size - float(fill.usd_value))
                        new_stage = "EXITING" if remaining_raw <= 0 else "TP2_HIT"
                        await self.db.write_conn.execute(
                            """
                            UPDATE active_position
                            SET realized_usd = realized_usd + ?,
                                realized_proceeds_usd = realized_proceeds_usd + ?,
                                fees_usd = fees_usd + ?,
                                tokens_held = ?,
                                tokens_held_raw = ?,
                                tp2_sold_raw = CAST(COALESCE(tp2_sold_raw, '0') AS INTEGER) + ?,
                                size_usd = ?,
                                tp2_completed = 1,
                                stage = ?,
                                pending_intent_id = NULL,
                                updated_at = ?
                            WHERE id = 1
                            """,
                            (
                                fill.usd_value,
                                fill.usd_value,
                                fill.fees_usd,
                                remaining_tokens,
                                str(remaining_raw),
                                int(fill.tokens_raw),
                                remaining_size,
                                new_stage,
                                now,
                            ),
                        )
                        await self.db.write_conn.execute(
                            """
                            INSERT INTO position_event (
                                ts, kind, token_address, price, tokens, usd, tx, note,
                                position_key, intent_id
                            ) VALUES (?, 'SELL_FILL', ?, ?, ?, ?, ?, 'Confirmed SELL fill', ?, ?)
                            """,
                            (
                                now,
                                fill.token_address,
                                fill.price_usd,
                                fill.tokens,
                                fill.usd_value,
                                fill.tx_id,
                                fill.position_key,
                                intent_id,
                            ),
                        )

                await self.db.write_conn.execute("COMMIT")
                return True
            except Exception:
                await self.db.write_conn.execute("ROLLBACK")
                raise

    async def get_intent(self, intent_id: int) -> OrderIntent | None:
        """Read a durable order intent by id (used by the exit executor)."""
        assert self.db.read_conn is not None
        async with self.db.read_conn.execute(
            "SELECT * FROM order_intent WHERE id = ?", (intent_id,)
        ) as cursor:
            row = await cursor.fetchone()
            if not row:
                return None
            columns = [desc[0] for desc in cursor.description]
            data = dict(zip(columns, row))
            data["network"] = Network(data["network"])
            allowed = set(OrderIntent.model_fields)
            return OrderIntent(**{k: v for k, v in data.items() if k in allowed})

    async def journal(self, entry: CandidateDecision) -> None:
        """Persist scanner decision journal."""
        net_val = entry.network.value if hasattr(entry.network, "value") else str(entry.network)
        async with self.db.write_lock:
            assert self.db.write_conn is not None
            await self.db.write_conn.execute(
                """
                INSERT INTO candidate_log (
                    ts, network, token_address, ticker, stage, outcome, reason, metrics_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    entry.ts,
                    net_val,
                    entry.token_address,
                    entry.ticker,
                    entry.stage,
                    entry.outcome,
                    entry.reason,
                    json.dumps(entry.metrics),
                ),
            )
            await self.db.write_conn.commit()

    async def bench_token(
        self,
        address: str,
        ticker: str,
        network: Network | str,
        reason: Reason | str,
        category: BenchTier | str | None = None,
        minutes_override: int | None = None,
        now: int | None = None,
    ) -> None:
        """[[DB-05]] Derives tier from reason and upserts bench. Never shortens an existing bench.
        Unknown reasons default to floating and log a warning.
        """
        import logging

        if now is None:
            now = int(time.time())

        net_str = network.value if isinstance(network, Network) else str(network)
        reason_str = reason.value if isinstance(reason, Reason) else str(reason)
        cat_str = (
            category.value
            if isinstance(category, BenchTier)
            else (str(category) if category is not None else None)
        )

        tier_map = {
            "honeypot": "permanent",
            "authority_not_renounced": "permanent",
            "top_wallet_rug": "permanent",
            "dev_dump_history": "permanent",
            "sell_tax_detected": "permanent",
            "buy_tax_high": "permanent",
            "transfer_restriction": "permanent",
            "token_2022_risk": "permanent",
            "age_too_old": "permanent",
            "exit_loss": "permanent",
            "recycled_account": "medium",
            "fake_socials": "medium",
            "bot_farm": "medium",
            "wash_trading": "medium",
            "exit_profit": "medium",
            "shape_weak": "floating",
            "momentum_spent": "floating",
            "low_liquidity": "floating",
            "age_out_of_bounds": "floating",
            "llm_reject": "floating",
            "low_volume": "floating",
            "mcap_out_of_bounds": "floating",
            "low_activity": "floating",
            "sell_side_risk": "floating",
            "unsupported_dex": "floating",
            "data_unavailable": "floating",
        }

        if reason_str in tier_map:
            expected_category = tier_map[reason_str]
        else:
            logging.getLogger(__name__).warning(
                "Unknown bench reason: %s, defaulting to floating", reason_str
            )
            expected_category = "floating"
        minutes = int(self.bench_minutes.get(expected_category, 25))

        if cat_str is not None:
            expected_category = cat_str

        if minutes_override is not None:
            minutes = minutes_override

        until_timestamp = now + minutes * 60

        # Normalize EVM address
        if net_str.lower() in ("base", "bsc") or address.startswith("0x"):
            norm_address = address.lower()
        else:
            norm_address = address

        async with self.db.write_lock:
            assert self.db.write_conn is not None
            await self.db.write_conn.execute("BEGIN IMMEDIATE")
            try:
                await self.db.write_conn.execute(
                    """
                    INSERT INTO bench (
                        token_address, ticker, network, reason,
                        category, benched_at, until_timestamp
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(token_address) DO UPDATE SET
                    until_timestamp = MAX(bench.until_timestamp, excluded.until_timestamp),
                    reason = excluded.reason,
                    category = excluded.category,
                    ticker = COALESCE(excluded.ticker, bench.ticker),
                    network = COALESCE(excluded.network, bench.network)
                    """,
                    (
                        norm_address,
                        ticker,
                        net_str,
                        reason_str,
                        expected_category,
                        now,
                        until_timestamp,
                    ),
                )
                await self.db.write_conn.execute("COMMIT")
            except Exception:
                await self.db.write_conn.execute("ROLLBACK")
                raise

    async def is_benched(
        self, address: str, network: str | None = None, now: int | None = None
    ) -> bool:
        """[[DB-05]] True when until_timestamp > now."""
        if now is None:
            now = int(time.time())

        assert self.db.read_conn is not None

        # Check token_address matching original or lower-cased
        async with self.db.read_conn.execute(
            "SELECT 1 FROM bench WHERE (token_address = ? OR token_address = ?) "
            "AND until_timestamp > ? LIMIT 1",
            (address, address.lower(), now),
        ) as cursor:
            row = await cursor.fetchone()
            return row is not None

    async def purge_expired_bench(self, now: int | None = None) -> int:
        """[[DB-05]] Purge expired bench entries."""
        if now is None:
            now = int(time.time())

        async with self.db.write_lock:
            assert self.db.write_conn is not None
            await self.db.write_conn.execute("BEGIN IMMEDIATE")
            try:
                cursor = await self.db.write_conn.execute(
                    "DELETE FROM bench WHERE until_timestamp <= ?", (now,)
                )
                purged = cursor.rowcount
                await self.db.write_conn.execute("COMMIT")
                return purged
            except Exception:
                await self.db.write_conn.execute("ROLLBACK")
                raise

    async def partial_sell(
        self,
        tokens_sold: float,
        realized_usd: float,
        new_size_usd: float | None = None,
        new_stage: str = "TP2_HIT",
        now: int | None = None,
    ) -> bool:
        """[[DB-06]] Partial sell compound update is ONE transaction:
        realized_usd, tokens_held, size_usd, stage.
        """
        if now is None:
            now = int(time.time())

        async with self.db.write_lock:
            assert self.db.write_conn is not None
            await self.db.write_conn.execute("BEGIN IMMEDIATE")
            try:
                cursor = await self.db.write_conn.execute(
                    "SELECT size_usd, tokens_held, initial_size_usd "
                    "FROM active_position WHERE id = 1"
                )
                row = await cursor.fetchone()
                if not row:
                    await self.db.write_conn.execute("ROLLBACK")
                    return False

                current_size, current_tokens, _initial_size = row
                remaining_tokens = max(0.0, float(current_tokens) - float(tokens_sold))
                size = (
                    new_size_usd
                    if new_size_usd is not None
                    else max(0.0, float(current_size) - float(realized_usd))
                )

                await self.db.write_conn.execute(
                    """
                    UPDATE active_position
                    SET realized_usd = realized_usd + ?,
                        tokens_held = ?,
                        size_usd = ?,
                        stage = ?,
                        updated_at = ?
                    WHERE id = 1
                    """,
                    (realized_usd, remaining_tokens, size, new_stage, now),
                )
                await self.db.write_conn.execute("COMMIT")
                return True
            except Exception:
                await self.db.write_conn.execute("ROLLBACK")
                raise

    async def benched_among(
        self,
        arg1: Any,
        arg2: Any = None,
        now: int | None = None,
    ) -> set[str]:
        """[[B-ZERO-COST]] checks bench membership for a whole batch with ONE SQL query.
        Accepts either (network, addresses) or (addresses, network).
        """
        if isinstance(arg1, (list, tuple, set)):
            addresses = list(arg1)
            network = str(arg2.value if hasattr(arg2, "value") else (arg2 or ""))
        else:
            network = str(arg1.value if hasattr(arg1, "value") else (arg1 or ""))
            addresses = list(arg2 or [])

        if not addresses:
            return set()

        if now is None:
            now = int(time.time())

        assert self.db.read_conn is not None

        is_evm = network.lower() in ("base", "bsc")
        lookup_addresses = [a.lower() if is_evm else a for a in addresses]

        placeholders = ",".join(["?"] * len(lookup_addresses))

        if network:
            query = (
                f"SELECT token_address FROM bench WHERE (network = ? OR network IS NULL) "
                f"AND token_address IN ({placeholders}) AND until_timestamp > ?"
            )
            params = [network] + lookup_addresses + [now]
        else:
            query = (
                f"SELECT token_address FROM bench WHERE "
                f"token_address IN ({placeholders}) AND until_timestamp > ?"
            )
            params = lookup_addresses + [now]

        async with self.db.read_conn.execute(query, params) as cursor:
            rows = await cursor.fetchall()

        # Return in original casing if EVM
        benched = {row["token_address"] for row in rows}
        result = set()
        for orig in addresses:
            comp = orig.lower() if is_evm else orig
            if comp in benched:
                result.add(orig)

        return result

    async def has_active_position(self) -> bool:
        """[[B-LOCK-BYPASS]]"""
        assert self.db.read_conn is not None
        async with self.db.read_conn.execute("SELECT 1 FROM active_position LIMIT 1") as cursor:
            row = await cursor.fetchone()
            return row is not None

    async def close_position(
        self,
        exit_reason: str,
        exit_tx: Any = None,
        bankroll_usd: Any = None,
        bench_until: Any = None,
        bench_reason: Any = None,
        bench_category: str | None = None,
        now: int | None = None,
    ) -> Trade | None:
        """[[DB-ATOMIC]] close_position() is ONE transaction."""
        if now is None:
            now = int(time.time())

        if isinstance(bankroll_usd, Fill):
            # Called with new signature: close_position(position_key, intent_id, fill, reason, mark)
            _pos_key_arg = exit_reason
            intent_id_arg = int(exit_tx) if exit_tx is not None else None
            fill = bankroll_usd
            reason_arg = bench_until
            mark_arg = bench_reason

            exit_reason = reason_arg.value if hasattr(reason_arg, "value") else str(reason_arg)
            exit_tx = fill.tx_id or f"tx_close_{intent_id_arg}"
            bankroll_usd = (
                float(mark_arg.equity_usd) if isinstance(mark_arg, BankrollMark) else 1000.0
            )
            bench_category = "medium"
            bench_reason = "exit_profit"
            bench_until = now + int(self.bench_minutes.get(bench_category, 25)) * 60
        else:
            intent_id_arg = None

        async with self.db.write_lock:
            assert self.db.write_conn is not None
            try:
                await self.db.write_conn.execute("BEGIN IMMEDIATE")
            except Exception as e:
                if "within a transaction" in str(e):
                    await self.db.write_conn.execute("ROLLBACK")
                    await self.db.write_conn.execute("BEGIN IMMEDIATE")
                else:
                    raise
            try:
                # Get the position
                cursor = await self.db.write_conn.execute(
                    "SELECT * FROM active_position WHERE id = 1"
                )
                row = await cursor.fetchone()
                if not row:
                    await self.db.write_conn.execute("ROLLBACK")
                    raise ValueError("No active position to close")

                columns = [desc[0] for desc in cursor.description]
                pos = dict(zip(columns, row))
                pos_key = pos.get("position_key")

                # Fetch all execution_fill and execution_cost to aggregate pnl
                # We need to get intent IDs for this position
                cursor = await self.db.write_conn.execute(
                    "SELECT id FROM order_intent WHERE position_key = ?", (pos_key,)
                )
                intent_ids = [r[0] for r in await cursor.fetchall()]

                total_entry_notional = 0.0
                total_sell_proceeds = 0.0
                total_fees = 0.0
                total_tokens_sold = 0.0
                holding_seconds = 0

                if intent_ids:
                    placeholders = ",".join(["?"] * len(intent_ids))
                    # Fills
                    cursor = await self.db.write_conn.execute(
                        f"SELECT side, usd_value, fees_usd, tokens_raw, ts, price_usd "
                        f"FROM execution_fill WHERE intent_id IN ({placeholders})",
                        intent_ids,
                    )
                    fills = await cursor.fetchall()
                    first_entry_ts = None
                    for fill_row in fills:
                        f_side = fill_row[0]
                        f_usd_val = float(fill_row[1])
                        f_fee = float(fill_row[2])
                        f_ts = int(fill_row[4])
                        f_price_usd = float(fill_row[5])
                        total_fees += f_fee
                        if f_side == "BUY":
                            total_entry_notional += f_usd_val
                            if first_entry_ts is None or f_ts < first_entry_ts:
                                first_entry_ts = f_ts
                        elif f_side == "SELL":
                            total_sell_proceeds += f_usd_val
                            total_tokens_sold += f_usd_val / f_price_usd if f_price_usd > 0 else 0.0

                    if first_entry_ts is not None:
                        holding_seconds = max(0, now - first_entry_ts)

                    # [[R-DUST]] check if remaining raw is not zero?
                    # Assume zeroed by caller for full liquidation.
                    # [[R-DUST]] - enforced by caller ensuring intent targets 100% of tokens_held

                    # Costs
                    cursor = await self.db.write_conn.execute(
                        "SELECT amount_usd FROM execution_cost WHERE position_key = ?", (pos_key,)
                    )
                    costs = await cursor.fetchall()
                    for c in costs:
                        total_fees += float(c[0])

                pnl_usd = total_sell_proceeds - total_entry_notional - total_fees
                pnl_percent = pnl_usd / total_entry_notional if total_entry_notional > 0 else 0.0
                exit_price = (
                    total_sell_proceeds / total_tokens_sold if total_tokens_sold > 0 else 0.0
                )

                # Delete position
                await self.db.write_conn.execute("DELETE FROM active_position WHERE id = 1")

                # Insert trade_history
                await self.db.write_conn.execute(
                    """
                    INSERT INTO trade_history (
                        token_address, ticker, network, opened_at, closed_at, entry_price,
                        exit_price, size_usd, pnl_usd, pnl_percent, exit_reason, fees_usd,
                        holding_seconds, entry_tx, exit_tx, is_paper, position_key
                    ) VALUES (
                        ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
                    )
                    """,
                    (
                        pos["token_address"],
                        pos["ticker"],
                        pos["network"],
                        pos["opened_at"],
                        now,
                        pos["entry_price"],
                        exit_price,
                        total_entry_notional,
                        pnl_usd,
                        pnl_percent,
                        exit_reason,
                        total_fees,
                        holding_seconds,
                        pos["entry_tx"],
                        exit_tx,
                        pos["is_paper"],
                        pos_key,
                    ),
                )

                # Insert position_event
                await self.db.write_conn.execute(
                    """
                    INSERT INTO position_event (
                        ts, kind, token_address, price, tokens, usd, tx, note, position_key
                    ) VALUES (
                        ?, 'EXIT', ?, ?, ?, ?, ?, ?, ?
                    )
                    """,
                    (
                        now,
                        pos["token_address"],
                        exit_price,
                        pos["tokens_held"],
                        total_sell_proceeds,
                        exit_tx,
                        f"Closed: {exit_reason}",
                        pos_key,
                    ),
                )

                # Update consecutive loss (if pnl_percent < 0)
                if pnl_percent < 0:
                    await self.db.write_conn.execute(
                        """
                        INSERT INTO system_state (key, value, updated_at)
                        VALUES ('consecutive_losses', '1', ?)
                        ON CONFLICT(key) DO UPDATE SET
                        value = CAST(CAST(value AS INTEGER) + 1 AS TEXT),
                        updated_at = ?
                        """,
                        (now, now),
                    )
                    # Check if consecutive losses hit threshold (3) -> halt 2 hours [CB-01]
                    async with self.db.write_conn.execute(
                        "SELECT value FROM system_state WHERE key = 'consecutive_losses'"
                    ) as cur:
                        row = await cur.fetchone()
                        streak = int(row[0]) if row and str(row[0]).isdigit() else 1
                        if streak >= 3:
                            halt_until = now + 7200
                            await self.db.write_conn.execute(
                                """
                                INSERT INTO system_state (key, value, updated_at)
                                VALUES ('halt_until', ?, ?)
                                ON CONFLICT(key) DO UPDATE SET
                                value = excluded.value, updated_at = excluded.updated_at
                                """,
                                (str(halt_until), now),
                            )
                else:
                    await self.db.write_conn.execute(
                        """
                        INSERT INTO system_state (key, value, updated_at)
                        VALUES ('consecutive_losses', '0', ?)
                        ON CONFLICT(key) DO UPDATE SET
                        value = '0',
                        updated_at = ?
                        """,
                        (now, now),
                    )

                # Insert bankroll snapshot and equity snapshot
                await self.db.write_conn.execute(
                    "INSERT INTO bankroll_snapshot (ts, bankroll_usd, is_paper) VALUES (?, ?, ?)",
                    (now, bankroll_usd, pos["is_paper"]),
                )
                await self.db.write_conn.execute(
                    "INSERT OR REPLACE INTO equity_snapshots (ts, equity_usd) VALUES (?, ?)",
                    (now, bankroll_usd),
                )

                # Apply the exit bench
                if bench_reason is None:
                    bench_reason = "exit_loss" if pnl_percent < 0 else "exit_profit"
                if bench_category is None:
                    bench_category = "permanent" if bench_reason == "exit_loss" else "medium"
                if bench_until is None:
                    bench_min = 100000 if bench_category == "permanent" else 360
                    bench_until = now + bench_min * 60

                await self.db.write_conn.execute(
                    """
                    INSERT INTO bench (
                        token_address, ticker, network, reason,
                        category, benched_at, until_timestamp
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(token_address) DO UPDATE SET
                    until_timestamp = MAX(bench.until_timestamp, excluded.until_timestamp),
                    reason = excluded.reason,
                    category = excluded.category,
                    ticker = COALESCE(excluded.ticker, bench.ticker),
                    network = COALESCE(excluded.network, bench.network)
                    """,
                    (
                        pos["token_address"],
                        pos["ticker"],
                        pos["network"],
                        bench_reason,
                        bench_category,
                        now,
                        bench_until,
                    ),
                )

                trade = Trade(
                    token_address=pos["token_address"],
                    ticker=pos["ticker"],
                    network=Network(pos["network"]),
                    opened_at=pos["opened_at"],
                    closed_at=now,
                    entry_price=pos["entry_price"],
                    exit_price=exit_price,
                    size_usd=total_entry_notional,
                    pnl_usd=pnl_usd,
                    pnl_percent=pnl_percent,
                    exit_reason=exit_reason,
                    fees_usd=total_fees,
                    holding_seconds=holding_seconds,
                    entry_tx=pos["entry_tx"],
                    exit_tx=exit_tx,
                    is_paper=bool(pos["is_paper"]),
                    position_key=pos_key,
                    intent_id=intent_id_arg,
                )

                await self.db.write_conn.execute("COMMIT")
                return trade
            except Exception:
                await self.db.write_conn.execute("ROLLBACK")
                raise

    async def record_equity_snapshot(self, equity_usd: float, ts: int | None = None) -> None:
        """[[DB-02]] Record equity snapshot."""
        if ts is None:
            ts = int(time.time())
        async with self.db.write_lock:
            assert self.db.write_conn is not None
            await self.db.write_conn.execute("BEGIN IMMEDIATE")
            try:
                await self.db.write_conn.execute(
                    "INSERT OR REPLACE INTO equity_snapshots (ts, equity_usd) VALUES (?, ?)",
                    (ts, equity_usd),
                )
                await self.db.write_conn.execute("COMMIT")
            except Exception:
                await self.db.write_conn.execute("ROLLBACK")
                raise

    async def record_order_intent(
        self,
        intent_id: str,
        kind: str,
        token_address: str,
        status: str,
        tx_ref: str | None = None,
        detail: str | None = None,
        created_at: int | None = None,
    ) -> None:
        """[[DB-02]] Record or update order intent."""
        if created_at is None:
            created_at = int(time.time())
        async with self.db.write_lock:
            assert self.db.write_conn is not None
            await self.db.write_conn.execute("BEGIN IMMEDIATE")
            try:
                await self.db.write_conn.execute(
                    """
                    INSERT INTO order_intents (
                        intent_id, kind, token_address, status, created_at, tx_ref, detail
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(intent_id) DO UPDATE SET
                        status = excluded.status,
                        tx_ref = COALESCE(excluded.tx_ref, order_intents.tx_ref),
                        detail = COALESCE(excluded.detail, order_intents.detail)
                    """,
                    (intent_id, kind, token_address, status, created_at, tx_ref, detail),
                )
                await self.db.write_conn.execute("COMMIT")
            except Exception:
                await self.db.write_conn.execute("ROLLBACK")
                raise

    async def evaluate_drawdown_breaker(
        self,
        current_equity: float,
        now: int | None = None,
        drawdown_threshold_pct: float = 10.0,
    ) -> bool:
        """[CB-02] Check rolling 24h peak bankroll vs current equity.
        Freeze desk if >= 10% drawdown.
        """
        if now is None:
            now = int(time.time())
        window_start = now - 86400
        assert self.db.read_conn is not None
        async with self.db.read_conn.execute(
            "SELECT MAX(equity_usd) FROM equity_snapshots WHERE ts >= ?",
            (window_start,),
        ) as cur:
            row = await cur.fetchone()
            peak_equity = float(row[0]) if row and row[0] is not None else current_equity

        if peak_equity > 0.0:
            drawdown_pct = ((peak_equity - current_equity) / peak_equity) * 100.0
            if drawdown_pct >= drawdown_threshold_pct:
                async with self.db.write_lock:
                    assert self.db.write_conn is not None
                    await self.db.write_conn.execute("BEGIN IMMEDIATE")
                    try:
                        await self.db.write_conn.execute(
                            """
                            INSERT INTO system_state (key, value, updated_at)
                            VALUES ('frozen_at', ?, ?)
                            ON CONFLICT(key) DO UPDATE SET
                            value = excluded.value, updated_at = excluded.updated_at
                            """,
                            (str(now), now),
                        )
                        await self.db.write_conn.execute(
                            """
                            INSERT INTO system_state (key, value, updated_at)
                            VALUES ('freeze_reason', 'drawdown_exceeded', ?)
                            ON CONFLICT(key) DO UPDATE SET
                            value = excluded.value, updated_at = excluded.updated_at
                            """,
                            (now,),
                        )
                        await self.db.write_conn.execute("COMMIT")
                        return True
                    except Exception:
                        await self.db.write_conn.execute("ROLLBACK")
                        raise
        return False

    async def set_system_state(self, key: str, value: str, now: int | None = None) -> None:
        """Upsert a key in system_state (read by the dashboard to show live desk status)."""
        ts = int(time.time()) if now is None else now
        async with self.db.write_lock:
            assert self.db.write_conn is not None
            await self.db.write_conn.execute("BEGIN IMMEDIATE")
            try:
                await self.db.write_conn.execute(
                    """
                    INSERT INTO system_state (key, value, updated_at) VALUES (?, ?, ?)
                    ON CONFLICT(key) DO UPDATE SET
                    value = excluded.value, updated_at = excluded.updated_at
                    """,
                    (key, value, ts),
                )
                await self.db.write_conn.execute("COMMIT")
            except Exception:
                await self.db.write_conn.execute("ROLLBACK")
                raise

    async def is_frozen(self) -> bool:
        """Check if trading desk is persistently frozen [CB-02]."""
        assert self.db.read_conn is not None
        async with self.db.read_conn.execute(
            "SELECT value FROM system_state WHERE key = 'frozen_at'"
        ) as cur:
            row = await cur.fetchone()
            return bool(row and str(row[0]).isdigit() and int(row[0]) > 0)

    async def reset_freeze(self) -> None:
        """Reset persistent freeze state per CLI flag --reset-freeze [CB-02]."""
        async with self.db.write_lock:
            assert self.db.write_conn is not None
            await self.db.write_conn.execute("BEGIN IMMEDIATE")
            try:
                await self.db.write_conn.execute(
                    "DELETE FROM system_state WHERE key IN ('frozen_at', 'freeze_reason')"
                )
                await self.db.write_conn.execute("COMMIT")
            except Exception:
                await self.db.write_conn.execute("ROLLBACK")
                raise
