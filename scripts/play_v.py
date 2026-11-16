# -*- coding: utf-8 -*-
"""Teste: START duplo + clique preciso em owaru, capturas 300ms/1200ms."""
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

        # START #1.
        await c.call_tool("emu_press", {"buttons": ["START"], "hold_ms": 150})
        await c.call_tool("emu_wait", {"ms": 350})
        await snap("v1_start1")

        # START #2 logo em seguida.
        await c.call_tool("emu_press", {"buttons": ["START"], "hold_ms": 150})
        await c.call_tool("emu_wait", {"ms": 350})
        await snap("v2_start2")

        await c.call_tool("emu_wait", {"ms": 1200})
        await snap("v3_tarde")

        # Se ainda no teclado: clique no centro exato de owaru.
        r = await c.call_tool("emu_click", {"x": 222, "y": 177, "hold_ms": 200})
        print("click:", json.loads(r.content[0].text) if not r.is_error else r.content[0].text[:150])
        await c.call_tool("emu_wait", {"ms": 350})
        await snap("v4_clique")
        await c.call_tool("emu_wait", {"ms": 1200})
        await snap("v5_clique_tarde")


asyncio.run(main())
