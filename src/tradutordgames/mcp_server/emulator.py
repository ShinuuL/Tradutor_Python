# -*- coding: utf-8 -*-
"""ETAPA 4 — tools de emulador (melonDS) para validacao em tela.

O servidor MCP ganha um conjunto de tools ``emu_*`` que permitem ao
orquestrador/AGENTE jogar o jogo no melonDS 1.1 (Windows) e validar a
tradução na tela, com as regras de ``docs/REGRAS_AGENTE_JOGO.md``.

Design (sem fork, sem dependencia nova — somente biblioteca padrao):

- **Input**: teclas via ``SendInput`` (fallback ``keybd_event``) usando os
  binds do proprio ``melonDS.toml`` (``[Instance0.Keyboard]``); clique na
  janela vira toque/stylus na tela inferior do DS (0..255 x 0..191), que e
  o comportamento padrao do melonDS (``Screen.cpp``: mousePressEvent ->
  ``GetTouchCoords``).
- **Screenshot**: ``BitBlt`` da client area da janela (fallback
  ``PrintWindow`` com ``PW_RENDERFULLCONTENT``), PNG codificado na mao com
  ``zlib`` (stdlib) — o melonDS nao tem hotkey de captura e o projeto nao
  declara Pillow. O renderer e software (``[Screen] UseGL = false``).
- **Determinismo**: savestates (Shift+F1..F8) como checkpoints de replay,
  sequencias com esperas fixas em ``emu_play`` e mapeamento de painel
  recalculado do tamanho real da janela (``ScreenLayout.cpp`` do melonDS:
  Natural/Vertical = empilhado, Horizontal = lado a lado).
- **Seguranca**: nenhuma tool escreve em arquivo do jogo ou da traducao;
  screenshots vao somente para ``reports/emu/``. Escrita continua com gate
  em ``apply_files``/``restore`` (ETAPA 3).

Registro: ``server.py`` chama ``register_tools(mcp)`` ao final da import.
O modulo NAO importa ``server`` no topo (evita circulo); o acesso e feito
por ``_server()`` dentro das tools, ja com o modulo totalmente carregado.
"""

from __future__ import annotations

import binascii
import ctypes
import json
import platform
import re
import struct
import subprocess
import time
import tomllib
import zlib
from pathlib import Path

IS_WINDOWS = platform.system() == "Windows"

# Instalacao local do emulador (fora da raiz do projeto — somente leitura e
# execucao; qualquer alteracao no toml exige aprovacao direta do dev).
DEFAULT_EMULATOR_DIR = Path(r"D:\Games\melonDS-1.1-windows-x86_64")
DEFAULT_EMULATOR_EXE = DEFAULT_EMULATOR_DIR / "melonDS.exe"
DEFAULT_EMULATOR_CONFIG = DEFAULT_EMULATOR_DIR / "melonDS.toml"

# Resolucao da tela do DS (touch: 0..255 x 0..191).
DS_WIDTH = 256
DS_HEIGHT = 192

# Binds padrao (espelham o melonDS.toml desta maquina) caso o toml nao abra.
# VK: A=0x5A(Z), B=0x58(X), X=0x43(C), Y=0x59(Y), L=0x51(Q), R=0x45(E),
# START=0x0D(Enter), SELECT=0x10(Shift), setas=W/A/S/D.
DEFAULT_KEYMAP = {
    "A": 0x5A,
    "B": 0x58,
    "X": 0x43,
    "Y": 0x59,
    "L": 0x51,
    "R": 0x45,
    "START": 0x0D,
    "SELECT": 0x10,
    "UP": 0x57,
    "DOWN": 0x53,
    "LEFT": 0x41,
    "RIGHT": 0x44,
}

BUTTONS = tuple(DEFAULT_KEYMAP)

# Limites de ``emu_play`` (determinismo + protecao de sessao).
_MAX_STEPS = 100
_MAX_STEP_MS = 30_000
_MAX_TOTAL_MS = 300_000
_DEFAULT_STEP_GAP_MS = 150

_SCREENSHOT_DIR = "emu"


# ---------------------------------------------------------------------------
# Acesso ao servidor (lazy — evita import circular no carregamento)
# ---------------------------------------------------------------------------


def _server():
    from tradutordgames.mcp_server import server  # noqa: PLC0415

    return server


def _fail(message):
    srv = _server()
    raise srv._MCPToolError(message)  # noqa: SLF001


def _project_root() -> Path:
    return _server().PROJECT_ROOT


# ---------------------------------------------------------------------------
# Configuracao do emulador (toml) — layout dos painels e keymap
# ---------------------------------------------------------------------------


def _load_toml(path: Path) -> dict:
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, tomllib.TOMLDecodeError):
        return {}


def _find_config_value(cfg: dict, keys) -> dict:
    """Primeira ocorrencia de cada chave no toml (secoes na ordem que forem)."""
    found: dict = {}

    def walk(obj):
        if not isinstance(obj, dict):
            return
        for key in keys:
            if key in obj and key not in found:
                found[key] = obj[key]
        for value in obj.values():
            walk(value)

    walk(cfg)
    return found


def load_layout_config(path: Path | None = None) -> dict:
    """Le ``ScreenLayout/ScreenSizing/ScreenRotation/ScreenGap/...`` do toml.

    Valores ausentes caem nos defaults do melonDS (Natural, Even, rot 0,
    gap 0, sem swap, sem integer scaling). ``ScreenLayout``: 0=Natural,
    1=Vertical, 2=Horizontal, 3=Hybrid (nao suportado).
    """
    cfg_path = path or DEFAULT_EMULATOR_CONFIG
    values = _find_config_value(
        _load_toml(cfg_path),
        (
            "ScreenLayout",
            "ScreenSizing",
            "ScreenRotation",
            "ScreenGap",
            "ScreenSwap",
            "IntegerScaling",
        ),
    )
    return {
        "layout": int(values.get("ScreenLayout", 0)),
        "sizing": int(values.get("ScreenSizing", 0)),
        "rotation": int(values.get("ScreenRotation", 0)),
        "gap": int(values.get("ScreenGap", 0)),
        "swap": bool(values.get("ScreenSwap", False)),
        "integer": bool(values.get("IntegerScaling", False)),
    }


