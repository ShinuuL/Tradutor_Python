# -*- coding: utf-8 -*-
"""Stylus COM delay entre SetCursorPos e o clique (acomodacao do melonDS).

Testa na aba katakana (92,176): se trocar o layout, o delay resolve.
"""
import asyncio
import ctypes
import json
import time

from mcp import Client

from tradutordgames.mcp_server.emulator import (
    _user32,
    _ensure_dpi_awareness,
    _POINT,
    _require_window,
    _current_bottom_panel,
    touch_to_client,
    focus_window,
    MOUSEEVENTF_LEFTDOWN,
    MOUSEEVENTF_LEFTUP,
)
from tradutordgames.mcp_server.server import mcp


def click_with_delay(hwnd, cx, cy, hold_ms=250, settle_s=0.2):
    user32 = _user32()
    _ensure_dpi_awareness()
    point = _POINT(int(cx), int(cy))
    if not user32.ClientToScreen(hwnd, ctypes.byref(point)):
        raise OSError("ClientToScreen falhou")
    user32.SetCursorPos(point.x, point.y)
    time.sleep(settle_s)  # deixa o melonDS processar o movimento
    user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
    time.sleep(hold_ms / 1000.0)
    user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)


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

        hwnd = _require_window()
        if not focus_window(hwnd):
            print("SEM FOCO")
            return

        panel = _current_bottom_panel(hwnd)
        cx, cy = touch_to_client(92, 176, panel)  # aba katakana
        print("client_xy:", cx, cy, "panel:", panel)

        click_with_delay(hwnd, cx, cy, hold_ms=250, settle_s=0.25)

        await c.call_tool("emu_wait", {"ms": 1000})
        s = await c.call_tool("emu_screenshot", {"screen": "bottom", "label": "sd_kata_delay"})
        print("shot:", json.loads(s.content[0].text)["path"])


asyncio.run(main())
