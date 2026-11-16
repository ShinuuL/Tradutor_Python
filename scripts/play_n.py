# -*- coding: utf-8 -*-
"""START com captura rapida (500ms) e depois 1500ms para detectar dialogo."""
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

        r = await c.call_tool("emu_press", {"buttons": ["START"], "hold_ms": 120})
        if r.is_error:
            print("press error:", r.content[0].text[:200])
            return
        await c.call_tool("emu_wait", {"ms": 500})
        await snap("n1_rapido")
        await c.call_tool("emu_wait", {"ms": 1500})
        await snap("n2_tarde")


asyncio.run(main())
