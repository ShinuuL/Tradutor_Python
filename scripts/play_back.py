# -*- coding: utf-8 -*-
"""Navega de volta: esvazia o nome (B) e tenta voltar (B) ate o titulo/menu."""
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

        # Esvazia o nome (4 chars -> 0).
        for i in range(5):
            await c.call_tool("emu_press", {"buttons": ["B"], "hold_ms": 90})
            await c.call_tool("emu_wait", {"ms": 400})
        await snap("bk0_vazio")

        # B de novo (vai voltar?).
        await c.call_tool("emu_press", {"buttons": ["B"], "hold_ms": 120})
        await c.call_tool("emu_wait", {"ms": 900})
        await snap("bk1_b")

        # B mais uma vez.
        await c.call_tool("emu_press", {"buttons": ["B"], "hold_ms": 120})
        await c.call_tool("emu_wait", {"ms": 900})
        await snap("bk2_b")


asyncio.run(main())
