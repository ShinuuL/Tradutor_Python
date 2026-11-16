# -*- coding: utf-8 -*-
"""Fluxo passo-a-passo do titulo ate a confirmacao do nome, 1 screenshot por acao."""
import asyncio
import json

from mcp import Client

from tradutordgames.mcp_server.server import mcp


async def main():
    async with Client(mcp, raise_exceptions=False) as c:
        f = await c.call_tool("emu_focus", {})
        print("focus error:", f.is_error)

        async def snap(label, screen="bottom"):
            s = await c.call_tool("emu_screenshot", {"screen": screen, "label": label})
            print(label, "->", json.loads(s.content[0].text)["path"])

        async def press(button, hold=80, wait=1000):
            r = await c.call_tool("emu_press", {"buttons": [button], "hold_ms": hold})
            if r.is_error:
                print("ERRO press", button, ":", r.content[0].text[:150])
                return False
            await c.call_tool("emu_wait", {"ms": wait})
            return True

        # Estado base (f3 disse titulo).
        await snap("p0_estado")

        # Titulo -> menu.
        if not await press("START", 100, 1200):
            return
        await snap("p1_menu")

        # Novo jogo (cursor inicia la).
        if not await press("A", 80, 1500):
            return
        await snap("p2_genero")

        # Menino.
        if not await press("A", 80, 1500):
            return
        await snap("p3_nome_vazio")

        # Digita 1 char.
        if not await press("A", 80, 700):
            return
        await snap("p4_nome_1char")

        # START -> dialogo de confirmacao?
        if not await press("START", 100, 1000):
            return
        await snap("p5_apos_start")

        # Se dialogo: LEFT (cursor em いいe -> はi) e A.
        if not await press("LEFT", 80, 500):
            return
        await snap("p6_left")
        if not await press("A", 80, 1500):
            return
        await snap("p7_pos_a", "both")
        if not await press("A", 80, 1500):
            return
        await snap("p8_proximo", "both")


asyncio.run(main())
