# -*- coding: utf-8 -*-
"""Fluxo rapido: menu -> nome -> preenche -> desce mapeando o ciclo de selecao."""
import asyncio
import json

from mcp import Client

from tradutordgames.mcp_server.emulator import (
    capture_client,
    compute_panels,
    crop_rgba,
    layout_area,
    load_layout_config,
    _require_window,
)
from tradutordgames.mcp_server.server import mcp


def mean_brightness():
    hwnd = _require_window()
    width, height, rgba = capture_client(hwnd)
    ax, ay, aw, ah = layout_area(hwnd)
    panels = compute_panels(aw, ah, load_layout_config(), origin=(ax, ay))
    pw, ph, prgba = crop_rgba(width, height, rgba, panels["bottom"])
    total = 0
    n = 0
    for y in range(40, 700, 40):
        for x in range(40, 920, 40):
            i = (y * pw + x) * 4
            total += prgba[i] + prgba[i + 1] + prgba[i + 2]
            n += 1
    return total / n


async def main():
    async with Client(mcp, raise_exceptions=False) as c:
        for i in range(4):
            await c.call_tool("emu_focus", {})
            st = await c.call_tool("emu_status", {})
            d = json.loads(st.content[0].text)
            if d.get("focused"):
                print("foco ok")
                break
            await c.call_tool("emu_wait", {"ms": 600})

        async def snap(label):
            s = await c.call_tool("emu_screenshot", {"screen": "bottom", "label": label})
            print(label, "->", json.loads(s.content[0].text)["path"])

        async def press(btn, hold=100, wait=400):
            r = await c.call_tool("emu_press", {"buttons": [btn], "hold_ms": hold})
            if r.is_error:
                print("ERRO", btn, r.content[0].text[:100])
                return False
            await c.call_tool("emu_wait", {"ms": wait})
            return True

        b = mean_brightness()
        print("brightness:", round(b, 1))
        if b < 170:
            print("titulo? -> START")
            await press("START", 150, 2400)
            await snap("f1_apos_start")

        # Sobe tudo (clampa no topo do menu) e entra em Novo jogo.
        for _ in range(4):
            await press("UP", 90, 200)
        await snap("f2_menu_topo")

        await press("A", 110, 2800)
        await snap("f3_apos_a1")   # deve ser genero

        await press("A", 110, 2800)
        await snap("f4_apos_a2")   # deve ser tela de nome

        # Preenche 3 chars.
        for _ in range(3):
            await press("A", 90, 400)
        await snap("f5_nome")

        # Desce mapeando o ciclo.
        for k in range(1, 10):
            await press("DOWN", 100, 350)
            await snap("f6_down%d" % k)


asyncio.run(main())
