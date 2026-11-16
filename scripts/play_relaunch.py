# -*- coding: utf-8 -*-
"""Relanca o melonDS com a ROM traduzida e confirma a janela."""
import asyncio
import json
import time

from mcp import Client

from tradutordgames.mcp_server.server import mcp

ROM = r"build\nds_sunburst_ptbr.nds"


async def main():
    async with Client(mcp, raise_exceptions=False) as c:
        r = await c.call_tool("emu_launch", {"rom": ROM})
        print("launch error:", r.is_error)
        print("launch:", r.content[0].text[:500])

        # Espera a janela aparecer.
        for i in range(20):
            await c.call_tool("emu_wait", {"ms": 1000})
            st = await c.call_tool("emu_status", {})
            d = json.loads(st.content[0].text)
            print("status %d: running=%s hwnd=%s focused=%s" % (i + 1, d.get("running"), d.get("hwnd"), d.get("focused")))
            if d.get("running") and d.get("hwnd"):
                break


asyncio.run(main())