def load_keymap(path: Path | None = None) -> tuple[dict, str]:
    """Devolve ({BOTAO: vk}, origem) lido de ``[Instance0.Keyboard]`` do toml.

    Nomes do toml sao case-insensitive (``A``, ``Start``, ``Up``...); o
    fallback sao os binds padrao desta maquina (``DEFAULT_KEYMAP``).
    """
    cfg_path = path or DEFAULT_EMULATOR_CONFIG
    cfg = _load_toml(cfg_path)
    section = cfg.get("Instance0", {}).get("Keyboard", {})
    if not isinstance(section, dict):
        section = {}
    keymap = {}
    for button in BUTTONS:
        for name in (button, button.capitalize(), button.lower()):
            value = section.get(name)
            if isinstance(value, int) and value > 0:
                keymap[button] = value
                break
    if len(keymap) == len(BUTTONS):
        return keymap, "toml:%s" % cfg_path
    merged = dict(DEFAULT_KEYMAP)
    merged.update(keymap)
    return merged, "padrao+toml"


# ---------------------------------------------------------------------------
# Geometria dos painels (espelha ScreenLayout.cpp do melonDS 1.1)
# ---------------------------------------------------------------------------


def compute_panels(
    client_w: int,
    client_h: int,
    layout: dict | None = None,
    origin: tuple[int, int] = (0, 0),
) -> dict:
    """Retangulos {top, bottom} das telas do DS dentro da area informada.

    Reproduz o ``Setup()`` do ``ScreenLayout.cpp`` (melonDS 1.1) para o caso
    em uso neste projeto: rotacao 0 e sizing Even. Natural/Vertical empilha
    (topo em cima); Horizontal coloca lado a lado. ``gap`` (ScreenGap) entra
    na separacao antes da escala. Com ``swap`` os painels trocam de lugar.
    ``origin`` desloca os retangulos para coordenadas da janela (a menu bar
    do Qt empurra a area de render para baixo — ver ``layout_area``).
    """
    cfg = dict(layout or load_layout_config())
    if cfg["rotation"] != 0:
        raise ValueError("rotation != 0 nao suportado (config do emulador)")
    if cfg["sizing"] != 0:
        raise ValueError("sizing != Even nao suportado (config do emulador)")
    layout_id = cfg["layout"]
    if layout_id == 3:
        raise ValueError("layout Hybrid nao suportado (config do emulador)")
    if layout_id not in (0, 1, 2):
        raise ValueError("layout desconhecido: %r" % layout_id)

    gap = max(0, int(cfg["gap"]))
    scale = None
    if layout_id in (0, 1):  # Natural (rot 0) e Vertical: empilhados
        unit_w, unit_h = DS_WIDTH, DS_HEIGHT * 2 + gap
        scale = min(client_w / unit_w, client_h / unit_h)
        if cfg["integer"]:
            scale = max(1.0, float(int(scale)))
        x0 = (client_w - unit_w * scale) / 2
        y0 = (client_h - unit_h * scale) / 2
        top = (x0, y0, DS_WIDTH * scale, DS_HEIGHT * scale)
        bottom = (x0, y0 + (DS_HEIGHT + gap) * scale, DS_WIDTH * scale, DS_HEIGHT * scale)
    else:  # Horizontal: lado a lado
        unit_w, unit_h = DS_WIDTH * 2 + gap, DS_HEIGHT
        scale = min(client_w / unit_w, client_h / unit_h)
        if cfg["integer"]:
            scale = max(1.0, float(int(scale)))
        x0 = (client_w - unit_w * scale) / 2
        y0 = (client_h - unit_h * scale) / 2
        top = (x0, y0, DS_WIDTH * scale, DS_HEIGHT * scale)
        bottom = (x0 + (DS_WIDTH + gap) * scale, y0, DS_WIDTH * scale, DS_HEIGHT * scale)

    if cfg["swap"]:
        top, bottom = bottom, top

    def as_rect(rect):
        x, y, w, h = rect
        return {
            "x": int(round(x)) + int(origin[0]),
            "y": int(round(y)) + int(origin[1]),
            "width": int(round(w)),
            "height": int(round(h)),
        }

    return {
        "top": as_rect(top),
        "bottom": as_rect(bottom),
        "scale": round(scale, 4),
        "layout": {0: "natural", 1: "vertical", 2: "horizontal"}[layout_id],
        "gap": gap,
    }


def touch_to_client(point_x: int, point_y: int, panel: dict) -> tuple[int, int]:
    """Converte toque do DS (0..255 x 0..191) em pixel da janela (client).

    Centro do pixel: ``client = origem + (coord + 0.5) * tamanho / DS_*``.
    """
    if not 0 <= int(point_x) < DS_WIDTH:
        raise ValueError("x fora da tela do DS (0..255): %r" % point_x)
    if not 0 <= int(point_y) < DS_HEIGHT:
        raise ValueError("y fora da tela do DS (0..191): %r" % point_y)
    cx = panel["x"] + (int(point_x) + 0.5) * panel["width"] / DS_WIDTH
    cy = panel["y"] + (int(point_y) + 0.5) * panel["height"] / DS_HEIGHT
    return int(round(cx)), int(round(cy))


# ---------------------------------------------------------------------------
# PNG (stdlib: struct + zlib + binascii) — sem Pillow
# ---------------------------------------------------------------------------


def encode_png(width: int, height: int, rgba: bytes) -> bytes:
    """Codifica RGBA cru em PNG (8 bits, cor truecolor+alfa)."""
    if width <= 0 or height <= 0 or len(rgba) != width * height * 4:
        raise ValueError("buffer RGBA incompativel com as dimensoes")

    def chunk(tag: bytes, data: bytes) -> bytes:
        body = tag + data
        return (
            struct.pack(">I", len(data))
            + body
            + struct.pack(">I", binascii.crc32(body) & 0xFFFFFFFF)
        )

    stride = width * 4
    raw = b"".join(
        b"\x00" + rgba[row * stride : (row + 1) * stride] for row in range(height)
    )
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(raw, 6))
        + chunk(b"IEND", b"")
    )


