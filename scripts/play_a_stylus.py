# -*- coding: utf-8 -*-
"""Com foco garantido: A (digita) e stylus em owaru — 1 shot por acao."""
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

        # A: cursor em い -> deve digitar/substituir (prova A chega).
        r = await c.call_tool("emu_press", {"buttons": ["A"], "hold_ms": 90})
        print("A error:", r.is_error, "" if not r.is_error else r.content[0].text[:120])
        await c.call_tool("emu_wait", {"ms": 700})
        await snap("h1_apos_a")

        # Stylus em owaru (218,178) -> dialogo?
        r = await c.call_tool("emu_click", {"x": 218, "y": 178, "hold_ms": 300})
        print("click error:", r.is_error, "" if not r.is_error else r.content[0].text[:120])
        await c.call_tool("emu_wait", {"ms": 1200})
        await snap("h2_owaru")


asyncio.run(main())
