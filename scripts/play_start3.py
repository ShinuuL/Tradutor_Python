# -*- coding: utf-8 -*-
"""START com foco garantido + capturas rapidas (250/500/900/1600ms) para pegar dialogo transitório."""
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

        r = await c.call_tool("emu_press", {"buttons": ["START"], "hold_ms": 120})
        print("START error:", r.is_error, "" if not r.is_error else r.content[0].text[:120])

        prev = 0
        for t in (250, 500, 900, 1600):
            await c.call_tool("emu_wait", {"ms": t - prev})
            prev = t
            await snap("st_%dms" % t)


asyncio.run(main())
