# -*- coding: utf-8 -*-
"""Experimento limpo: zoom -> A -> zoom -> A -> zoom -> START -> shot."""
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


def zoom(label, rect={"x": 490, "y": 55, "width": 260, "height": 55}, scale=4):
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

        zoom("y0")
        await c.call_tool("emu_press", {"buttons": ["A"], "hold_ms": 80})
        await c.call_tool("emu_wait", {"ms": 500})
        zoom("y1")

        await c.call_tool("emu_press", {"buttons": ["A"], "hold_ms": 80})
        await c.call_tool("emu_wait", {"ms": 500})
        zoom("y2")

        await c.call_tool("emu_press", {"buttons": ["START"], "hold_ms": 150})
        await c.call_tool("emu_wait", {"ms": 1000})
        await snap("y3_start")
        zoom("y3_zoom")


asyncio.run(main())
