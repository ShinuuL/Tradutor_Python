# -*- coding: utf-8 -*-
"""Sai do grid (DOWN), segue RIGHT pela linha de baixo ate os botoes, confirma com A."""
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

        async def press(btn, hold=100, wait=400):
            r = await c.call_tool("emu_press", {"buttons": [btn], "hold_ms": hold})
            if r.is_error:
                print("ERRO", btn, r.content[0].text[:100])
                return False
            await c.call_tool("emu_wait", {"ms": wait})
            return True

        await snap("i0_antes")

        # Saida do grid: DOWN repetido (7x).
        for i in range(7):
            await press("DOWN")
        await snap("i1_apos_downs")

        # Linha de baixo: RIGHT (abas -> botoes?).
        for i in range(1, 5):
            await press("RIGHT")
            await snap("i%d_right%d" % (i + 1, i))

        # Confirma com A.
        await press("A", 120, 1200)
        await snap("i6_apos_a")


asyncio.run(main())
