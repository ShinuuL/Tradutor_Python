# -*- coding: utf-8 -*-
"""Fase 1: confirma genero, digita nome, abre dialogo de confirmacao."""
import asyncio
import json

from mcp import Client

from tradutordgames.mcp_server.server import mcp


async def main():
    async with Client(mcp, raise_exceptions=False) as c:
        # 1. Confirma Menino (cursor ja la).
        await c.call_tool("emu_press", {"buttons": ["A"], "hold_ms": 80})
        await c.call_tool("emu_wait", {"ms": 1500})
        s = await c.call_tool("emu_screenshot", {"screen": "bottom", "label": "f1_nome_aberto"})
        print("f1:", json.loads(s.content[0].text)["path"])

        # 2. Digita um caractere (A em cima de あ).
        await c.call_tool("emu_press", {"buttons": ["A"], "hold_ms": 80})
        await c.call_tool("emu_wait", {"ms": 600})
        s = await c.call_tool("emu_screenshot", {"screen": "bottom", "label": "f2_digita"})
        print("f2:", json.loads(s.content[0].text)["path"])

        # 3. START abre o dialogo de confirmacao.
        await c.call_tool("emu_press", {"buttons": ["START"], "hold_ms": 100})
        await c.call_tool("emu_wait", {"ms": 900})
        s = await c.call_tool("emu_screenshot", {"screen": "bottom", "label": "f3_dialogo"})
        print("f3:", json.loads(s.content[0].text)["path"])


asyncio.run(main())
