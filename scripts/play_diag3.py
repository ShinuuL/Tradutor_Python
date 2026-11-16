# -*- coding: utf-8 -*-
"""Diagnostico: prova input (B/A) e mostra o que START faz, 1 shot por passo."""
import asyncio
import json

from mcp import Client

from tradutordgames.mcp_server.server import mcp


async def main():
    async with Client(mcp, raise_exceptions=False) as c:
        f = await c.call_tool("emu_focus", {})
        print("focus error:", f.is_error)

        async def snap(label):
            s = await c.call_tool("emu_screenshot", {"screen": "bottom", "label": label})
            print(label, "->", json.loads(s.content[0].text)["path"])

        async def press(btn, hold=90, wait=700):
            r = await c.call_tool("emu_press", {"buttons": [btn], "hold_ms": hold})
            if r.is_error:
                print("ERRO", btn, r.content[0].text[:120])
                return False
            await c.call_tool("emu_wait", {"ms": wait})
            return True

        await snap("e0_base")          # nome 5, hiragana

        await press("B")               # apaga 1 -> nome 4?
        await snap("e1_apos_b")

        await press("A")               # reescreve -> nome 5?
        await snap("e2_apos_a")

        await press("START", 150, 1000)
        await snap("e3_start1")

        await press("START", 150, 1000)
        await snap("e4_start2")


asyncio.run(main())
