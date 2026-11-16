# -*- coding: utf-8 -*-
"""Experimento: varias vias para abrir a confirmacao do nome, 1 shot por acao."""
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

        # 1. Clique no CENTRO do botao owaru (225,172).
        await c.call_tool("emu_click", {"x": 225, "y": 172, "hold_ms": 150})
        await c.call_tool("emu_wait", {"ms": 1100})
        await snap("t1_click_centro")

        # 2. START.
        await c.call_tool("emu_press", {"buttons": ["START"], "hold_ms": 150})
        await c.call_tool("emu_wait", {"ms": 1100})
        await snap("t2_start")

        # 3. B (apaga 1 char) -> START.
        await c.call_tool("emu_press", {"buttons": ["B"], "hold_ms": 80})
        await c.call_tool("emu_wait", {"ms": 600})
        await snap("t3_apos_b")
        await c.call_tool("emu_press", {"buttons": ["START"], "hold_ms": 150})
        await c.call_tool("emu_wait", {"ms": 1100})
        await snap("t4_b_start")

        # 4. SELECT como alternativa.
        await c.call_tool("emu_press", {"buttons": ["SELECT"], "hold_ms": 150})
        await c.call_tool("emu_wait", {"ms": 1100})
        await snap("t5_select")


asyncio.run(main())
