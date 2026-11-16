# -*- coding: utf-8 -*-
"""Dica do dev: o owaru ja esta realcado -> confirmar com A. Captura antes/depois."""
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

        await snap("ua0_antes")

        # A para confirmar o owaru realcado.
        r = await c.call_tool("emu_press", {"buttons": ["A"], "hold_ms": 140})
        print("A error:", r.is_error, "" if not r.is_error else r.content[0].text[:120])
        await c.call_tool("emu_wait", {"ms": 1500})
        await snap("ua1_apos_a")


asyncio.run(main())
