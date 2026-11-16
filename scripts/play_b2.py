# -*- coding: utf-8 -*-
"""Estado atual: screenshot cheio + teste A com captura imediata."""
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

        await snap("b0_estado")

        r = await c.call_tool("emu_press", {"buttons": ["A"], "hold_ms": 100})
        print("A error:", r.is_error, ("", r.content[0].text[:150])[r.is_error])
        await c.call_tool("emu_wait", {"ms": 700})
        await snap("b1_apos_a")

        r = await c.call_tool("emu_press", {"buttons": ["B"], "hold_ms": 100})
        print("B error:", r.is_error, ("", r.content[0].text[:150])[r.is_error])
        await c.call_tool("emu_wait", {"ms": 700})
        await snap("b2_apos_b")


asyncio.run(main())
