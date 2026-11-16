# -*- coding: utf-8 -*-
"""Testa hipotese: dialogo abre so com nome completo (5 chars)."""
import asyncio
import json

from mcp import Client

from tradutordgames.mcp_server.server import mcp


async def main():
    async with Client(mcp, raise_exceptions=False) as c:
        f = await c.call_tool("emu_focus", {})
        print("focus error:", f.is_error)

        async def snap(label):
            s = await c.call_tool("emu_screenshot", {"screen": "bottom", "label": label})
            print(label, "->", json.loads(s.content[0].text)["path"])

        # Garante nome cheio: A ate 6 vezes (extras devem ser ignorados no max).
        for _ in range(6):
            await c.call_tool("emu_press", {"buttons": ["A"], "hold_ms": 70})
            await c.call_tool("emu_wait", {"ms": 350})
        await snap("o1_cheio")

        # START.
        r = await c.call_tool("emu_press", {"buttons": ["START"], "hold_ms": 120})
        if r.is_error:
            print("press error:", r.content[0].text[:200])
            return
        await c.call_tool("emu_wait", {"ms": 900})
        await snap("o2_start")


asyncio.run(main())
