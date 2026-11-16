# -*- coding: utf-8 -*-
"""Diagnostico de mouse: clica na menu bar (File) do melonDS. Menu abre?"""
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
    focus_window,
    MOUSEEVENTF_LEFTDOWN,
    MOUSEEVENTF_LEFTUP,
)
from tradutordgames.mcp_server.server import mcp


def click_client_raw(hwnd, cx, cy, hold_ms=80, settle_s=0.15):
    user32 = _user32()
    _ensure_dpi_awareness()
    point = _POINT(int(cx), int(cy))
    if not user32.ClientToScreen(hwnd, ctypes.byref(point)):
        raise OSError("ClientToScreen falhou")
    user32.SetCursorPos(point.x, point.y)
    time.sleep(settle_s)
    user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
    time.sleep(hold_ms / 1000.0)
    user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)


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

        await c.call_tool("emu_wait", {"ms": 600})
        hwnd = _require_window()
        if not focus_window(hwnd):
            print("SEM FOCO")
            return

        # Menu bar: "File" fica em ~(25, 8) da client area.
        click_client_raw(hwnd, 25, 8)
        await c.call_tool("emu_wait", {"ms": 700})

        s = await c.call_tool("emu_screenshot", {"screen": "both", "label": "mfile_menu"})
        print("shot:", json.loads(s.content[0].text)["path"])


asyncio.run(main())
