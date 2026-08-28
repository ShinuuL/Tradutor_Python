# -*- mode: python ; coding: utf-8 -*-
"""One-file, console-enabled translation worker for Tauri externalBin."""

from pathlib import Path


SPECDIR = Path(SPEC).resolve().parent
PROJECT_ROOT = SPECDIR.parents[2]
SCRIPTS_DIR = PROJECT_ROOT / "translation_reference" / "scripts"
LIB_DIR = SCRIPTS_DIR / "lib"

a = Analysis(
    [str(SCRIPTS_DIR / "translate_game_text.py")],
    pathex=[str(SCRIPTS_DIR), str(LIB_DIR)],
    binaries=[],
    datas=[(str(LIB_DIR), "lib")],
    hiddenimports=[
        "cli_events",
        "appliers",
        "global_tm",
        "name_repair",
        "placeholders",
        "tm_db",
        "tm_store",
        "translation_engine",
        "adapters",
        "adapters.godot",
        "adapters.kirikiri",
        "adapters.renpy",
        "adapters.rpgmaker_vxace",
        "adapters.scanner_integration",
        "adapters.tyrano",
        "adapters.wolfrpg",
        "validators",
        "validators.base",
        "validators.godot_val",
        "validators.renpy_val",
        "validators.rpgmaker",
        "validators.tyrano_val",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[str(SPECDIR / "utf8_stdio_hook.py")],
    excludes=[],
    noarchive=False,
)

pyz = PYZ(a.pure)

# ``console=True`` keeps stdout/stderr available to Tauri's process supervisor.
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="translate_game_text",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=True,
    disable_windowed_traceback=False,
)
