"""Runs an async test, with a limit so a hang fails instead of blocking."""

import asyncio
import functools


def async_test(test):
    @functools.wraps(test)
    def run(*args, **kwargs):
        async def limited():
            async with asyncio.timeout(8):
                await test(*args, **kwargs)

        asyncio.run(limited())

    return run