def crop_rgba(width: int, height: int, rgba: bytes, rect: dict) -> tuple[int, int, bytes]:
    """Recorta um retangulo {x,y,width,height} do buffer (clamped aos limites)."""
    x0 = max(0, min(int(rect["x"]), width))
    y0 = max(0, min(int(rect["y"]), height))
    x1 = max(x0, min(x0 + int(rect["width"]), width))
    y1 = max(y0, min(y0 + int(rect["height"]), height))
    if x1 <= x0 or y1 <= y0:
        raise ValueError("retangulo fora da imagem: %r" % rect)
    stride = width * 4
    out = bytearray()
    for row in range(y0, y1):
        out += rgba[row * stride + x0 * 4 : row * stride + x1 * 4]
    return x1 - x0, y1 - y0, bytes(out)


# ---------------------------------------------------------------------------
# Backend Windows (ctypes puro) — todas as funcoes sao trocaveis nos testes
# ---------------------------------------------------------------------------

_USER32 = None
_GDI32 = None
_DPI_DONE = False

INPUT_KEYBOARD = 1
INPUT_MOUSE = 0
KEYEVENTF_KEYUP = 0x0002
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
SRCCOPY = 0x00CC0020
PW_RENDERFULLCONTENT = 0x00000002
PW_CLIENTONLY = 0x00000001
SW_RESTORE = 9
VK_SHIFT = 0x10
VK_MENU = 0x12
VK_F1 = 0x70


class _RECT(ctypes.Structure):
    _fields_ = [
        ("left", ctypes.c_long),
        ("top", ctypes.c_long),
        ("right", ctypes.c_long),
        ("bottom", ctypes.c_long),
    ]


class _POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class _BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", ctypes.c_ulong),
        ("biWidth", ctypes.c_long),
        ("biHeight", ctypes.c_long),
        ("biPlanes", ctypes.c_ushort),
        ("biBitCount", ctypes.c_ushort),
        ("biCompression", ctypes.c_ulong),
        ("biSizeImage", ctypes.c_ulong),
        ("biXPelsPerMeter", ctypes.c_long),
        ("biYPelsPerMeter", ctypes.c_long),
        ("biClrUsed", ctypes.c_ulong),
        ("biClrImportant", ctypes.c_ulong),
    ]


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", ctypes.c_ushort),
        ("wScan", ctypes.c_ushort),
        ("dwFlags", ctypes.c_ulong),
        ("time", ctypes.c_ulong),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", ctypes.c_long),
        ("dy", ctypes.c_long),
        ("mouseData", ctypes.c_ulong),
        ("dwFlags", ctypes.c_ulong),
        ("time", ctypes.c_ulong),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("ki", _KEYBDINPUT), ("mi", _MOUSEINPUT)]


class _INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", ctypes.c_ulong), ("u", _INPUTUNION)]


def _user32():
    global _USER32
    if not IS_WINDOWS:
        raise RuntimeError("emulador disponivel apenas no Windows")
    if _USER32 is None:
        _USER32 = ctypes.WinDLL("user32", use_last_error=True)
        _USER32.EnumWindows.restype = ctypes.c_bool
        _USER32.GetForegroundWindow.restype = ctypes.c_void_p
        _USER32.FindWindowW.restype = ctypes.c_void_p
    return _USER32


def _gdi32():
    global _GDI32
    if _GDI32 is None:
        _GDI32 = ctypes.WinDLL("gdi32", use_last_error=True)
    return _GDI32


def _ensure_dpi_awareness():
    """Janela em pixels fisicos (coerente com GetClientRect e o proprio melonDS)."""
    global _DPI_DONE
    if _DPI_DONE or not IS_WINDOWS:
        return
    _DPI_DONE = True
    try:
        # PER_MONITOR_AWARE_V2 (-4); falha em Windows < 10.1703 cai no retro.
        _user32().SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            pass


def find_emulator_window() -> int:
    """HWND da janela do melonDS (visivel, titulo contendo "melonDS") ou 0."""
    if not IS_WINDOWS:
        return 0
    user32 = _user32()
    result = {"hwnd": 0}

    @ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)
    def callback(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buffer = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buffer, length + 1)
        if "melonds" in buffer.value.lower():
            result["hwnd"] = hwnd
            return False
        return True

    user32.EnumWindows(callback, 0)
    return int(result["hwnd"] or 0)


def window_title(hwnd: int) -> str:
    user32 = _user32()
    length = user32.GetWindowTextLengthW(hwnd)
    buffer = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buffer, length + 1)
    return buffer.value


def window_client_size(hwnd: int) -> tuple[int, int]:
    rect = _RECT()
    _user32().GetClientRect(hwnd, ctypes.byref(rect))
    return int(rect.right), int(rect.bottom)


def layout_area(hwnd: int) -> tuple[int, int, int, int]:
    """Area (x, y, w, h) onde o melonDS monta o layout das telas.

    A menu bar do Qt ocupa o topo da client area (~25 px) e o melonDS monta
    o layout das telas no WIDGET FILHO que hospeda a renderizacao (medido:
    child ``Qt6120QWindowIcon`` em y=48 na screen com client em y=23). O
    maior filho visivel vira a area; se nao houver filho (versao futura do
    emulador), cai na client area inteira (comportamento antigo).
    """
    user32 = _user32()
    best = {"area": 0, "rect": None}

    @ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)
    def callback(child, _lparam):
        if not user32.IsWindowVisible(child):
            return 1
        rect = _RECT()
        if not user32.GetWindowRect(child, ctypes.byref(rect)):
            return 1
        corners = [
            _POINT(rect.left, rect.top),
            _POINT(rect.right, rect.bottom),
        ]
        for corner in corners:
            if not user32.ScreenToClient(hwnd, ctypes.byref(corner)):
                return 1
        width = corners[1].x - corners[0].x
        height = corners[1].y - corners[0].y
        if width <= 0 or height <= 0:
            return 1
        area = width * height
        if area > best["area"]:
            best["area"] = area
            best["rect"] = (corners[0].x, corners[0].y, width, height)
        return 1

    user32.EnumChildWindows(hwnd, callback, 0)
    if best["rect"] is not None:
        return int(best["rect"][0]), int(best["rect"][1]), int(best["rect"][2]), int(best["rect"][3])
    width, height = window_client_size(hwnd)
    return 0, 0, width, height


