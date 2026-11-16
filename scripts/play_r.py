# -*- coding: utf-8 -*-
"""Passo: toca em owaru (stylus) e captura a tela inferior."""
import asyncio
import json

from mcp import Client

from tradutordgames.mcp_server.server import mcp


async def main():
    async with Client(mcp, raise_exceptions=False) as c:
        f = await c.call_tool("emu_focus", {})
        print("focus error:", f.is_error)

        r = await c.call_tool("emu_click", {"x": 212, "y": 178, "hold_ms": 150})
        if r.is_error:
            print("click error:", r.content[0].text[:200])
            return
        await c.call_tool("emu_wait", {"ms": 1200})
        s = await c.call_tool("emu_screenshot", {"screen": "bottom", "label": "r1_dialogo"})
        print("r1:", json.loads(s.content[0].text)["path"])


asyncio.run(main())
