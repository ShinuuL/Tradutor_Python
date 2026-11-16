# -*- coding: utf-8 -*-
"""Testa saida do grid: preenche nome, desce ate a ultima linha e tenta sair.

Detector:
- nome: pixels brancos na 1a posicao do nome
- selecao: runs horizontais laranja de 25..120 px dentro do teclado (x30..700)
- owaru: run laranja de 25..120 px na regiao do botao (x695..905, y620..700)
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


def runs(prgba, pw, x0, y0, x1, y1, minlen=25, maxlen=140):
    out = []

    def orange(c):
        return c[0] > 205 and 65 < c[1] < 170 and c[2] < 95

    for y in range(y0, y1):
        run = 0
        start = 0
        for x in range(x0, x1):
            i = (y * pw + x) * 4
            c = (prgba[i], prgba[i + 1], prgba[i + 2])
            if orange(c):
                if run == 0:
                    start = x
                run += 1
            else:
                if minlen <= run <= maxlen:
                    out.append((y, start, start + run - 1))
                run = 0
        if minlen <= run <= maxlen:
            out.append((y, start, start + run - 1))
    return out


def analyze():
    hwnd = _require_window()
    width, height, rgba = capture_client(hwnd)
    ax, ay, aw, ah = layout_area(hwnd)
    panels = compute_panels(aw, ah, load_layout_config(), origin=(ax, ay))
    pw, ph, prgba = crop_rgba(width, height, rgba, panels["bottom"])

    def px(x, y):
        i = (y * pw + x) * 4
        return (prgba[i], prgba[i + 1], prgba[i + 2])

    white = 0
    for y in range(78, 98, 2):
        for x in range(505, 556, 2):
            r, g, b = px(x, y)
            if r > 225 and g > 225 and b > 200:
                white += 1

    sel = runs(prgba, pw, 30, 150, 700, 570)
    # Agrupa por y (borda de cima da caixa de selecao).
    sel_rows = sorted(set(y for y, a, b in sel))
    owaru = runs(prgba, pw, 695, 600, 905, 715)

    return "nome=%s sel_y=%s sel_x=%s owaru_runs=%d" % (
        "CHEIO" if white > 12 else "vazio",
        sel_rows[:6],
        sorted(set((a + b) // 2 for y, a, b in sel))[:8],
        len(owaru),
    ), sel, owaru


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
            print("  shot:", json.loads(s.content[0].text)["path"])

        async def press(btn, hold=100, wait=450):
            r = await c.call_tool("emu_press", {"buttons": [btn], "hold_ms": hold})
            if r.is_error:
                print("ERRO", btn, r.content[0].text[:100])
                return False
            await c.call_tool("emu_wait", {"ms": wait})
            return True

        st, sel, ow = analyze()
        print("s0   ", st)
        await snap("g0_estado")

        # Preenche ate 3 chars.
        for i in range(3):
            if "nome=CHEIO" in st:
                break
            await press("A")
            st, sel, ow = analyze()
            print("A%d   " % (i + 1), st)

        # Desce ate a ultima linha (6 linhas: 0..5).
        for i in range(6):
            await press("DOWN")
            st, sel, ow = analyze()
            print("DOWN%d" % (i + 1), st)

        # Mais um DOWN: sai do grid?
        await press("DOWN")
        st, sel, ow = analyze()
        print("DOWN_extra", st)
        await snap("g1_apos_down_extra")

        # A: ativa o que estiver selecionado?
        await press("A", 120, 900)
        st, sel, ow = analyze()
        print("apos A", st)
        await snap("g2_apos_a")


asyncio.run(main())
