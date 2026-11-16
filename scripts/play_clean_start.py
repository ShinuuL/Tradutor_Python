# -*- coding: utf-8 -*-
"""Teste limpo: preenche nome, VERIFICA nao-vazio, START, capturas em varios instantes."""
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

        # Preenche 3 chars.
        for _ in range(3):
            await c.call_tool("emu_press", {"buttons": ["A"], "hold_ms": 90})
            await c.call_tool("emu_wait", {"ms": 450})
        await snap("cl0_nome")

        # START -> capturas rapidas.
        r = await c.call_tool("emu_press", {"buttons": ["START"], "hold_ms": 150})
        print("START error:", r.is_error, "" if not r.is_error else r.content[0].text[:120])

        prev = 0
        for t in (300, 700, 1300, 2200):
            await c.call_tool("emu_wait", {"ms": t - prev})
            prev = t
            await snap("cl_start_%dms" % t)


asyncio.run(main())
