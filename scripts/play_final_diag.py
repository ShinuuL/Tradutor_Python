# -*- coding: utf-8 -*-
"""Diagnostico com foco garantido: zoom do nome, teste B e stylus em tecla."""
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

NAME_RECT = {"x": 480, "y": 45, "width": 340, "height": 75}


def zoom(label, scale=3):
    hwnd = _require_window()
    width, height, rgba = capture_client(hwnd)
    ax, ay, aw, ah = layout_area(hwnd)
    panels = compute_panels(aw, ah, load_layout_config(), origin=(ax, ay))
    pw, ph, prgba = crop_rgba(width, height, rgba, panels["bottom"])
    cw, ch, data = crop_rgba(pw, ph, prgba, NAME_RECT)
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
        for i in range(3):
            await c.call_tool("emu_focus", {})
            st = await c.call_tool("emu_status", {})
            d = json.loads(st.content[0].text)
            print("foco %d: focused=%s" % (i + 1, d.get("focused")))
            if d.get("focused"):
                break
            await c.call_tool("emu_wait", {"ms": 400})

        zoom("n0_estado")

        # B (deve apagar 1 char).
        r = await c.call_tool("emu_press", {"buttons": ["B"], "hold_ms": 100})
        print("B error:", r.is_error, "" if not r.is_error else r.content[0].text[:120])
        await c.call_tool("emu_wait", {"ms": 700})
        zoom("n1_apos_b")

        # Stylus na tecla い (DS ~40,57) — deve digitar (se nome tem espaco).
        r = await c.call_tool("emu_click", {"x": 40, "y": 57, "hold_ms": 250})
        print("stylus error:", r.is_error, "" if not r.is_error else r.content[0].text[:120])
        await c.call_tool("emu_wait", {"ms": 700})
        zoom("n2_stylus")


asyncio.run(main())
