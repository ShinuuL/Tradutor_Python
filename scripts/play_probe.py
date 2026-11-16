# -*- coding: utf-8 -*-
"""Experimento decisivo: imprime estado (nome/cursor/owaru/dialogo) apos cada tecla.

Detector:
- nome: pixels brancos na 1a posicao do nome (x505..555, y78..97)
- cursor: fundo laranja atras do char da coluna 1 (x=70) em cada linha
- owaru selecionado: borda esquerda do botao (713,660) laranja vs azul
- dialogo: pixel do grid (70,205) deixa de ser creme
"""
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

ROW_Y = (205, 275, 340, 405, 465, 530)
COL1_X = 70


def analyze():
    hwnd = _require_window()
    width, height, rgba = capture_client(hwnd)
    ax, ay, aw, ah = layout_area(hwnd)
    panels = compute_panels(aw, ah, load_layout_config(), origin=(ax, ay))
    pw, ph, prgba = crop_rgba(width, height, rgba, panels["bottom"])

    def px(x, y):
        i = (y * pw + x) * 4
        return (prgba[i], prgba[i + 1], prgba[i + 2])

    # nome: pixels claros na 1a posicao
    white = 0
    for y in range(78, 98, 2):
        for x in range(505, 556, 2):
            r, g, b = px(x, y)
            if r > 225 and g > 225 and b > 200:
                white += 1

    # cursor: fundo laranja atras do char col1
    row = -1
    for i, y in enumerate(ROW_Y):
        r, g, b = px(COL1_X, y)
        if r > 200 and 60 < g < 175 and b < 95:
            row = i
            break

    # owaru: borda esquerda
    r, g, b = px(713, 660)
    owaru = "laranja" if (r > 200 and g < 175 and b < 95) else ("azul" if b > 150 and r < 130 else "outro(%d,%d,%d)" % (r, g, b))

    # dialogo: grid deixa de ser creme?
    r, g, b = px(70, 205)
    grid = "creme" if (r > 235 and g > 205 and 85 < b < 145) else "mudou(%d,%d,%d)" % (r, g, b)

    return "nome=%s cursor_row=%s owaru=%s grid=%s" % (
        "CHEIO" if white > 12 else "vazio(%d)" % white,
        row,
        owaru,
        grid,
    )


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
        else:
            print("SEM FOCO")
            return

        async def snap(label):
            s = await c.call_tool("emu_screenshot", {"screen": "bottom", "label": label})
            print("  shot:", json.loads(s.content[0].text)["path"])

        async def press(btn, hold=100, wait=450):
            r = await c.call_tool("emu_press", {"buttons": [btn], "hold_ms": hold})
            if r.is_error:
                print("ERRO", btn, r.content[0].text[:100])
                return False
            await c.call_tool("emu_wait", {"ms": wait})
            return True

        print("s0        ", analyze())

        # Limpa o nome (B).
        for i in range(6):
            st = analyze()
            if "nome=vazio" in st:
                break
            await press("B")
            print("apos B%d   " % (i + 1), analyze())

        # START: leva a selecao ao owaru?
        await press("START", 140, 600)
        print("apos START", analyze())

        # A com owaru possivelmente selecionado.
        await press("A", 120, 800)
        print("apos A    ", analyze())
        await snap("x1_apos_a")

        # Se nao abriu: B com nome vazio deve realcar owaru (Nov 14).
        await press("B", 120, 600)
        print("apos B    ", analyze())

        await press("A", 120, 900)
        print("apos A2   ", analyze())
        await snap("x2_apos_a2")


asyncio.run(main())
