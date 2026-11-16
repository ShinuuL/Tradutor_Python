# -*- coding: utf-8 -*-
"""Com foco garantido: START -> abre dialogo de confirmacao do nome?"""
import asyncio
import json

from mcp import Client

from tradutordgames.mcp_server.server import mcp


async def main():
    async with Client(mcp, raise_exceptions=False) as c:
        # Foco + verificacao (retry).
        for i in range(3):
            await c.call_tool("emu_focus", {})
            st = await c.call_tool("emu_status", {})
            d = json.loads(st.content[0].text)
            print("tentativa foco %d: focused=%s" % (i + 1, d.get("focused")))
            if d.get("focused"):
                break
            await c.call_tool("emu_wait", {"ms": 400})

        async def snap(label):
            s = await c.call_tool("emu_screenshot", {"screen": "bottom", "label": label})
            print(label, "->", json.loads(s.content[0].text)["path"])

        # START com nome cheio (5) -> dialogo?
        r = await c.call_tool("emu_press", {"buttons": ["START"], "hold_ms": 150})
        print("START error:", r.is_error, "" if not r.is_error else r.content[0].text[:150])
        await c.call_tool("emu_wait", {"ms": 1200})
        await snap("g1_start_foco")


asyncio.run(main())
