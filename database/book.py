import asyncio
import time
import aiosqlite
from database.db import Database

class Book:
    def __init__(self, db: Database):
        self.db = db

    async def try_reserve_position(
        self,
        position_key: str,
        ticker: str,
        token_address: str,
        network: str,
        entry_price: float,
        size_usd: float,
        trailing_stop_price: float,
        now: int | None = None
    ) -> bool:
        """[[DB-LOCK]] Single-position lock."""
        if now is None:
            now = int(time.time())
        
        async with self.db.write_lock:
            assert self.db.write_conn is not None
            try:
                await self.db.write_conn.execute("BEGIN IMMEDIATE")
                await self.db.write_conn.execute(
                    '''
                    INSERT INTO active_position (
                        id, ticker, token_address, network, opened_at, entry_price, peak_price,
                        size_usd, tokens_held, trailing_stop_price, stage, position_key, updated_at
                    ) VALUES (
                        1, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'ENTERING', ?, ?
                    )
                    ''',
                    (ticker, token_address, network, now, entry_price, entry_price, size_usd, 0.0, trailing_stop_price, position_key, now)
                )
                await self.db.write_conn.execute("COMMIT")
                return True
            except aiosqlite.IntegrityError:
                await self.db.write_conn.execute("ROLLBACK")
                return False
            except Exception:
                await self.db.write_conn.execute("ROLLBACK")
                raise

    async def cas_stage(self, old_stage: str, new_stage: str) -> bool:
        """[[DB-CAS]] Compare and swap stage."""
        async with self.db.write_lock:
            assert self.db.write_conn is not None
            await self.db.write_conn.execute("BEGIN IMMEDIATE")
            try:
                cursor = await self.db.write_conn.execute(
                    "UPDATE active_position SET stage = ? WHERE id = 1 AND stage = ?",
                    (new_stage, old_stage)
                )
                won = cursor.rowcount > 0
                await self.db.write_conn.execute("COMMIT")
                return won
            except Exception:
                await self.db.write_conn.execute("ROLLBACK")
                raise


    async def bench_token(self, address: str, ticker: str, network: str, reason: str, category: str | None = None, now: int | None = None) -> None:
        """[[B-REASONS]] Derives tier from reason and upserts bench."""
        if now is None:
            now = int(time.time())
            
        reasons_map = {
            'honeypot': ('permanent', 100000),
            'authority_not_renounced': ('permanent', 100000),
            'top_wallet_rug': ('permanent', 100000),
            'dev_dump_history': ('permanent', 100000),
            'sell_tax_detected': ('permanent', 100000),
            'buy_tax_high': ('permanent', 100000),
            'transfer_restriction': ('permanent', 100000),
            'token_2022_risk': ('permanent', 100000),
            'age_too_old': ('permanent', 100000),
            'exit_loss': ('permanent', 100000),
            
            'recycled_account': ('medium', 360),
            'fake_socials': ('medium', 360),
            'bot_farm': ('medium', 360),
            'wash_trading': ('medium', 360),
            'sell_side_risk': ('medium', 360),
            'unsupported_dex': ('medium', 360),
            'exit_profit': ('medium', 360),
            
            'shape_weak': ('floating', 25),
            'momentum_spent': ('floating', 25),
            'low_liquidity': ('floating', 25),
            'age_out_of_bounds': ('floating', 25),
            'llm_reject': ('floating', 25),
            'low_volume': ('floating', 25),
            'mcap_out_of_bounds': ('floating', 25),
            'low_activity': ('floating', 25),
            'data_unavailable': ('floating', 25),
        }
        
        if reason not in reasons_map:
            raise ValueError(f"Unknown reason: {reason}")
            
        expected_category, minutes = reasons_map[reason]
        if category is not None and category != expected_category:
            raise ValueError(f"Category {category} disagrees with reason {reason} (expected {expected_category})")
            
        until_timestamp = now + minutes * 60
        
        # Normalize EVM address
        if network.lower() in ('base', 'bsc'):
            address = address.lower()
            
        async with self.db.write_lock:
            assert self.db.write_conn is not None
            await self.db.write_conn.execute("BEGIN IMMEDIATE")
            try:
                await self.db.write_conn.execute(
                    """
                    INSERT INTO bench (network, token_address, ticker, reason, category, benched_at, until_timestamp)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(network, token_address) DO UPDATE SET
                    until_timestamp = MAX(until_timestamp, excluded.until_timestamp),
                    reason = excluded.reason,
                    category = excluded.category
                    """,
                    (network, address, ticker, reason, expected_category, now, until_timestamp)
                )
                await self.db.write_conn.execute("COMMIT")
            except Exception:
                await self.db.write_conn.execute("ROLLBACK")
                raise

    async def is_benched(self, address: str, network: str | None = None, now: int | None = None) -> bool:
        """[[B-KEY]] checks bench status."""
        if now is None:
            now = int(time.time())
            
        assert self.db.read_conn is not None
        
        if network is None:
            # Check all networks
            # Normalize address for EVM networks, but since we don't know the network, we might need to check both lower and original.
            # But the spec says "EVM addresses are matched case-insensitively (stored lowercase); Solana addresses are case-sensitive."
            # We'll just check original and lowercase.
            async with self.db.read_conn.execute(
                "SELECT 1 FROM bench WHERE (token_address = ? OR token_address = ?) AND until_timestamp > ? LIMIT 1",
                (address, address.lower(), now)
            ) as cursor:
                row = await cursor.fetchone()
                return row is not None
        else:
            if network.lower() in ('base', 'bsc'):
                address = address.lower()
            async with self.db.read_conn.execute(
                "SELECT 1 FROM bench WHERE network = ? AND token_address = ? AND until_timestamp > ? LIMIT 1",
                (network, address, now)
            ) as cursor:
                row = await cursor.fetchone()
                return row is not None

    async def benched_among(self, addresses: list[str], network: str, now: int | None = None) -> set[str]:
        """[[B-ZERO-COST]] checks bench membership for a whole batch with ONE SQL query."""
        if not addresses:
            return set()
            
        if now is None:
            now = int(time.time())
            
        assert self.db.read_conn is not None
        
        is_evm = network.lower() in ('base', 'bsc')
        lookup_addresses = [a.lower() if is_evm else a for a in addresses]
        
        placeholders = ','.join(['?'] * len(lookup_addresses))
        
        query = f"SELECT token_address FROM bench WHERE network = ? AND token_address IN ({placeholders}) AND until_timestamp > ?"
        
        async with self.db.read_conn.execute(query, [network] + lookup_addresses + [now]) as cursor:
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
        exit_price: float,
        pnl_usd: float,
        pnl_percent: float,
        exit_reason: str,
        fees_usd: float,
        holding_seconds: int,
        exit_tx: str,
        bankroll_usd: float,
        bench_until: int,
        bench_reason: str,
        bench_category: str,
        now: int | None = None
    ) -> None:
        """[[DB-ATOMIC]] close_position() is ONE transaction."""
        if now is None:
            now = int(time.time())
            
        async with self.db.write_lock:
            assert self.db.write_conn is not None
            await self.db.write_conn.execute("BEGIN IMMEDIATE")
            try:
                # Get the position
                cursor = await self.db.write_conn.execute("SELECT * FROM active_position WHERE id = 1")
                row = await cursor.fetchone()
                if not row:
                    await self.db.write_conn.execute("ROLLBACK")
                    raise ValueError("No active position to close")
                
                # We need to map row to dict or indices. row_factory on write_conn isn't set, 
                # but we can get columns.
                columns = [desc[0] for desc in cursor.description]
                pos = dict(zip(columns, row))
                
                # Delete position
                await self.db.write_conn.execute("DELETE FROM active_position WHERE id = 1")
                
                # Insert trade_history
                await self.db.write_conn.execute(
                    '''
                    INSERT INTO trade_history (
                        token_address, ticker, network, opened_at, closed_at, entry_price, exit_price,
                        size_usd, pnl_usd, pnl_percent, exit_reason, fees_usd, holding_seconds, entry_tx, exit_tx, is_paper, position_key
                    ) VALUES (
                        ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
                    )
                    ''',
                    (
                        pos["token_address"], pos["ticker"], pos["network"], pos["opened_at"], now, pos["entry_price"],
                        exit_price, pos["size_usd"], pnl_usd, pnl_percent, exit_reason, fees_usd, holding_seconds,
                        pos["entry_tx"], exit_tx, pos["is_paper"], pos.get("position_key")
                    )
                )
                
                # Insert position_event
                await self.db.write_conn.execute(
                    '''
                    INSERT INTO position_event (
                        ts, kind, token_address, price, tokens, usd, tx, note, position_key
                    ) VALUES (
                        ?, 'EXIT', ?, ?, ?, ?, ?, ?, ?
                    )
                    ''',
                    (now, pos["token_address"], exit_price, pos["tokens_held"], pos["size_usd"], exit_tx, f"Closed: {exit_reason}", pos.get("position_key"))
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
                        (now, now)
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
                        (now, now)
                    )
                    
                # Insert bankroll snapshot
                await self.db.write_conn.execute(
                    "INSERT INTO bankroll_snapshot (ts, bankroll_usd, is_paper) VALUES (?, ?, ?)",
                    (now, bankroll_usd, pos["is_paper"])
                )
                
                # Apply the exit bench
                await self.db.write_conn.execute(
                    """
                    INSERT INTO bench (network, token_address, ticker, reason, category, benched_at, until_timestamp)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(network, token_address) DO UPDATE SET
                    until_timestamp = MAX(until_timestamp, excluded.until_timestamp),
                    reason = excluded.reason,
                    category = excluded.category
                    """,
                    (pos["network"], pos["token_address"], pos["ticker"], bench_reason, bench_category, now, bench_until)
                )
                
                await self.db.write_conn.execute("COMMIT")
            except Exception:
                await self.db.write_conn.execute("ROLLBACK")
                raise
