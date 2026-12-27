"""asyncpg pool for the backend's restricted role (policy chunks only)."""

import asyncio
import logging

import asyncpg

logger = logging.getLogger(__name__)


class Database:
    def __init__(self, dsn: str) -> None:
        self._dsn = dsn
        self._pool: asyncpg.Pool | None = None
        self._lock = asyncio.Lock()

    async def pool(self) -> asyncpg.Pool:
        if self._pool is None:
            async with self._lock:
                if self._pool is None:
                    self._pool = await asyncpg.create_pool(
                        self._dsn, min_size=1, max_size=5, command_timeout=10, timeout=5
                    )
        return self._pool

    async def wait_until_ready(self, attempts: int = 15, delay: float = 2.0) -> bool:
        for attempt in range(1, attempts + 1):
            if await self.ping():
                return True
            logger.warning("database not ready (attempt %d/%d)", attempt, attempts)
            await asyncio.sleep(delay)
        return False

    async def ping(self) -> bool:
        try:
            await (await self.pool()).fetchval("SELECT 1")
        except (asyncpg.PostgresError, asyncpg.InterfaceError, OSError, TimeoutError):
            return False
        return True

    async def close(self) -> None:
        if self._pool is not None:
            await self._pool.close()
            self._pool = None
