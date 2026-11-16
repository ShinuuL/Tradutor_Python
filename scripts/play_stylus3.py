# -*- coding: utf-8 -*-
"""Testa 3 vias de stylus na aba ABC: move sintetico, PostMessage, e clique com hover."""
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

MOUSEEVENTF_MOVE = 0x0001

WM_MOUSEMOVE = 0x0200
WM_LBUTTONDOWN = 0x0201
WM_LBUTTONUP = 0x0202
MK_LBUTTON = 0x0001

# Centro da aba ABC na client area (painel inferior 960,157 + 545,667).
ABC = (1505, 824)


def send_vk(vk, hold=60):
    user32 = _user32()
    user32.keybd_event(vk, 0, 0, 0)
    time.sleep(hold / 1000.0)
    user32.keybd_event(vk, 0, 2, 0)


def click_with_move(hwnd, cx, cy):
    """Move o mouse de verdade (eventos de movimento) e clica."""
    user32 = _user32()
    _ensure_dpi_awareness()
    point = _POINT(int(cx), int(cy))
    if not user32.ClientToScreen(hwnd, ctypes.byref(point)):
        raise OSError("ClientToScreen falhou")
    # Forca WM_MOUSEMOVE com um micro-movimento antes.
    user32.SetCursorPos(point.x - 6, point.y - 6)
    time.sleep(0.12)
    user32.mouse_event(MOUSEEVENTF_MOVE, 6, 6, 0, 0)
    time.sleep(0.12)
    user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
    time.sleep(0.1)
    user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)


def click_postmessage(hwnd, cx, cy):
    """PostMessage WM_MOUSEMOVE + BUTTONDOWN/UP com coord da client area."""
    user32 = _user32()
    lp = (int(cy) << 16) | (int(cx) & 0xFFFF)
    user32.PostMessageW(hwnd, WM_MOUSEMOVE, 0, lp)
    time.sleep(0.1)
    user32.PostMessageW(hwnd, WM_LBUTTONDOWN, MK_LBUTTON, lp)
    time.sleep(0.1)
    user32.PostMessageW(hwnd, WM_LBUTTONUP, 0, lp)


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

        hwnd = _require_window()
        if not focus_window(hwnd):
            print("SEM FOCO")
            return

        # Fecha o menu File se aberto.
        send_vk(0x1B)
        await c.call_tool("emu_wait", {"ms": 500})

        async def snap(label):
            s = await c.call_tool("emu_screenshot", {"screen": "bottom", "label": label})
            print(label, "->", json.loads(s.content[0].text)["path"])

        await snap("t0_antes")

        # Teste A: movimento sintetico + clique.
        click_with_move(hwnd, *ABC)
        await c.call_tool("emu_wait", {"ms": 900})
        await snap("t1_move")

        # Teste B: PostMessage.
        click_postmessage(hwnd, *ABC)
        await c.call_tool("emu_wait", {"ms": 900})
        await snap("t2_postmsg")


asyncio.run(main())
