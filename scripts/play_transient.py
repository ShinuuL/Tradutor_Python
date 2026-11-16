# -*- coding: utf-8 -*-
"""Pressiona START e amostra o centro do dialogo a cada ~150ms por ~3s.

Procura um dialogo TRANSITORIO (que abre e fecha sozinho).
Teclado:  grade/centro creme (251,227,113). Dialogo: centro vira claro/caixa.
"""
import asyncio
import time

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


def probe():
    hwnd = _require_window()
    width, height, rgba = capture_client(hwnd)
    ax, ay, aw, ah = layout_area(hwnd)
    panels = compute_panels(aw, ah, load_layout_config(), origin=(ax, ay))
    pw, ph, prgba = crop_rgba(width, height, rgba, panels["bottom"])

    def px(x, y):
        i = (y * pw + x) * 4
        return (prgba[i], prgba[i + 1], prgba[i + 2])

    return px(480, 550), px(300, 350)  # centro_dialogo, grade


async def main():
    async with Client(mcp, raise_exceptions=False) as c:
        f = await c.call_tool("emu_focus", {})
        print("focus error:", f.is_error)

        print("base:", probe())

        r = await c.call_tool("emu_press", {"buttons": ["START"], "hold_ms": 150})
        if r.is_error:
            print("press error:", r.content[0].text[:200])
            return

        # Amostra o centro do dialogo por ~3s.
        t0 = time.time()
        n = 0
        while time.time() - t0 < 3.0:
            centro, grade = probe()
            n += 1
            print("%5.0fms centro=%s grade=%s" % ((time.time() - t0) * 1000, centro, grade))
            await asyncio.sleep(0.05)
        print("amostras:", n)


asyncio.run(main())
