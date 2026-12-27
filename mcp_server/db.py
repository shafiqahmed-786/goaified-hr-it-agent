"""Lazily created asyncpg pool, so the server can start before PostgreSQL accepts connections."""

import asyncio

import asyncpg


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
                        self._dsn, min_size=1, max_size=5, command_timeout=5, timeout=5
                    )
        return self._pool

    async def ping(self) -> bool:
        try:
            await (await self.pool()).fetchval("SELECT 1")
        except (asyncpg.PostgresError, OSError, TimeoutError):
            return False
        return True

    async def close(self) -> None:
        if self._pool is not None:
            await self._pool.close()
            self._pool = None
