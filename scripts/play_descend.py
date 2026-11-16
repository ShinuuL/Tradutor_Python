# -*- coding: utf-8 -*-
"""Zoom da caixa do nome + DOWN continuacao ate sair do grid."""
import asyncio
import json

from mcp import Client

from tradutordgames.mcp_server.emulator import (
    capture_client,
    compute_panels,
    crop_rgba,
    encode_png,
    layout_area,
    load_layout_config,
    _require_window,
    _emu_reports_dir,
)
from tradutordgames.mcp_server.server import mcp

# Regiao da caixa do nome (coords do painel inferior, 960x720).
NAME_RECT = {"x": 620, "y": 110, "width": 340, "height": 90}


def zoom(label, rect=NAME_RECT, scale=3):
    hwnd = _require_window()
    width, height, rgba = capture_client(hwnd)
    ax, ay, aw, ah = layout_area(hwnd)
    panels = compute_panels(aw, ah, load_layout_config(), origin=(ax, ay))
    pw, ph, prgba = crop_rgba(width, height, rgba, panels["bottom"])
    cw, ch, data = crop_rgba(pw, ph, prgba, rect)
    out = bytearray()
    stride = cw * 4
    for row in range(ch):
        line = data[row * stride : (row + 1) * stride]
        big = bytearray()
        for px in range(cw):
            big.extend(line[px * 4 : px * 4 + 4] * scale)
        for _ in range(scale):
            out.extend(big)
    path = _emu_reports_dir() / ("%s.png" % label)
    path.write_bytes(encode_png(cw * scale, ch * scale, bytes(out)))
    print(label, "->", path)


async def main():
    async with Client(mcp, raise_exceptions=False) as c:
        for i in range(4):
            await c.call_tool("emu_focus", {})
            st = await c.call_tool("emu_status", {})
            d = json.loads(st.content[0].text)
            print("foco %d: focused=%s" % (i + 1, d.get("focused")))
            if d.get("focused"):
                break
            await c.call_tool("emu_wait", {"ms": 600})

        async def snap(label, screen="bottom"):
            s = await c.call_tool("emu_screenshot", {"screen": screen, "label": label})
            print(label, "->", json.loads(s.content[0].text)["path"])

        async def press(btn, hold=100, wait=500):
            r = await c.call_tool("emu_press", {"buttons": [btn], "hold_ms": hold})
            if r.is_error:
                print("ERRO", btn, r.content[0].text[:120])
                return False
            await c.call_tool("emu_wait", {"ms": wait})
            return True

        zoom("z0_nome")

        # Continua descendo no grid (linhas 4,5,6, e depois...).
        for n in range(4, 8):
            await press("DOWN", 100, 450)
            await snap("d%d_down" % n)

        # Tenta A aqui (se a selecao saiu do grid e caiu num botao).
        await press("A", 110, 900)
        await snap("d_after_a")


asyncio.run(main())
