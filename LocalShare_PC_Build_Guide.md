# LocalShare Build Guide

This guide covers building the Windows installer and, separately, the Ubuntu
Debian package from the project root. The application requires Python 3.10 or
newer. The Windows release build uses Python 3.14; the Ubuntu build uses the
distribution Python that matches its GTK/PyGObject packages.

## Windows installer

### Prerequisites

- 64-bit Windows 10 or Windows 11.
- Python 3.10 or newer and the Python Launcher (`py`). Python 3.14 is used for
  the documented release build.
- Inno Setup 7 (Inno Setup 6 is also supported).
- Microsoft's **Evergreen Standalone Installer**, x64, saved as
  `installer\prerequisites\MicrosoftEdgeWebView2RuntimeInstallerX64.exe`.
  Download it from [Microsoft's WebView2 page](https://developer.microsoft.com/microsoft-edge/webview2/).
  The build verifies its Authenticode signature and will reject an invalid or
  non-Microsoft signature.

### Build

Open PowerShell in the folder containing `build_windows_release.ps1`, then run:

```powershell
py -3.14 --version
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\build_windows_release.ps1 -PythonVersion "-3.14" -SkipTests
```

The project requires Python 3.10+, and `-PythonVersion` can select another
installed Python 3 release at or above that minimum. `-SkipTests` is used
because the curated repository does not include the separate test suite. In a
full source checkout that contains both test files, omit `-SkipTests` to run
the integration and packaging checks during the build.

The script installs the Python dependencies, builds the application with
PyInstaller, and compiles the Inno Setup installer. It stops if a prerequisite
or build step fails.

Confirm the outputs:

```powershell
Get-Item ".\dist\LocalShare.exe", ".\dist\installer\LocalShare-Setup.exe" |
    Select-Object Name, Length, LastWriteTime
```

Distribute `dist\installer\LocalShare-Setup.exe`. It contains the signed
WebView2 standalone installer so LocalShare can be installed without an
internet connection. Test offline installation on a clean Windows x64 machine
where WebView2 is not already installed before treating that path as verified.

### Common Windows build issues

- **Python selector not found:** check `py -0p`; pass a version selector such
  as `-PythonVersion "-3.14"` for an installed Python 3.10 or newer.
- **WebView2 prerequisite missing:** download Microsoft's Evergreen Standalone
  x64 installer and save it at the exact path above.
- **Signature check fails:** download the file again from Microsoft's official
  page. Do not bypass signature verification.
- **Inno Setup not found:** install Inno Setup 7 or pass
  `-InnoCompiler "C:\path\to\ISCC.exe"`.

## Ubuntu 24.04 Debian package

Build Linux on Linux; PyInstaller does not cross-compile from Windows. The
system Python must be 3.10 or newer. On Ubuntu 24.04 it is Python 3.12, which
matches the distribution's GTK/PyGObject bindings.

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-gi python3-gi-cairo \
  gir1.2-gtk-3.0 gir1.2-webkit2-4.1 gcc pkg-config \
  libcairo2-dev libgirepository1.0-dev dpkg-dev

python3 --version
python3 -m venv --system-site-packages .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt pyinstaller
python build_executable.py
bash build_linux_deb.sh
```

The Debian package is created at `dist/localshare_1.0.0_amd64.deb`. Its GTK
and WebKit2GTK runtime libraries remain system dependencies.

## GitHub Releases

The GitHub Actions workflow builds the Windows installer and Ubuntu `.deb` on
their respective native runners. Configure the repository Actions variable
`WEBVIEW2_STANDALONE_URL` with the Microsoft-hosted standalone x64 installer
URL. Pushing a `v*` tag triggers a release containing
`LocalShare-Setup.exe` and the `.deb`; the generated release binaries are not
stored in the source checkout.
