# -*- coding: utf-8 -*-
"""Build the Python workers consumed as Tauri sidecars on Windows x64."""

import argparse
import shutil
import subprocess
import sys
from pathlib import Path


BUILD_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = BUILD_DIR.parents[1]
TAURI_SPEC_DIR = BUILD_DIR / "tauri"
TAURI_DIST_DIR = PROJECT_ROOT / "desktop" / "dist" / "tauri-sidecars"
TAURI_WORK_DIR = PROJECT_ROOT / "desktop" / "dist" / "pyinstaller-work"
TAURI_BINARIES_DIR = PROJECT_ROOT / "desktop" / "src-tauri" / "binaries"

WINDOWS_X64_TARGET_TRIPLE = "x86_64-pc-windows-msvc"
SUPPORTED_TARGET_TRIPLES = frozenset({WINDOWS_X64_TARGET_TRIPLE})
SIDECAR_TARGETS = {
    "extract": "extract_non_english_text",
    "translate": "translate_game_text",
}
SIDECAR_ORDER = tuple(SIDECAR_TARGETS.values())
SIDECAR_SPECS = {
    "extract_non_english_text": TAURI_SPEC_DIR / "extract_sidecar.spec",
    "translate_game_text": TAURI_SPEC_DIR / "translate_sidecar.spec",
}


def resolve_targets(target):
    """Return the ordered worker names selected by a user-facing target."""
    if target == "all":
        return SIDECAR_ORDER
    try:
        return (SIDECAR_TARGETS[target],)
    except KeyError as error:
        raise ValueError("Target desconhecido: %s" % target) from error


def resolve_target_triple(target_triple):
    """Validate the only Tauri sidecar platform supported by this build."""
    if target_triple not in SUPPORTED_TARGET_TRIPLES:
        raise ValueError("Target triple nao suportado: %s" % target_triple)
    return target_triple


def sidecar_filename(sidecar_name, target_triple):
    """Return the filename Tauri expects for an external Windows binary."""
    if sidecar_name not in SIDECAR_SPECS:
        raise ValueError("Sidecar desconhecido: %s" % sidecar_name)
    return "%s-%s.exe" % (sidecar_name, resolve_target_triple(target_triple))


def build_pyinstaller_command(spec_path, dist_path, work_path):
    """Build a PyInstaller invocation as arguments, never through a shell."""
    return [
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


def copy_sidecar(generated_executable, sidecar_name, target_triple, binaries_dir):
    """Copy a verified PyInstaller executable to Tauri's externalBin path."""
    generated_executable = Path(generated_executable)
    if not generated_executable.is_file():
        raise FileNotFoundError(
            "Executavel PyInstaller nao encontrado: %s" % generated_executable
        )

    binaries_dir = Path(binaries_dir)
    binaries_dir.mkdir(parents=True, exist_ok=True)
    destination = binaries_dir / sidecar_filename(sidecar_name, target_triple)
    shutil.copy2(generated_executable, destination)
    return destination


def build_sidecar(sidecar_name, target_triple):
    """Build, verify, and install one worker binary for Tauri."""
    target_triple = resolve_target_triple(target_triple)
    try:
        spec_path = SIDECAR_SPECS[sidecar_name]
    except KeyError as error:
        raise ValueError("Sidecar desconhecido: %s" % sidecar_name) from error
    if not spec_path.is_file():
        raise FileNotFoundError("Spec PyInstaller nao encontrada: %s" % spec_path)

    command = build_pyinstaller_command(
        spec_path,
        TAURI_DIST_DIR,
        TAURI_WORK_DIR / sidecar_name,
    )
    result = subprocess.run(command, cwd=str(PROJECT_ROOT), check=False)
    if result.returncode != 0:
        raise RuntimeError(
            "PyInstaller falhou para %s (codigo %s)"
            % (sidecar_name, result.returncode)
        )

    generated_executable = TAURI_DIST_DIR / (sidecar_name + ".exe")
    destination = copy_sidecar(
        generated_executable,
        sidecar_name,
        target_triple,
        TAURI_BINARIES_DIR,
    )
    print("[tauri-sidecars] %s" % destination)
    return destination


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="Gera os workers Python usados como sidecars externos do Tauri."
    )
    parser.add_argument(
        "--target",
        required=True,
        choices=("all", *SIDECAR_TARGETS),
        help="Sidecar a gerar: extract, translate ou all.",
    )
    parser.add_argument(
        "--target-triple",
        required=True,
        help="Target triple exigido pelo Tauri externalBin.",
    )
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    try:
        target_triple = resolve_target_triple(args.target_triple)
        targets = resolve_targets(args.target)
        for sidecar_name in targets:
            build_sidecar(sidecar_name, target_triple)
    except (FileNotFoundError, RuntimeError, ValueError) as error:
        print("[tauri-sidecars] ERRO: %s" % error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
