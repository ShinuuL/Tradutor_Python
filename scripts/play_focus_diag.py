# -*- coding: utf-8 -*-
"""Diagnostico de foco: foreground atual, estado da janela melonDS, e truque Alt."""
import ctypes
import subprocess
import time

user32 = ctypes.windll.user32

hwnd = 0


def enum_cb(h, _):
    global hwnd
    if user32.IsWindowVisible(h):
        n = user32.GetWindowTextLengthW(h)
        buf = ctypes.create_unicode_buffer(n + 1)
        user32.GetWindowTextW(h, buf, n + 1)
        if "melonDS" in buf.value:
            hwnd = h
    return 1


user32.EnumWindows(ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_int, ctypes.c_int)(enum_cb), 0)
print("melonDS hwnd:", hwnd)

fg = user32.GetForegroundWindow()
buf = ctypes.create_unicode_buffer(256)
user32.GetWindowTextW(fg, buf, 256)
print("foreground:", fg, repr(buf.value))
print("IsIconic:", bool(user32.IsIconic(hwnd)))
print("IsWindowVisible:", bool(user32.IsWindowVisible(hwnd)))

# AppActivate via VB.
subprocess.run(
    [
        "powershell",
        "-NoProfile",
        "-Command",
        "Add-Type -AssemblyName Microsoft.VisualBasic; "
        "$p = Get-Process melonDS -ErrorAction SilentlyContinue; "
        "if ($p) { [Microsoft.VisualBasic.Interaction]::AppActivate($p.Id) }",
    ],
    creationflags=0x08000000,
    check=False,
)
time.sleep(1.0)
fg = user32.GetForegroundWindow()
print("apos AppActivate:", fg, "==" if fg == hwnd else "!=", hwnd)

# Truque Alt + SetForegroundWindow.
if fg != hwnd:
    user32.keybd_event(0x12, 0, 0, 0)  # Alt down
    user32.keybd_event(0x12, 0, 2, 0)  # Alt up
    time.sleep(0.1)
    user32.SetForegroundWindow(hwnd)
    time.sleep(0.5)
    fg = user32.GetForegroundWindow()
    print("apos Alt+SetForegroundWindow:", fg, "==" if fg == hwnd else "!=", hwnd)

# ShowWindow restore + SetForegroundWindow.
if fg != hwnd:
    user32.ShowWindow(hwnd, 9)  # SW_RESTORE
    time.sleep(0.3)
    user32.SetForegroundWindow(hwnd)
    time.sleep(0.5)
    fg = user32.GetForegroundWindow()
    print("apos restore+SetForeground:", fg, "==" if fg == hwnd else "!=", hwnd)