def is_foreground(hwnd: int) -> bool:
    return bool(_user32().GetForegroundWindow() == hwnd)


def focus_window(hwnd: int) -> bool:
    """Traz a janela para frente (input so chega com foco). Best effort."""
    user32 = _user32()
    _ensure_dpi_awareness()
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, SW_RESTORE)
    user32.SetForegroundWindow(hwnd)
    for _ in range(20):
        if is_foreground(hwnd):
            return True
        time.sleep(0.05)
    # Fallbacks: AttachThreadInput + atalho ALT (politica do Windows bloqueia
    # SetForegroundWindow vindo de processo sem foco).
    try:
        current = ctypes.windll.kernel32.GetCurrentThreadId()
        target = user32.GetWindowThreadProcessId(hwnd, None)
        user32.AttachThreadInput(current, target, True)
        user32.SetForegroundWindow(hwnd)
        user32.AttachThreadInput(current, target, False)
        if is_foreground(hwnd):
            return True
        user32.keybd_event(VK_MENU, 0, 0, 0)
        user32.keybd_event(VK_MENU, 0, KEYEVENTF_KEYUP, 0)
        user32.SetForegroundWindow(hwnd)
    except Exception:
        pass
    for _ in range(20):
        if is_foreground(hwnd):
            return True
        time.sleep(0.05)
    return is_foreground(hwnd)


def send_key(vk: int, hold_ms: int = 80) -> None:
    """Tecla down (sleep hold) up via SendInput (fallback keybd_event)."""
    user32 = _user32()
    hold_ms = max(1, int(hold_ms))
    try:
        down = _INPUT(type=INPUT_KEYBOARD)
        down.ki.wVk = int(vk)
        up = _INPUT(type=INPUT_KEYBOARD)
        up.ki.wVk = int(vk)
        up.ki.dwFlags = KEYEVENTF_KEYUP
        if user32.SendInput(1, ctypes.byref(down), ctypes.sizeof(_INPUT)) != 1:
            raise OSError("SendInput falhou no key down")
        time.sleep(hold_ms / 1000.0)
        if user32.SendInput(1, ctypes.byref(up), ctypes.sizeof(_INPUT)) != 1:
            raise OSError("SendInput falhou no key up")
        return
    except OSError:
        pass
    user32.keybd_event(int(vk), 0, 0, 0)
    time.sleep(hold_ms / 1000.0)
    user32.keybd_event(int(vk), 0, KEYEVENTF_KEYUP, 0)


def send_chord(vks: list[int], hold_ms: int = 80) -> None:
    """Teclas simultaneas (ex.: Shift+F1 dos savestates)."""
    user32 = _user32()
    hold_ms = max(1, int(hold_ms))
    try:
        for vk in vks:
            inp = _INPUT(type=INPUT_KEYBOARD)
            inp.ki.wVk = int(vk)
            if user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(_INPUT)) != 1:
                raise OSError("SendInput falhou")
        time.sleep(hold_ms / 1000.0)
        for vk in reversed(list(vks)):
            inp = _INPUT(type=INPUT_KEYBOARD)
            inp.ki.wVk = int(vk)
            inp.ki.dwFlags = KEYEVENTF_KEYUP
            if user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(_INPUT)) != 1:
                raise OSError("SendInput falhou")
        return
    except OSError:
        pass
    for vk in vks:
        user32.keybd_event(int(vk), 0, 0, 0)
    time.sleep(hold_ms / 1000.0)
    for vk in reversed(list(vks)):
        user32.keybd_event(int(vk), 0, KEYEVENTF_KEYUP, 0)


def click_client(hwnd: int, cx: int, cy: int, hold_ms: int = 60) -> None:
    """Clique (mouse) em coordenada da client area — vira stylus no melonDS."""
    user32 = _user32()
    _ensure_dpi_awareness()
    point = _POINT(int(cx), int(cy))
    if not user32.ClientToScreen(hwnd, ctypes.byref(point)):
        raise OSError("ClientToScreen falhou")
    user32.SetCursorPos(point.x, point.y)
    user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
    time.sleep(max(1, int(hold_ms)) / 1000.0)
    user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)


def _read_dibits(hdc, bitmap, width: int, height: int) -> bytes:
    gdi32 = _gdi32()
    info = _BITMAPINFOHEADER()
    info.biSize = ctypes.sizeof(_BITMAPINFOHEADER)
    info.biWidth = width
    info.biHeight = -height  # top-down
    info.biPlanes = 1
    info.biBitCount = 32
    buffer = ctypes.create_string_buffer(width * height * 4)
    got = gdi32.GetDIBits(
        hdc, bitmap, 0, height, buffer, ctypes.byref(info), 0  # DIB_RGB_COLORS
    )
    if got == 0:
        raise OSError("GetDIBits falhou")
    return buffer.raw


def _bgra_to_rgba(width: int, height: int, bgra: bytes) -> bytes:
    rgba = bytearray(len(bgra))
    rgba[0::4] = bgra[2::4]
    rgba[1::4] = bgra[1::4]
    rgba[2::4] = bgra[0::4]
    rgba[3::4] = b"\xff" * (width * height)
    return bytes(rgba)


