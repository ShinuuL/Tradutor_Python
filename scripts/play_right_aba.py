# -*- coding: utf-8 -*-
"""Da aba hiragana, RIGHT em direcao aos botoes (kata -> ABC -> botoes?)."""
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

        # Desce ate a aba (grid -> aba).
        for _ in range(7):
            await press("DOWN", 100, 350)
        await snap("j0_aba")

        # RIGHT pela linha de baixo.
        for k in range(1, 5):
            await press("RIGHT", 100, 350)
            await snap("j%d_right%d" % (k, k))

        # A no selecionado.
        await press("A", 120, 1200)
        await snap("j9_apos_a")


asyncio.run(main())
