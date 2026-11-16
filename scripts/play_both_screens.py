# -*- coding: utf-8 -*-
"""Volta ao nome, preenche, START e captura AMBAS as telas (dialogo pode estar no topo)."""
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


def brightness():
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

        async def snap(label, screen="both"):
            s = await c.call_tool("emu_screenshot", {"screen": screen, "label": label})
            print(label, "->", json.loads(s.content[0].text)["path"])

        async def press(btn, hold=100, wait=500):
            r = await c.call_tool("emu_press", {"buttons": [btn], "hold_ms": hold})
            if r.is_error:
                print("ERRO", btn, r.content[0].text[:100])
                return False
            await c.call_tool("emu_wait", {"ms": wait})
            return True

        await c.call_tool("emu_wait", {"ms": 800})

        b = brightness()
        print("brightness:", round(b, 1))
        if b < 170:
            print("titulo? -> START")
            await press("START", 150, 2500)

        # Menu -> genero -> nome.
        for _ in range(4):
            await press("UP", 90, 200)
        await press("A", 110, 3000)
        await snap("p1_genero")
        await press("A", 110, 3000)
        await snap("p2_nome")

        # Preenche 3 chars.
        for _ in range(3):
            await press("A", 90, 450)
        await snap("p3_nome_cheio")

        # START (dica do dev) e captura AMBAS as telas.
        await press("START", 150, 900)
        await snap("p4_apos_start")

        # A para confirmar.
        await press("A", 130, 1400)
        await snap("p5_apos_a")


asyncio.run(main())