def capture_client(hwnd: int) -> tuple[int, int, bytes]:
    """Captura a client area da janela (BGRA convertido para RGBA).

    BitBlt primeiro (renderer software); se vier tudo preto, tenta
    PrintWindow com PW_RENDERFULLCONTENT (janelas compostas por GPU).
    """
    _ensure_dpi_awareness()
    user32 = _user32()
    gdi32 = _gdi32()
    width, height = window_client_size(hwnd)
    if width <= 0 or height <= 0:
        raise OSError("janela sem client area (minimizada?)")

    hdc = user32.GetDC(hwnd)
    if not hdc:
        raise OSError("GetDC falhou")
    memdc = gdi32.CreateCompatibleDC(hdc)
    bitmap = gdi32.CreateCompatibleBitmap(hdc, width, height)
    previous = gdi32.SelectObject(memdc, bitmap)
    try:
        gdi32.BitBlt(memdc, 0, 0, width, height, hdc, 0, 0, SRCCOPY)
        gdi32.SelectObject(memdc, previous)
        raw = _read_dibits(hdc, bitmap, width, height)
        if not any(raw[::997]):  # tudo preto -> tenta PrintWindow
            gdi32.SelectObject(memdc, bitmap)
            user32.PrintWindow(hwnd, memdc, PW_RENDERFULLCONTENT | PW_CLIENTONLY)
            gdi32.SelectObject(memdc, previous)
            raw = _read_dibits(hdc, bitmap, width, height)
    finally:
        gdi32.DeleteObject(bitmap)
        gdi32.DeleteDC(memdc)
        user32.ReleaseDC(hwnd, hdc)
    return width, height, _bgra_to_rgba(width, height, raw)


