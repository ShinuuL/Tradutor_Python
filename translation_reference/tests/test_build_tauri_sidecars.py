# -*- coding: utf-8 -*-
"""Contratos do pipeline PyInstaller exclusivo dos sidecars Tauri."""

import sys
import subprocess
from pathlib import Path
from unittest.mock import Mock

import pytest


HERE = Path(__file__).resolve().parent
BUILD_DIR = HERE.parent / "build"
if str(BUILD_DIR) not in sys.path:
    sys.path.insert(0, str(BUILD_DIR))

import build_tauri_sidecars as sidecars  # noqa: E402

from build_tauri_sidecars import (  # noqa: E402
    PROJECT_ROOT,
    build_pyinstaller_command,
    copy_sidecar,
    resolve_target_triple,
    resolve_targets,
    sidecar_filename,
    validate_windows_x64_host,
    verify_windows_x64_executable,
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


def test_build_host_must_be_windows_x64(monkeypatch):
    monkeypatch.setattr(sidecars.sys, "platform", "linux")
    with pytest.raises(RuntimeError, match="Windows x64"):
        validate_windows_x64_host()


def test_verify_windows_x64_executable_rejects_non_amd64_pe(tmp_path):
    executable = tmp_path / "worker.exe"
    header = bytearray(64)
    header[:2] = b"MZ"
    header[60:64] = (64).to_bytes(4, "little")
    executable.write_bytes(bytes(header) + b"PE\x00\x00" + b"\x4c\x01")

    with pytest.raises(RuntimeError, match="PE AMD64"):
        verify_windows_x64_executable(executable)


def test_verify_windows_x64_executable_accepts_amd64_pe(tmp_path):
    executable = tmp_path / "worker.exe"
    header = bytearray(64)
    header[:2] = b"MZ"
    header[60:64] = (64).to_bytes(4, "little")
    executable.write_bytes(bytes(header) + b"PE\x00\x00" + b"\x64\x86")

    verify_windows_x64_executable(executable)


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


def test_specs_use_onefile_console_utf8_runtime_hook_and_worker_paths():
    expected_imports = {
        "extract_sidecar.spec": ("cli_events", "adapters.scanner_integration"),
        "translate_sidecar.spec": (
            "cli_events",
            "translation_engine",
            "adapters.rpgmaker_vxace",
            "validators.renpy_val",
        ),
    }
    for spec_name, imports in expected_imports.items():
        source = (BUILD_DIR / "tauri" / spec_name).read_text(encoding="utf-8")
        assert "console=True" in source
        assert "COLLECT(" not in source
        assert "utf8_stdio_hook.py" in source
        assert "pathex=[str(SCRIPTS_DIR), str(LIB_DIR)]" in source
        for module_name in imports:
            assert '"%s"' % module_name in source


@pytest.mark.skipif(
    sys.platform != "win32"
    or not (PROJECT_ROOT / "desktop" / "src-tauri" / "binaries").is_dir(),
    reason="Smoke requer sidecars Windows x64 ja gerados.",
)
def test_built_sidecars_show_help_on_windows_x64():
    binaries_dir = PROJECT_ROOT / "desktop" / "src-tauri" / "binaries"
    for executable_name in (
        "extract_non_english_text-x86_64-pc-windows-msvc.exe",
        "translate_game_text-x86_64-pc-windows-msvc.exe",
    ):
        executable = binaries_dir / executable_name
        assert executable.is_file(), "Sidecar ausente: %s" % executable
        result = subprocess.run(
            [str(executable), "--help"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            check=False,
            encoding="utf-8",
            text=True,
        )
        assert result.returncode == 0, result.stderr


def test_build_sidecar_invokes_pyinstaller_without_shell(monkeypatch, tmp_path):
    spec_path = tmp_path / "worker.spec"
    spec_path.write_text("# test", encoding="utf-8")
    dist_dir = tmp_path / "dist with spaces"
    work_dir = tmp_path / "work"
    binaries_dir = tmp_path / "binaries"
    generated = dist_dir / "extract_non_english_text.exe"
    generated.parent.mkdir()
    header = bytearray(64)
    header[:2] = b"MZ"
    header[60:64] = (64).to_bytes(4, "little")
    generated.write_bytes(bytes(header) + b"PE\x00\x00" + b"\x64\x86")
    run = Mock(return_value=Mock(returncode=0))
    monkeypatch.setattr(sidecars, "TAURI_DIST_DIR", dist_dir)
    monkeypatch.setattr(sidecars, "TAURI_WORK_DIR", work_dir)
    monkeypatch.setattr(sidecars, "TAURI_BINARIES_DIR", binaries_dir)
    monkeypatch.setitem(sidecars.SIDECAR_SPECS, "extract_non_english_text", spec_path)
    monkeypatch.setattr(sidecars, "validate_windows_x64_host", lambda: None)
    monkeypatch.setattr(sidecars.subprocess, "run", run)

    destination = sidecars.build_sidecar("extract_non_english_text", TARGET_TRIPLE)

    command = run.call_args.args[0]
    assert isinstance(command, list)
    assert str(spec_path) in command
    assert run.call_args.kwargs == {"cwd": str(PROJECT_ROOT), "check": False}
    assert destination.is_file()
