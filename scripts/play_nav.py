# -*- coding: utf-8 -*-
"""Navega titulo -> menu -> genero -> nome, preenche e observa owaru."""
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
            print("foco %d: focused=%s" % (i + 1, d.get("focused")))
            if d.get("focused"):
                break
            await c.call_tool("emu_wait", {"ms": 600})

        async def snap(label, screen="bottom"):
            s = await c.call_tool("emu_screenshot", {"screen": screen, "label": label})
            print(label, "->", json.loads(s.content[0].text)["path"])

        async def press(btn, hold=100, wait=1400):
            r = await c.call_tool("emu_press", {"buttons": [btn], "hold_ms": hold})
            if r.is_error:
                print("ERRO", btn, r.content[0].text[:120])
                return False
            await c.call_tool("emu_wait", {"ms": wait})
            return True

        # Titulo -> menu.
        await press("START", 150, 1800)
        await snap("nv1_menu")

        # Novo jogo.
        await press("A", 100, 1800)
        await snap("nv2_genero")

        # Menino.
        await press("A", 100, 1800)
        await snap("nv3_nome")


asyncio.run(main())
