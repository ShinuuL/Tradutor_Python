# -*- coding: utf-8 -*-
"""Conta chars do nome, completa para 5 e testa START."""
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


def zoom(label, rect={"x": 480, "y": 55, "width": 280, "height": 60}, scale=4):
    hwnd = _require_window()
    width, height, rgba = capture_client(hwnd)
    ax, ay, aw, ah = layout_area(hwnd)
    panels = compute_panels(aw, ah, load_layout_config(), origin=(ax, ay))
    pw, ph, prgba = crop_rgba(width, height, rgba, panels["bottom"])
    cw, ch, cropped = crop_rgba(pw, ph, prgba, rect)
    out = bytearray()
    stride = cw * 4
    for row in range(ch):
        line = cropped[row * stride : (row + 1) * stride]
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
        f = await c.call_tool("emu_focus", {})
        print("focus error:", f.is_error)

        async def snap(label):
            s = await c.call_tool("emu_screenshot", {"screen": "bottom", "label": label})
            print(label, "->", json.loads(s.content[0].text)["path"])

        zoom("w0_estado")

        # Preenche 5 chars (A repetido).
        for i in range(5):
            await c.call_tool("emu_press", {"buttons": ["A"], "hold_ms": 70})
            await c.call_tool("emu_wait", {"ms": 350})
        zoom("w1_cheio")

        # START.
        await c.call_tool("emu_press", {"buttons": ["START"], "hold_ms": 150})
        await c.call_tool("emu_wait", {"ms": 1200})
        await snap("w2_start")
        zoom("w2_zoom")


asyncio.run(main())
