# -*- coding: utf-8 -*-
"""Diagnostico: START e toque em oubwar, capturando apos cada acao."""
import asyncio
import json

from mcp import Client

from tradutordgames.mcp_server.server import mcp


async def main():
    async with Client(mcp, raise_exceptions=False) as c:
        # Estado base.
        s = await c.call_tool("emu_screenshot", {"screen": "bottom", "label": "d0_base"})
        print("d0:", json.loads(s.content[0].text)["path"])

        # Via 1: tecla START (o botaoおわわる indica [START]).
        await c.call_tool("emu_press", {"buttons": ["START"], "hold_ms": 100})
        await c.call_tool("emu_wait", {"ms": 900})
        s = await c.call_tool("emu_screenshot", {"screen": "bottom", "label": "d1_apos_start"})
        print("d1:", json.loads(s.content[0].text)["path"])

        # Via 2: toque emおわわる (212,178) com hold maior.
        await c.call_tool("emu_click", {"x": 212, "y": 178, "hold_ms": 120})
        await c.call_tool("emu_wait", {"ms": 900})
        s = await c.call_tool("emu_screenshot", {"screen": "bottom", "label": "d2_apos_toque"})
        print("d2:", json.loads(s.content[0].text)["path"])

        # Se o dialogo abriu: move cursor p/ はi e confirma.
        await c.call_tool("emu_press", {"buttons": ["LEFT"], "hold_ms": 80})
        await c.call_tool("emu_wait", {"ms": 400})
        s = await c.call_tool("emu_screenshot", {"screen": "bottom", "label": "d3_cursor"})
        print("d3:", json.loads(s.content[0].text)["path"])
        await c.call_tool("emu_press", {"buttons": ["A"], "hold_ms": 80})
        await c.call_tool("emu_wait", {"ms": 1200})
        s = await c.call_tool("emu_screenshot", {"screen": "both", "label": "d4_pos_a"})
        print("d4:", json.loads(s.content[0].text)["path"])


asyncio.run(main())
