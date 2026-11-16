# -*- coding: utf-8 -*-
"""Toca em owaru (stylus, hold generoso) e captura o resultado."""
import asyncio
import json

from mcp import Client

from tradutordgames.mcp_server.server import mcp


async def main():
    async with Client(mcp, raise_exceptions=False) as c:
        f = await c.call_tool("emu_focus", {})
        print("focus error:", f.is_error)

        # Botao owaru: centro aproximado (218,178) em coords DS.
        r = await c.call_tool("emu_click", {"x": 218, "y": 178, "hold_ms": 300})
        if r.is_error:
            print("click error:", r.content[0].text[:200])
            return
        print("click:", r.content[0].text)

        await c.call_tool("emu_wait", {"ms": 900})
        s = await c.call_tool("emu_screenshot", {"screen": "bottom", "label": "cf1_owaru"})
        print("cf1:", json.loads(s.content[0].text)["path"])


asyncio.run(main())
