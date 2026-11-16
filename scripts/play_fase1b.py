# -*- coding: utf-8 -*-
"""Fase 1 com foco garantido: confirma genero, digita nome, abre dialogo."""
import asyncio
import json

from mcp import Client

from tradutordgames.mcp_server.server import mcp


async def main():
    async with Client(mcp, raise_exceptions=False) as c:
        f = await c.call_tool("emu_focus", {})
        print("focus error:", f.is_error)
        st = await c.call_tool("emu_status", {})
        print("focused:", json.loads(st.content[0].text)["focused"])

        await c.call_tool("emu_press", {"buttons": ["A"], "hold_ms": 80})
        await c.call_tool("emu_wait", {"ms": 1500})
        s = await c.call_tool("emu_screenshot", {"screen": "bottom", "label": "f1_nome_aberto"})
        print("f1:", json.loads(s.content[0].text)["path"])

        await c.call_tool("emu_press", {"buttons": ["A"], "hold_ms": 80})
        await c.call_tool("emu_wait", {"ms": 600})
        s = await c.call_tool("emu_screenshot", {"screen": "bottom", "label": "f2_digita"})
        print("f2:", json.loads(s.content[0].text)["path"])

        await c.call_tool("emu_press", {"buttons": ["START"], "hold_ms": 100})
        await c.call_tool("emu_wait", {"ms": 900})
        s = await c.call_tool("emu_screenshot", {"screen": "bottom", "label": "f3_dialogo"})
        print("f3:", json.loads(s.content[0].text)["path"])


asyncio.run(main())
