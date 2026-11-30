#!/usr/bin/env python3
"""Build the LocalShare desktop executable for the current operating system.

Windows: creates dist/LocalShare.exe, which is then wrapped by Inno Setup.
Linux/macOS: creates the native executable for that operating system.
PyInstaller cannot cross-compile between operating systems.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "localshare.py"
ASSETS = ROOT / "localshare_assets"
ICON_BY_PLATFORM = {
    "win32": ASSETS / "localshare.ico",
    "darwin": ASSETS / "localshare.icns",
    "linux": None,
}


def main() -> int:
    if sys.version_info < (3, 10):
        raise SystemExit("Python 3.10 or later is required.")
    if not SOURCE.is_file():
        raise SystemExit(f"Cannot find {SOURCE.name} next to this script")
    try:
        import webview  # noqa: F401
    except ImportError as exc:
        raise SystemExit("pywebview is required. Install the platform dependencies in requirements.txt.") from exc

    platform_key = "win32" if sys.platform == "win32" else "darwin" if sys.platform == "darwin" else "linux"
    icon = ICON_BY_PLATFORM[platform_key]
    if icon is not None and not icon.is_file():
        raise SystemExit(f"Missing application icon: {icon}")

    command = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--clean", "--onefile",
        "--name", "LocalShare",
        "--collect-all", "qrcode",
        "--collect-all", "webview",
        "--hidden-import", "psutil",
    ]
    # Bundle platform icon files so the native WebView window can use the logo.
    data_separator = ";" if sys.platform == "win32" else ":"
    command.extend(["--add-data", f"{ASSETS}{data_separator}localshare_assets"])

    if sys.platform == "win32":
        # The desktop WebView is the visible UI; no console window is created.
        command.extend([
            "--windowed",
            "--collect-all", "pythonnet",
            "--collect-all", "clr_loader",
            "--hidden-import", "webview.platforms.edgechromium",
            "--hidden-import", "webview.platforms.winforms",
        ])
    elif sys.platform == "darwin":
        command.append("--windowed")

    if icon is not None:
        command.extend(["--icon", str(icon)])
    command.append(str(SOURCE))
    print(f"Building LocalShare for {sys.platform}")
    print("Command:", " ".join(command))
    return subprocess.call(command, cwd=ROOT)


if __name__ == "__main__":
    raise SystemExit(main())
