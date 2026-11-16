# -*- coding: utf-8 -*-
"""Owaru realcado: tenta START (e SELECT) para ativar a confirmacao."""
import asyncio
import json

from mcp import Client

from tradutordgames.mcp_server.server import mcp


async def main():
    async with Client(mcp, raise_exceptions=False) as c:
        for i in range(3):
            await c.call_tool("emu_focus", {})
            st = await c.call_tool("emu_status", {})
            d = json.loads(st.content[0].text)
            print("foco %d: focused=%s" % (i + 1, d.get("focused")))
            if d.get("focused"):
                break
            await c.call_tool("emu_wait", {"ms": 400})

        async def snap(label):
            s = await c.call_tool("emu_screenshot", {"screen": "bottom", "label": label})
            print(label, "->", json.loads(s.content[0].text)["path"])

        # START.
        r = await c.call_tool("emu_press", {"buttons": ["START"], "hold_ms": 150})
        print("START error:", r.is_error, "" if not r.is_error else r.content[0].text[:120])
        await c.call_tool("emu_wait", {"ms": 1400})
        await snap("sel1_start")

        # Se nao abriu, tenta SELECT.
        r = await c.call_tool("emu_press", {"buttons": ["SELECT"], "hold_ms": 150})
        print("SELECT error:", r.is_error, "" if not r.is_error else r.content[0].text[:120])
        await c.call_tool("emu_wait", {"ms": 1400})
        await snap("sel2_select")


asyncio.run(main())
