# -*- coding: utf-8 -*-
"""Fluxo menu -> genero -> nome, com sondas de cor e preenchimento do nome."""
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
    _emu_reports_dir,
    encode_png,
)
from tradutordgames.mcp_server.server import mcp


def probe():
    """RGB em pontos-chave da tela inferior (960x720)."""
    hwnd = _require_window()
    width, height, rgba = capture_client(hwnd)
    ax, ay, aw, ah = layout_area(hwnd)
    panels = compute_panels(aw, ah, load_layout_config(), origin=(ax, ay))
    pw, ph, prgba = crop_rgba(width, height, rgba, panels["bottom"])

    def px(x, y):
        i = (y * pw + x) * 4
        return (prgba[i], prgba[i + 1], prgba[i + 2])

    return {
        "nome": px(520, 80),       # barra laranja do nome
        "grade": px(300, 350),     # grade do teclado
        "dialogo": px(480, 550),   # centro da caixa de dialogo
        "fundo": px(850, 690),     # canto inferior direito
    }


def save(label):
    hwnd = _require_window()
    width, height, rgba = capture_client(hwnd)
    ax, ay, aw, ah = layout_area(hwnd)
    panels = compute_panels(aw, ah, load_layout_config(), origin=(ax, ay))
    pw, ph, prgba = crop_rgba(width, height, rgba, panels["bottom"])
    path = _emu_reports_dir() / ("%s.png" % label)
    path.write_bytes(encode_png(pw, ph, prgba))
    print("shot:", path)


async def main():
    async with Client(mcp, raise_exceptions=False) as c:
        f = await c.call_tool("emu_focus", {})
        print("focus error:", f.is_error)

        async def press(btn, hold=90, wait=1200):
            r = await c.call_tool("emu_press", {"buttons": [btn], "hold_ms": hold})
            if r.is_error:
                print("ERRO press", btn, ":", r.content[0].text[:120])
                return False
            await c.call_tool("emu_wait", {"ms": wait})
            return True

        print("menu:", probe())

        # Novo jogo.
        if not await press("A", 90, 1600):
            return
        print("genero:", probe())
        save("c1_genero")

        # Menino (cursor la).
        if not await press("A", 90, 1600):
            return
        print("nome vazio:", probe())
        save("c2_nome_vazio")

        # Preenche 5 chars.
        for i in range(5):
            if not await press("A", 70, 400):
                return
        print("nome cheio:", probe())
        save("c3_nome_cheio")

        # START -> dialogo?
        if not await press("START", 150, 1200):
            return
        d = probe()
        print("apos START:", d)
        save("c4_apos_start")


asyncio.run(main())
