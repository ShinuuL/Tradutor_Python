# -*- coding: utf-8 -*-
"""Navega da aba hiragana ate owaru: RIGHT (abas) e DOWN (botoes), shot apos cada passo."""
import asyncio
import json

from mcp import Client

from tradutordgames.mcp_server.server import mcp


async def main():
    async with Client(mcp, raise_exceptions=False) as c:
        for i in range(4):
            await c.call_tool("emu_focus", {})
            st = await c.call_tool("emu_status", {})
            d = json.loads(st.content[0].text)
            if d.get("focused"):
                print("foco ok")
                break
            await c.call_tool("emu_wait", {"ms": 600})

        async def snap(label):
            s = await c.call_tool("emu_screenshot", {"screen": "bottom", "label": label})
            print(label, "->", json.loads(s.content[0].text)["path"])

        async def press(btn, hold=100, wait=450):
            r = await c.call_tool("emu_press", {"buttons": [btn], "hold_ms": hold})
            if r.is_error:
                print("ERRO", btn, r.content[0].text[:100])
                return False
            await c.call_tool("emu_wait", {"ms": wait})
            return True

        await snap("h0_antes")

        await press("RIGHT")
        await snap("h1_right1")

        await press("RIGHT")
        await snap("h2_right2")

        await press("DOWN")
        await snap("h3_down1")

        await press("DOWN")
        await snap("h4_down2")

        await press("DOWN")
        await snap("h5_down3")

        # A no que estiver selecionado.
        await press("A", 120, 1000)
        await snap("h6_apos_a")


asyncio.run(main())
