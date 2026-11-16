# -*- coding: utf-8 -*-
"""Passo 1: toca em owaru via stylus e captura (diagnostico por passo)."""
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

        await snap("m0_antes")
        r = await c.call_tool("emu_click", {"x": 212, "y": 178, "hold_ms": 150})
        if r.is_error:
            print("click error:", r.content[0].text[:200])
            return
        await c.call_tool("emu_wait", {"ms": 1200})
        await snap("m1_tocou")


asyncio.run(main())
