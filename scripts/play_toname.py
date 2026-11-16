# -*- coding: utf-8 -*-
"""Navega titulo->menu->genero->nome num script so, capturando apos cada passo."""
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

        async def press(btn, hold=110, wait=2400):
            r = await c.call_tool("emu_press", {"buttons": [btn], "hold_ms": hold})
            if r.is_error:
                print("ERRO", btn, r.content[0].text[:120])
                return False
            await c.call_tool("emu_wait", {"ms": wait})
            return True

        # Titulo -> menu.
        await press("START", 150, 2200)
        await snap("tn1_menu")

        # Novo jogo -> genero.
        await press("A")
        await snap("tn2_genero")

        # Menino -> tela de nome.
        await press("A")
        await snap("tn3_nome")


asyncio.run(main())
