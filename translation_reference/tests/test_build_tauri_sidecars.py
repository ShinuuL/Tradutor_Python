# -*- coding: utf-8 -*-
"""Contratos do pipeline PyInstaller exclusivo dos sidecars Tauri."""

import sys
from pathlib import Path

import pytest


HERE = Path(__file__).resolve().parent
BUILD_DIR = HERE.parent / "build"
if str(BUILD_DIR) not in sys.path:
    sys.path.insert(0, str(BUILD_DIR))

from build_tauri_sidecars import (  # noqa: E402
    PROJECT_ROOT,
    build_pyinstaller_command,
    copy_sidecar,
    resolve_target_triple,
    resolve_targets,
    sidecar_filename,
)


TARGET_TRIPLE = "x86_64-pc-windows-msvc"


def test_resolve_all_targets_in_worker_order():
    assert resolve_targets("all") == (
        "extract_non_english_text",
        "translate_game_text",
    )


def test_resolve_target_triple_accepts_the_windows_x64_sidecar_target():
    assert resolve_target_triple(TARGET_TRIPLE) == TARGET_TRIPLE


def test_sidecar_name_contains_windows_target_triple():
    assert sidecar_filename("translate_game_text", TARGET_TRIPLE) == (
        "translate_game_text-x86_64-pc-windows-msvc.exe"
    )


def test_unknown_target_is_rejected_before_building():
    with pytest.raises(ValueError, match="Target desconhecido"):
        resolve_targets("unknown")


def test_unknown_target_triple_is_rejected_before_building():
    with pytest.raises(ValueError, match="Target triple nao suportado"):
        resolve_target_triple("aarch64-pc-windows-msvc")


def test_pyinstaller_command_uses_current_python_and_argument_list(tmp_path):
    spec_path = tmp_path / "extract_sidecar.spec"
    dist_path = tmp_path / "dist"
    work_path = tmp_path / "work"

    command = build_pyinstaller_command(spec_path, dist_path, work_path)

    assert command == [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--distpath",
        str(dist_path),
        "--workpath",
        str(work_path),
        str(spec_path),
    ]
    assert isinstance(command, list)
    assert PROJECT_ROOT.is_dir()


def test_copy_sidecar_requires_generated_executable_and_adds_target_suffix(tmp_path):
    generated = tmp_path / "dist" / "extract_non_english_text.exe"
    generated.parent.mkdir()
    generated.write_bytes(b"sidecar")
    binaries_dir = tmp_path / "desktop" / "src-tauri" / "binaries"

    destination = copy_sidecar(
        generated,
        "extract_non_english_text",
        TARGET_TRIPLE,
        binaries_dir,
    )

    assert destination == binaries_dir / (
        "extract_non_english_text-x86_64-pc-windows-msvc.exe"
    )
    assert destination.read_bytes() == b"sidecar"