def launch_emulator(exe: Path, rom: Path) -> int:
    """Abre o melonDS com a ROM (argumento positional ``nds``). Devolve o pid."""
    process = subprocess.Popen(
        [str(exe), str(rom)],
        cwd=str(exe.parent),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return int(process.pid or 0)


# ---------------------------------------------------------------------------
# Helpers das tools
# ---------------------------------------------------------------------------


def _require_window() -> int:
    hwnd = find_emulator_window()
    if not hwnd:
        raise_hwnd_error()
    return hwnd


def raise_hwnd_error():
    _fail(
        "janela do melonDS nao encontrada — abra o emulador (emu_launch) "
        "ou confira se o melonDS esta rodando"
    )


def _panels_or_fail(client_w: int, client_h: int) -> dict:
    try:
        return compute_panels(client_w, client_h, load_layout_config())
    except ValueError as exc:
        _fail("layout do emulador nao suportado: %s" % exc)
        raise  # inatingivel; mantem o mypy feliz


def _panels_for_window(hwnd: int) -> dict:
    """Painels calculados sobre a area de render real (widget filho do Qt)."""
    ax, ay, aw, ah = layout_area(hwnd)
    return compute_panels(aw, ah, load_layout_config(), origin=(ax, ay))


def _emu_reports_dir() -> Path:
    path = _project_root() / "reports" / _SCREENSHOT_DIR
    path.mkdir(parents=True, exist_ok=True)
    return path


def _sanitize_label(label: str, fallback: str) -> str:
    value = re.sub(r"[^A-Za-z0-9._-]+", "_", str(label or "").strip())
    value = value.strip("._-")[:40]
    return value or fallback


def _capture_screen(screen: str, label: str) -> dict:
    """Captura, recorta conforme o painel e grava o PNG em reports/emu/."""
    screen = str(screen or "both").lower()
    if screen not in ("both", "top", "bottom"):
        _fail("screen: esperado 'both', 'top' ou 'bottom' (recebido %r)" % screen)
    hwnd = _require_window()
    width, height, rgba = capture_client(hwnd)
    try:
        panels = _panels_for_window(hwnd)
    except ValueError as exc:
        _fail("layout do emulador nao suportado: %s" % exc)
        return {}  # pragma: no cover

    out_w, out_h, out_rgba = width, height, rgba
    if screen != "both":
        out_w, out_h, out_rgba = crop_rgba(width, height, rgba, panels[screen])

    stamp = time.strftime("%Y%m%d_%H%M%S")
    name = "%s_%s_%s.png" % (
        stamp,
        _sanitize_label(label, screen),
        "janela" if screen == "both" else screen,
    )
    path = _emu_reports_dir() / name
    path.write_bytes(encode_png(out_w, out_h, out_rgba))
    return {
        "path": str(path),
        "width": out_w,
        "height": out_h,
        "screen": screen,
        "label": _sanitize_label(label, screen),
        "window_client": {"width": width, "height": height},
        "panels": panels,
        "note": (
            "clique = emu_click(x, y) com coordenadas da tela INFERIOR do DS "
            "(0..255 x 0..191); painel inferior na janela: "
            + json.dumps(panels["bottom"])
        ),
    }


def _coerce_buttons(buttons) -> list[str]:
    if isinstance(buttons, str):
        raw = [part for part in re.split(r"[,\s;]+", buttons.strip()) if part]
    elif isinstance(buttons, (list, tuple)):
        raw = list(buttons)
    else:
        _fail('buttons: esperada lista (ex.: ["A", "START"])')
    if not raw:
        _fail("buttons: lista vazia")
    keymap, _source = load_keymap()
    resolved = []
    for item in raw:
        name = str(item).strip().upper()
        if name not in keymap:
            _fail(
                "button desconhecido: %r (disponiveis: %s)"
                % (item, ", ".join(sorted(keymap)))
            )
        resolved.append(name)
    return resolved


def _do_press(buttons, hold_ms: int, gap_ms: int, repeat: int, hwnd: int) -> list[str]:
    keymap, _source = load_keymap()
    sent = []
    for _ in range(max(1, int(repeat))):
        for name in buttons:
            send_key(keymap[name], hold_ms)
            time.sleep(max(0, int(gap_ms)) / 1000.0)
            sent.append(name)
    return sent


def _coerce_steps(steps) -> list[dict]:
    """Aceita lista de dicts ou JSON array de strings/dicts."""
    if isinstance(steps, str):
        value = steps.strip()
        if not value:
            _fail("steps: sequencia vazia")
        try:
            steps = json.loads(value)
        except ValueError as exc:
            _fail("steps: JSON invalido: %s" % exc)
    if not isinstance(steps, (list, tuple)):
        _fail("steps: esperado array de passos (lista ou JSON array)")
    out = []
    for index, step in enumerate(steps):
        if isinstance(step, str):
            try:
                step = json.loads(step)
            except ValueError as exc:
                _fail("steps[%d]: JSON invalido: %s" % (index, exc))
        if not isinstance(step, dict) or "op" not in step:
            _fail('steps[%d]: esperado objeto com "op"' % index)
        out.append(step)
    if not out:
        _fail("steps: sequencia vazia")
    if len(out) > _MAX_STEPS:
        _fail("steps: maximo de %d passos por chamada" % _MAX_STEPS)
    return out


def _run_step(step: dict, index: int, hwnd: int) -> dict:
    op = str(step.get("op", "")).lower()
    if op == "wait":
        ms = int(step.get("ms", 0))
        if ms < 0 or ms > _MAX_STEP_MS:
            _fail("steps[%d].ms: 0..%d" % (index, _MAX_STEP_MS))
        time.sleep(ms / 1000.0)
        return {"op": op, "ms": ms}
    if op == "press":
        buttons = _coerce_buttons(step.get("buttons"))
        hold_ms = int(step.get("hold_ms", 80))
        gap_ms = int(step.get("gap_ms", _DEFAULT_STEP_GAP_MS))
        repeat = int(step.get("repeat", 1))
        sent = _do_press(buttons, hold_ms, gap_ms, repeat, hwnd)
        time.sleep(_DEFAULT_STEP_GAP_MS / 1000.0)
        return {"op": op, "sent": sent, "repeat": repeat}
    if op == "click":
        panel = _current_bottom_panel(hwnd)
        client_xy = touch_to_client(step.get("x"), step.get("y"), panel)
        click_client(hwnd, client_xy[0], client_xy[1], int(step.get("hold_ms", 60)))
        time.sleep(_DEFAULT_STEP_GAP_MS / 1000.0)
        return {
            "op": op,
            "touch": [int(step.get("x")), int(step.get("y"))],
            "client_xy": list(client_xy),
        }
    if op == "screenshot":
        shot = _capture_screen(step.get("screen", "both"), str(step.get("label", "")))
        return {"op": op, "path": shot["path"], "screen": shot["screen"]}
    if op in ("save_state", "load_state"):
        slot = int(step.get("slot", 1))
        _require_slot(slot)
        _state_key(op, slot)
        return {"op": op, "slot": slot}
    _fail('steps[%d]: op desconhecido %r (use wait/press/click/screenshot/'
          "save_state/load_state)" % (index, op))
    raise AssertionError  # pragma: no cover


def _current_bottom_panel(hwnd: int) -> dict:
    return _panels_for_window(hwnd)["bottom"]


def _require_slot(slot: int) -> int:
    slot = int(slot)
    if not 1 <= slot <= 8:
        _fail("slot: esperado 1..8 (savestates Shift+F1..F8 / F1..F8)")
    return slot


def _state_key(op: str, slot: int) -> None:
    key = VK_F1 + (slot - 1)
    if op == "save_state":
        send_chord([VK_SHIFT, key], hold_ms=80)
    else:
        send_key(key, hold_ms=80)
    time.sleep(_DEFAULT_STEP_GAP_MS / 1000.0)


# ---------------------------------------------------------------------------
# Registro das tools (chamado por server.py ao final da import)
# ---------------------------------------------------------------------------


def register_tools(mcp):
    """Registra tools ``emu_*`` + resource + prompt no servidor MCP."""

    @mcp.tool()
    def emu_status() -> dict:
        """Status do emulador: janela, painéis calculados, foco e keymap.

        REGRA: só declare tela validada com screenshot em reports/emu/;
        após cada ação (emu_press/emu_click) tire emu_screenshot antes de
        julgar. Fonte: emulador://regras (docs/REGRAS_AGENTE_JOGO.md).

        Returns:
            dict com {running, hwnd, title, focused, client, panels,
            layout_config, keymap, keymap_source, emulator_exe, ...}.
        """
        exe_exists = DEFAULT_EMULATOR_EXE.is_file()
        config_exists = DEFAULT_EMULATOR_CONFIG.is_file()
        keymap, source = load_keymap()
        payload = {
            "running": False,
            "hwnd": 0,
            "title": "",
            "focused": False,
            "client": None,
            "panels": None,
            "layout_config": load_layout_config() if config_exists else None,
            "keymap": keymap,
            "keymap_source": source,
            "emulator_exe": str(DEFAULT_EMULATOR_EXE),
            "emulator_exe_exists": exe_exists,
            "config_exists": config_exists,
            "reports_dir": str(_project_root() / "reports" / _SCREENSHOT_DIR),
        }
        hwnd = find_emulator_window()
        if not hwnd:
            return payload
        width, height = window_client_size(hwnd)
        payload.update(
            {
                "running": True,
                "hwnd": hwnd,
                "title": window_title(hwnd),
                "focused": is_foreground(hwnd),
                "client": {"width": width, "height": height},
            }
        )
        try:
            payload["layout_area"] = list(layout_area(hwnd))
            payload["panels"] = _panels_for_window(hwnd)
        except ValueError as exc:  # pragma: no cover - config incomum
            payload["panels_error"] = str(exc)
        return payload

    @mcp.tool()
    def emu_launch(rom: str = "", emu_exe: str = "") -> dict:
        """Abre o melonDS com a ROM traduzida (argumento posicional ``nds``).

        Se o emulador ja esta rodando, devolve already_running=true e NAO
        inicia outra instancia (manter uma unica janela = replay
        deterministico). A ROM deve existir (ex.: build/nds_sunburst_ptbr.nds
        gerado pelo ``build``); o ``melonDS.exe`` e buscado em
        DEFAULT_EMULATOR_EXE salvo em ``emu_exe``.

        REGRA: só declare tela validada com screenshot em reports/emu/;
        após cada ação (emu_press/emu_click) tire emu_screenshot antes de
        julgar. Fonte: emulador://regras (docs/REGRAS_AGENTE_JOGO.md).

        Arguments:
            rom: caminho da ROM .nds a carregar (recomendado: a de build/).
            emu_exe: caminho alternativo do melonDS.exe (opcional).

        Returns:
            dict com {already_running, started, pid, rom, window_found}.
        """
        existing = find_emulator_window()
        if existing:
            return {
                "already_running": True,
                "started": False,
                "hwnd": existing,
                "title": window_title(existing),
            }
        exe = Path(emu_exe.strip()) if str(emu_exe or "").strip() else DEFAULT_EMULATOR_EXE
        if not exe.is_file():
            _fail("melonDS.exe nao encontrado: %s" % exe)
        if not str(rom or "").strip():
            _fail(
                "rom: informe o caminho da ROM de build "
                "(ex.: build/nds_sunburst_ptbr.nds)"
            )
        rom_path = _server()._resolve_input_path(rom, "rom")  # noqa: SLF001
        if rom_path.suffix.lower() not in (".nds", ".zip", ".7z", ".rar"):
            _fail("rom: esperado arquivo .nds (recebido %s)" % rom_path.suffix)

        pid = launch_emulator(exe, rom_path)
        deadline = time.monotonic() + 15.0
        hwnd = 0
        while time.monotonic() < deadline:
            hwnd = find_emulator_window()
            if hwnd:
                break
            time.sleep(0.25)
        return {
            "already_running": False,
            "started": True,
            "pid": pid,
            "rom": str(rom_path),
            "window_found": bool(hwnd),
            "hwnd": hwnd,
        }

    @mcp.tool()
    def emu_focus() -> dict:
        """Traz a janela do melonDS para frente (input exige janela em foco).

        Chame antes de emu_press/emu_click quando a janela nao estiver em
        primeiro plano (emu_status mostra "focused").

        REGRA: só declare tela validada com screenshot em reports/emu/;
        após cada ação (emu_press/emu_click) tire emu_screenshot antes de
        julgar. Fonte: emulador://regras (docs/REGRAS_AGENTE_JOGO.md).

        Returns:
            dict com {hwnd, focused, title}.
        """
        hwnd = _require_window()
        ok = focus_window(hwnd)
        if not ok:
            _fail(
                "nao foi possivel focar a janela do melonDS (politica do "
                "Windows); clique na janela manualmente e rode emu_focus de novo"
            )
        return {"hwnd": hwnd, "focused": True, "title": window_title(hwnd)}

    @mcp.tool()
    def emu_screenshot(screen: str = "both", label: str = "") -> dict:
        """Captura a tela do melonDS e grava PNG em reports/emu/ (EVIDENCIA).

        screen="both" captura a janela inteira; "top"/"bottom" recortam o
        painel correspondente do DS. Depois de CADA acao (emu_press/
        emu_click) chame esta tool antes de julgar a tela — sem screenshot
        nao existe validacao (regra do docs/REGRAS_AGENTE_JOGO.md).

        Arguments:
            screen: "both" | "top" | "bottom".
            label: rotulo do arquivo (ex.: "menu_principal").

        Returns:
            dict com {path, width, height, screen, label, panels, note}.
        """
        return _capture_screen(screen, label)

    @mcp.tool()
    def emu_click(x: int, y: int, hold_ms: int = 60) -> dict:
        """Toque/stylus na tela INFERIOR do DS (0..255 x 0..191) via clique.

        O melonDS converte mouse em stylus automaticamente: o clique no
        quadrante do painel inferior vira toque na posicao correspondente.
        Coordenadas sao do DS (nao da janela); o mapeamento usa o painel
        calculado em emu_status. Apos o clique, tire emu_screenshot.

        Arguments:
            x: 0..255 (eixo horizontal da tela inferior).
            y: 0..191 (eixo vertical da tela inferior).
            hold_ms: tempo do pressionamento (arrastos usam valores maiores).

        Returns:
            dict com {touch, client_xy, panel}.
        """
        hwnd = _require_window()
        if not focus_window(hwnd):
            _fail("janela do melonDS sem foco — rode emu_focus antes")
        try:
            panel = _current_bottom_panel(hwnd)
            client_xy = touch_to_client(x, y, panel)
        except ValueError as exc:
            _fail(str(exc))
            raise AssertionError  # pragma: no cover
        click_client(hwnd, client_xy[0], client_xy[1], hold_ms)
        return {
            "touch": [int(x), int(y)],
            "client_xy": list(client_xy),
            "panel": panel,
        }

    @mcp.tool()
    def emu_press(
        buttons: list[str],
        hold_ms: int = 80,
        gap_ms: int = 120,
        repeat: int = 1,
    ) -> dict:
        """Pressiona botões do DS via teclado (binds do melonDS.toml).

        Botões: A, B, X, Y, L, R, START, SELECT, UP, DOWN, LEFT, RIGHT
        (padrao desta maquina: A=Z, B=X, X=C, Y=Y, L=Q, R=E, START=Enter,
        SELECT=Shift, setas=W/A/S/D). Exige janela em foco (emu_focus).
        Apos pressionar, tire emu_screenshot antes de julgar a tela.

        Arguments:
            buttons: lista de botões (ex.: ["A"] ou ["START"]).
            hold_ms: tempo segurando cada tecla.
            gap_ms: pausa entre teclas.
            repeat: quantas vezes repetir a sequencia.

        Returns:
            dict com {sent, repeat, buttons}.
        """
        names = _coerce_buttons(buttons)
        hwnd = _require_window()
        if not focus_window(hwnd):
            _fail("janela do melonDS sem foco — rode emu_focus antes")
        sent = _do_press(names, hold_ms, gap_ms, repeat, hwnd)
        return {"sent": sent, "repeat": max(1, int(repeat)), "buttons": names}

    @mcp.tool()
    def emu_wait(ms: int) -> dict:
        """Espera fixa em milissegundos (o jogo roda a ~60 fps).

        Use nas transicoes: 800-1500 ms entre telas, 400-700 ms entre falhas
        de dialogo, 2000-4000 ms no logo/boot. Depois sempre emu_screenshot.

        Arguments:
            ms: 0..30000.

        Returns:
            dict com {ms}.
        """
        ms = int(ms)
        if ms < 0 or ms > _MAX_STEP_MS:
            _fail("ms: esperado 0..%d" % _MAX_STEP_MS)
        time.sleep(ms / 1000.0)
        return {"ms": ms}

    @mcp.tool()
    def emu_play(steps) -> dict:
        """Roda uma SEQUENCIA de acoes com esperas fixas (jogar de uma vez).

        Executa passos na ordem — menos idas ao LLM e replay deterministico.
        Ops aceitos:
          {"op":"wait","ms":800}
          {"op":"press","buttons":["A"],"hold_ms":80,"repeat":1}
          {"op":"click","x":128,"y":96}            # tela inferior do DS
          {"op":"screenshot","label":"menu","screen":"both"}
          {"op":"save_state","slot":1} / {"op":"load_state","slot":1}
        Maximo 100 passos e 300 s por chamada; screenshots viram caminho em
        reports/emu/. Use savestates (slots) como checkpoints de replay.

        Arguments:
            steps: lista de passos ou JSON array (mesma forma).

        Returns:
            dict com {results, elapsed_ms, screenshots}.
        """
        prepared = _coerce_steps(steps)
        hwnd = _require_window()
        if not focus_window(hwnd):
            _fail("janela do melonDS sem foco — rode emu_focus antes")
        started = time.monotonic()
        results = []
        screenshots = []
        for index, step in enumerate(prepared):
            if (time.monotonic() - started) * 1000 > _MAX_TOTAL_MS:
                _fail("emu_play: tempo maximo de 300 s excedido no passo %d" % index)
            result = _run_step(step, index, hwnd)
            results.append(result)
            if result.get("op") == "screenshot":
                screenshots.append(result.get("path"))
        return {
            "results": results,
            "elapsed_ms": int((time.monotonic() - started) * 1000),
            "screenshots": screenshots,
        }

    @mcp.tool()
    def emu_state_save(slot: int = 1) -> dict:
        """Salva savestate (Shift+F1..Shift+F8) — checkpoint de replay.

        Use em pontos-chave (titulo, antes do dialogo, antes da batalha) e
        emu_state_load para reproduzir exatamente a mesma cena.

        REGRA: só declare tela validada com screenshot em reports/emu/.

        Arguments:
            slot: 1..8.

        Returns:
            dict com {slot, action:"save_state"}.
        """
        slot = _require_slot(slot)
        hwnd = _require_window()
        if not focus_window(hwnd):
            _fail("janela do melonDS sem foco — rode emu_focus antes")
        _state_key("save_state", slot)
        return {"slot": slot, "action": "save_state"}

    @mcp.tool()
    def emu_state_load(slot: int = 1) -> dict:
        """Carrega savestate (F1..F8) — reproduz a cena checkpointada.

        REGRA: só declare tela validada com screenshot em reports/emu/.

        Arguments:
            slot: 1..8.

        Returns:
            dict com {slot, action:"load_state"}.
        """
        slot = _require_slot(slot)
        hwnd = _require_window()
        if not focus_window(hwnd):
            _fail("janela do melonDS sem foco — rode emu_focus antes")
        _state_key("load_state", slot)
        return {"slot": slot, "action": "load_state"}

    # --- Resource: regras de traducao/gramatica/validacao em tela ---------

    @mcp.resource(
        "emulador://regras",
        description=(
            "Regras do agente para traduzir, jogar e validar a tela "
            "(docs/REGRAS_AGENTE_JOGO.md)"
        ),
    )
    def emulador_regras() -> str:
        """Le ``docs/REGRAS_AGENTE_JOGO.md`` (gramatica PT-BR + playbook)."""
        path = _project_root() / "docs" / "REGRAS_AGENTE_JOGO.md"
        if not path.is_file():
            _fail("regras nao encontradas: %s" % path)
        return path.read_text(encoding="utf-8")

    # --- Prompt: rodada de validacao em tela ------------------------------

    @mcp.prompt()
    def validar_tela(contexto: str = "") -> list:
        """Prompt de validacao em tela: regras + playbook + contexto.

        Monta as mensagens para o agente JOGAR o jogo e validar a traducao
        na tela (sem chamar LLM): mensagem 0 com as regras completas
        (``docs/REGRAS_AGENTE_JOGO.md``) e mensagem 1 com o contexto do
        dev (qual grupo/tela validar).

        Arguments:
            contexto: o que validar neste ciclo (ex.: "grupo 42-44, menu e
                dialogo"); opcional.

        Returns:
            lista de mensagens [{role, content: {type, text}}].
        """
        rules_path = _project_root() / "docs" / "REGRAS_AGENTE_JOGO.md"
        if not rules_path.is_file():
            _fail("regras nao encontradas: %s" % rules_path)
        rules = rules_path.read_text(encoding="utf-8")
        instructions = (
            "SISTEMA — validacao em tela do TradutorDGames:\n"
            "1. Voce VAI JOGAR o jogo no melonDS pelas tools emu_*.\n"
            "2. NUNCA declare tela validada sem screenshot em reports/emu/.\n"
            "3. Apos cada emu_press/emu_click, chame emu_screenshot antes de "
            "julgar.\n"
            "4. Siga as regras de traducao/gramatica e o playbook abaixo.\n\n"
            + rules
        )
        user = (
            "Contexto desta rodada: %s\n"
            "Fluxo: emu_status -> emu_focus -> emu_screenshot -> emu_play "
            "(playbook) -> emu_screenshot por tela -> relatorio de bugs com "
            "caminho do screenshot." % (contexto.strip() or "validacao geral")
        )
        return [
            {"role": "user", "content": {"type": "text", "text": instructions}},
            {"role": "user", "content": {"type": "text", "text": user}},
        ]

    return mcp
