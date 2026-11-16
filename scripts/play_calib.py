# -*- coding: utf-8 -*-
"""Calibracao: acha por varredura o teclado creme, o cursor laranja e o botao owaru."""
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


def scan():
    hwnd = _require_window()
    width, height, rgba = capture_client(hwnd)
    ax, ay, aw, ah = layout_area(hwnd)
    cfg = load_layout_config()
    panels = compute_panels(aw, ah, cfg, origin=(ax, ay))
    print("layout_area:", (ax, ay, aw, ah))
    print("panel bottom:", panels["bottom"])
    pw, ph, prgba = crop_rgba(width, height, rgba, panels["bottom"])
    print("crop:", pw, ph)

    def px(x, y):
        i = (y * pw + x) * 4
        return (prgba[i], prgba[i + 1], prgba[i + 2])

    def bbox(pred, x0, y0, x1, y1, step=2):
        minx, miny, maxx, maxy, n = 10**9, 10**9, -1, -1, 0
        for y in range(y0, y1, step):
            for x in range(x0, x1, step):
                if pred(px(x, y)):
                    n += 1
                    if x < minx: minx = x
                    if y < miny: miny = y
                    if x > maxx: maxx = x
                    if y > maxy: maxy = y
        return (minx, miny, maxx, maxy, n) if n else None

    cream = lambda c: c[0] > 235 and 205 < c[1] < 245 and 85 < c[2] < 145
    orange = lambda c: c[0] > 205 and 65 < c[1] < 170 and c[2] < 95
    blue = lambda c: c[2] > 170 and c[0] < 130 and c[1] < 170

    # Caixa creme do teclado (regiao esquerda).
    kb = bbox(cream, 0, 0, pw, ph)
    print("creme bbox (toda):", kb)

    # Cursor de selecao (laranja) dentro do teclado.
    if kb:
        sel = bbox(orange, kb[0], kb[1], min(kb[2], 700), min(kb[3], 620))
        print("laranja no teclado:", sel)

    # Botoes azuis (B keshu / owaru) no canto inferior direito.
    bl = bbox(blue, int(pw * 0.65), int(ph * 0.6), pw, ph)
    print("azul inf dir:", bl)

    # Borda laranja de owaru selecionado (perto do botao).
    if bl:
        ol = bbox(orange, bl[0] - 30, bl[1] - 30, min(bl[2] + 30, pw), min(bl[3] + 30, ph))
        print("laranja perto dos botoes:", ol)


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
        scan()
        s = await c.call_tool("emu_screenshot", {"screen": "bottom", "label": "calib"})
        print("shot:", json.loads(s.content[0].text)["path"])


asyncio.run(main())
