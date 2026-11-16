# -*- coding: utf-8 -*-
"""Aba: espera extra antes das teclas (evita drop logo apos o foco), desce e segue RIGHT."""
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

        # Espera extra + tecla de aquecimento.
        await c.call_tool("emu_wait", {"ms": 800})
        await press("RIGHT", 90, 400)  # aquecimento (cursor い -> う)
        await snap("k0_warm")

        # Desce ate a aba.
        for i in range(7):
            await press("DOWN", 100, 380)
        await snap("k1_aba")

        # RIGHT pela linha de baixo.
        for k in range(1, 5):
            await press("RIGHT", 100, 380)
            await snap("k%d_right%d" % (k + 1, k))

        # A no selecionado.
        await press("A", 120, 1200)
        await snap("k9_apos_a")


asyncio.run(main())
