# -*- coding: utf-8 -*-
"""Teste definitivo do stylus: clicar em katakana deve trocar o layout do teclado."""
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

        await snap("k0_hiragana")

        # Aba katakana: centro ~ (92,176) em coords DS.
        r = await c.call_tool("emu_click", {"x": 92, "y": 176, "hold_ms": 300})
        print("click katakana error:", r.is_error, "" if not r.is_error else r.content[0].text[:120])
        await c.call_tool("emu_wait", {"ms": 1000})
        await snap("k1_apos_kata")


asyncio.run(main())
