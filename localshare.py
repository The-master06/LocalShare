#!/usr/bin/env python3
"""LocalShare — lightweight local-network file sharing.

Guests use a browser on the same Wi-Fi network or hotspot to browse and
download files from the host and upload files to a separate receiving folder.

Dependencies: qrcode (required); psutil (optional, improves interface detection)
Install: python -m pip install -r requirements.txt

The local HTTP session is intended for trusted local networks; HTTP is not encrypted.

Environment variables (all optional):
  LOCALSHARE_PORT          server port (default 8000)
  LOCALSHARE_HOST_IP       host IPv4 address to advertise (skips auto-detection prompt default)
  LOCALSHARE_RECEIVE_DIR   receiving folder
  LOCALSHARE_QR_MODE       auto | wide | half | none   (terminal QR rendering, see print_terminal_qr)
  LOCALSHARE_TERM_COLUMNS  force the terminal width used by the auto QR mode chooser
  LOCALSHARE_MODE          host (default: browser host panel) | terminal (classic menu)
  LOCALSHARE_AUTO_STOP_MINUTES  default auto-stop time for terminal mode
  LOCALSHARE_SETTINGS      path of the remembered-settings file (default ~/.localshare/settings.json)
"""

from __future__ import annotations

import base64
import collections
import errno
import html
import http.server
import importlib
import io
import ipaddress
import json
import mimetypes
import os
import re
import secrets
import shutil
import socket
import socketserver
import struct
import sys
import threading
import time
import urllib.parse
import webbrowser
import zlib
from pathlib import Path
from typing import Optional

try:
    psutil = importlib.import_module("psutil")
except ImportError:  # optional: only used to list network interfaces; a routing probe is the fallback
    psutil = None

try:
    import qrcode
except ImportError as exc:  # pragma: no cover - environment dependent
    raise SystemExit("Missing dependency 'qrcode'. Install it with: python -m pip install qrcode") from exc


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
PORT = int(os.environ.get("LOCALSHARE_PORT", "8000"))
CHUNK_SIZE = 64 * 1024
UPLOAD_CHUNK_BYTES = 4 * 1024 * 1024
MAX_UPLOAD_BYTES = 20 * 1024 * 1024 * 1024  # 20 GiB safety ceiling for this prototype
SERVER_BIND = "0.0.0.0"

SESSION_ID_BYTES = 24                      # token_urlsafe(24) -> 32 URL-safe characters (192 bits)
PIN_DIGITS = 6
GUEST_SESSION_SECONDS = 12 * 60 * 60
PIN_WINDOW_SECONDS = 5 * 60
MAX_PIN_FAILURES_PER_IP = 10
MAX_PIN_FAILURES_GLOBAL = 60               # across all addresses, same window
MAX_LOGIN_BODY_BYTES = 1024
MAX_CONCURRENT_UPLOADS_PER_GUEST = 3
MAX_CONCURRENT_DOWNLOADS_PER_GUEST = 3
ZIP_MAX_BYTES = 4 * 1024 ** 3 - 16 * 1024 ** 2   # classic (non-ZIP64) ZIP limit, with headroom
ZIP_MAX_ENTRIES = 5000
FAVICON_PNG_B64 = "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"
JOIN_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"   # no I, L, O, 0, 1: easy to read aloud and type
JOIN_CODE_LENGTH = 8
MAX_AUTO_STOP_MINUTES = 24 * 60
SOCKET_TIMEOUT_SECONDS = 120               # idle time allowed on a connection before it is dropped
MAX_FILENAME_BYTES = 200                   # leaves room for the "_<n>" collision suffix under 255

# Terminal QR rendering
QR_BORDER_WIDE = 2                         # Phase 1 value
QR_BORDER_HALF = 4                         # full QR-specification quiet zone
QR_WIDE_MAX_COLUMNS = 60                   # Pydroid 3 portrait terminal is ~63 columns wide
ANSI_DARK, ANSI_LIGHT, ANSI_MIXED, ANSI_RESET = "\033[40m", "\033[47m", "\033[30;47m", "\033[0m"


RECEIVE_FOLDER_NAME = "LocalShare_Received"
ANDROID_DOWNLOAD_CANDIDATES = (Path("/storage/emulated/0/Download"), Path("/sdcard/Download"))


def _xdg_downloads_directory() -> Optional[Path]:
    """Linux: honour the user's configured Downloads folder (XDG user-dirs), if any."""
    configured = os.environ.get("XDG_DOWNLOAD_DIR")
    if not configured:
        config_file = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "user-dirs.dirs"
        try:
            for line in config_file.read_text(encoding="utf-8").splitlines():
                match = re.match(r'\s*XDG_DOWNLOAD_DIR\s*=\s*"?([^"\n]+)"?', line)
                if match:
                    configured = match.group(1)
                    break
        except OSError:
            return None
    if not configured:
        return None
    return Path(configured.replace("$HOME", str(Path.home()))).expanduser()


def get_downloads_directory() -> Path:
    """The device's Downloads folder: Android shared storage, Linux XDG, or ~/Downloads (Windows/macOS)."""
    for candidate in ANDROID_DOWNLOAD_CANDIDATES:
        if candidate.is_dir():
            return candidate
    xdg = _xdg_downloads_directory()
    if xdg is not None and xdg.is_dir():
        return xdg
    return Path.home() / "Downloads"


def get_receive_directory() -> Path:
    """Default upload destination: <Downloads>/LocalShare_Received (LOCALSHARE_RECEIVE_DIR overrides)."""
    configured = os.environ.get("LOCALSHARE_RECEIVE_DIR")
    if configured:
        return Path(configured).expanduser()
    return get_downloads_directory() / RECEIVE_FOLDER_NAME


def prepare_receive_directory(path: Path) -> Path:
    """Create the folder if needed and prove it is writable. Raises OSError on failure."""
    path.mkdir(parents=True, exist_ok=True)
    path = path.resolve()
    if not path.is_dir():
        raise OSError("Path is not a directory")
    probe = path / f".localshare_write_test_{secrets.token_hex(4)}"
    with probe.open("xb"):
        pass
    probe.unlink()
    return path


RECEIVE_DIR = get_receive_directory()


# ---------------------------------------------------------------------------
# Networking helpers
# ---------------------------------------------------------------------------
_VIRTUAL_IFACE_PREFIXES = ("lo", "tun", "tap", "ppp", "wg", "utun", "docker", "veth", "br-", "vmnet", "vbox", "dummy")
_IFACE_PRIORITY = ("wlan", "ap", "swlan", "wifi", "eth", "en")


def list_candidate_ips() -> list[tuple[str, str]]:
    """Return (interface, IPv4) pairs that could plausibly be reached by guests."""
    if psutil is None:
        return []
    try:
        interfaces = psutil.net_if_addrs()
    except Exception as exc:  # psutil may be denied netlink access on newer Android versions
        print(f"[Network] Could not inspect interfaces: {exc}")
        return []

    found: list[tuple[str, str]] = []
    for iface, addresses in interfaces.items():
        if iface.lower().startswith(_VIRTUAL_IFACE_PREFIXES):
            continue
        for address in addresses:
            if address.family != socket.AF_INET:
                continue
            if address.address.startswith(("127.", "169.254.")):
                continue
            found.append((iface, address.address))

    def rank(item: tuple[str, str]) -> int:
        name = item[0].lower()
        for position, prefix in enumerate(_IFACE_PRIORITY):
            if name.startswith(prefix):
                return position
        return len(_IFACE_PRIORITY)

    return sorted(found, key=rank)


def get_best_local_ip() -> Optional[str]:
    """Prefer Wi-Fi/hotspot IPv4 interfaces, then use the routing fallback.

    Caveat: the routing fallback returns the address of whichever interface owns the
    default route. With a VPN active that is the VPN tunnel address, which other devices
    on the Wi-Fi cannot reach — main() therefore asks the host to confirm the address.
    """
    candidates = list_candidate_ips()
    if candidates:
        return candidates[0][1]

    # UDP connect selects the outbound interface; it does not send application data.
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect(("8.8.8.8", 80))
        candidate = probe.getsockname()[0]
        return candidate if candidate and not candidate.startswith("127.") else None
    except OSError:
        return None
    finally:
        probe.close()


def validate_host_ip(value: str) -> str:
    """Validate an explicitly supplied IPv4 host address."""
    try:
        address = ipaddress.ip_address(value)
    except ValueError as exc:
        raise ValueError(f"Invalid IP address: {value}") from exc
    if address.version != 4:
        raise ValueError("LocalShare currently expects an IPv4 address")
    return str(address)


def format_bytes(size_bytes: int) -> str:
    """Format a byte count using binary units."""
    value = float(size_bytes)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{value:.1f} {unit}" if unit != "B" else f"{int(value)} B"
        value /= 1024
    return f"{value:.2f} TB"


# ---------------------------------------------------------------------------
# Folder selection (terminal)
# ---------------------------------------------------------------------------
def get_subfolders(folder: Path) -> list[Path]:
    """Return visible immediate subdirectories in case-insensitive order."""
    try:
        return sorted(
            (item for item in folder.iterdir() if item.is_dir() and not item.name.startswith(".")),
            key=lambda item: item.name.casefold(),
        )
    except OSError:
        return []


def navigate_and_select_folder(start_dir: Path) -> Path:
    """Interactive terminal directory browser with back navigation."""
    history: list[Path] = []
    current = start_dir.expanduser().resolve()

    while True:
        subfolders = get_subfolders(current)
        print(f"\n=== Current: {current} ===")
        print(f"  [0] >> Share THIS folder ({current.name or current}) <<")
        for index, subfolder in enumerate(subfolders, start=1):
            print(f"  [{index}] {subfolder.name}/")
        if history:
            print("  [b] .. Go back")
        print("  [q] Exit")

        choice = input("\nChoose option: ").strip().lower()
        if choice == "0":
            return current
        if choice == "b" and history:
            current = history.pop()
        elif choice == "q":
            raise SystemExit(0)
        elif choice.isdigit() and 1 <= int(choice) <= len(subfolders):
            history.append(current)
            current = subfolders[int(choice) - 1].resolve()
        else:
            print("Invalid choice, try again.")


# ---------------------------------------------------------------------------
# QR rendering
# ---------------------------------------------------------------------------
def build_qr_matrix(url: str, border: int) -> tuple[int, list[list[bool]]]:
    """Return (QR version, module matrix including `border` light modules on every side)."""
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=1, border=border)
    qr.add_data(url)
    qr.make(fit=True)
    return qr.version, [[bool(cell) for cell in row] for row in qr.get_matrix()]


def render_qr_wide(matrix: list[list[bool]]) -> list[str]:
    """Phase 1 style: one module = two space characters with an ANSI background colour.

    Two columns per module compensate for terminal cells being about twice as tall as
    wide, so modules stay square. Cost: the QR is (modules + 2*border) * 2 columns wide.
    """
    return ["".join(f"{ANSI_DARK if cell else ANSI_LIGHT}  " for cell in row) + ANSI_RESET for row in matrix]


def render_qr_half(matrix: list[list[bool]]) -> list[str]:
    """Compact style: one module = one column, two module rows per text line.

    A terminal cell is ~1:2 (width:height), so stacking two modules vertically in one cell
    gives square modules at half the width of the wide renderer. Each cell sets both a
    foreground and a background colour, so every cell is fully painted.
    """
    width = len(matrix[0])
    rows = matrix + [[False] * width] if len(matrix) % 2 else matrix
    lines: list[str] = []
    for y in range(0, len(rows), 2):
        parts: list[str] = []
        for top, bottom in zip(rows[y], rows[y + 1]):
            if top and bottom:
                parts.append(f"{ANSI_DARK} ")
            elif top:
                parts.append(f"{ANSI_MIXED}\u2580")   # upper half block
            elif bottom:
                parts.append(f"{ANSI_MIXED}\u2584")   # lower half block
            else:
                parts.append(f"{ANSI_LIGHT} ")
        lines.append("".join(parts) + ANSI_RESET)
    return lines


def choose_qr_mode(modules_with_wide_border: int, requested: str, terminal_columns: int) -> str:
    """Pick 'wide' only when it provably fits; otherwise 'half'.

    The width is capped at QR_WIDE_MAX_COLUMNS because Pydroid 3 has no real TTY, so the
    reported width is usually just the 80-column default and cannot be trusted.
    """
    if requested in ("wide", "half", "none"):
        return requested
    wide_columns = modules_with_wide_border * 2
    return "wide" if wide_columns <= min(QR_WIDE_MAX_COLUMNS, terminal_columns) else "half"


def render_terminal_qr(url: str, requested: str = "auto", terminal_columns: int = 80) -> tuple[str, list[str], str]:
    """Return (mode used, text lines, one-line description). Pure function, easy to test."""
    version, wide_matrix = build_qr_matrix(url, QR_BORDER_WIDE)
    modules = len(wide_matrix) - 2 * QR_BORDER_WIDE
    mode = choose_qr_mode(len(wide_matrix), requested, terminal_columns)
    if mode == "none":
        return mode, [], f"QR version {version} ({modules}x{modules} modules); terminal QR disabled"
    if mode == "wide":
        lines = render_qr_wide(wide_matrix)
        columns = len(wide_matrix) * 2
    else:
        _, half_matrix = build_qr_matrix(url, QR_BORDER_HALF)
        lines = render_qr_half(half_matrix)
        columns = len(half_matrix)
    return mode, lines, f"QR version {version} ({modules}x{modules} modules), {mode} rendering, {columns} columns wide"


def print_terminal_qr(url: str) -> None:
    """Print the session QR using a renderer that fits the terminal."""
    if sys.platform == "win32":
        os.system("")  # enables ANSI escape processing in the Windows console
    requested = os.environ.get("LOCALSHARE_QR_MODE", "auto").strip().lower()
    try:
        columns = int(os.environ.get("LOCALSHARE_TERM_COLUMNS") or shutil.get_terminal_size(fallback=(80, 24)).columns)
    except ValueError:
        columns = 80

    mode, lines, description = render_terminal_qr(url, requested, columns)
    print(f"[QR] {description}")
    if not lines:
        return
    print()
    try:
        print("\n".join(lines))
    except UnicodeEncodeError:
        print("[QR] Terminal cannot print block characters; falling back to wide rendering.")
        _, wide_matrix = build_qr_matrix(url, QR_BORDER_WIDE)
        print("\n".join(render_qr_wide(wide_matrix)))
    print()


def build_qr_svg(url: str) -> str:
    """Dependency-free SVG QR (crisp at any size) for the host-only /host/qr page."""
    _, matrix = build_qr_matrix(url, QR_BORDER_HALF)
    size = len(matrix)
    runs: list[str] = []
    for y, row in enumerate(matrix):
        x = 0
        while x < size:
            if row[x]:
                start = x
                while x < size and row[x]:
                    x += 1
                runs.append(f"M{start} {y}h{x - start}v1h-{x - start}z")
            else:
                x += 1
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {size} {size}" shape-rendering="crispEdges" '
        f'role="img" aria-label="LocalShare session QR code"><rect width="{size}" height="{size}" fill="#fff"/>'
        f'<path fill="#000" d="{"".join(runs)}"/></svg>'
    )


# ---------------------------------------------------------------------------
# Filename handling
# ---------------------------------------------------------------------------
_INVALID_NAME_CHARS = re.compile(r'[<>:"|?*\x00-\x1f\x7f]')
_WINDOWS_RESERVED = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}


def sanitize_filename(raw_name: str) -> Optional[str]:
    """Reduce a client-supplied name to a safe single path component, or None if unusable."""
    name = raw_name.replace("\\", "/").split("/")[-1].strip()
    name = _INVALID_NAME_CHARS.sub("_", name).rstrip(" .")
    if not name or name in (".", ".."):
        return None
    if name.startswith("."):
        name = "_" + name          # never create hidden files in the receiving folder
    path = Path(name)
    stem, suffix = path.stem, path.suffix
    if stem.lower() in _WINDOWS_RESERVED:
        stem = "_" + stem
    while len((stem + suffix).encode("utf-8")) > MAX_FILENAME_BYTES and len(stem) > 1:
        stem = stem[:-1]
    return stem + suffix


class TransferLimiter:
    """Thread-safe per-key counter that caps simultaneous transfers (non-blocking)."""

    def __init__(self, limit: int) -> None:
        self._limit = limit
        self._active: dict[str, int] = {}
        self._lock = threading.Lock()

    def acquire(self, key: str) -> bool:
        with self._lock:
            count = self._active.get(key, 0)
            if count >= self._limit:
                return False
            self._active[key] = count + 1
            return True

    def release(self, key: str) -> None:
        with self._lock:
            count = self._active.get(key, 0) - 1
            if count > 0:
                self._active[key] = count
            else:
                self._active.pop(key, None)


# ---------------------------------------------------------------------------
# ZIP streaming: "stored" entries, exact size known up front, seekable by byte range
# ---------------------------------------------------------------------------
def _dos_datetime(mtime: float) -> tuple[int, int]:
    stamp = time.localtime(mtime)
    year = max(stamp.tm_year, 1980)
    return (stamp.tm_hour << 11) | (stamp.tm_min << 5) | (stamp.tm_sec // 2), ((year - 1980) << 9) | (stamp.tm_mon << 5) | stamp.tm_mday


def _slice(data: bytes, data_pos: int, start: int, end: int):
    """Yield the part of `data` (located at archive offset data_pos) that overlaps [start, end]."""
    low, high = max(start, data_pos), min(end, data_pos + len(data) - 1)
    if low <= high:
        yield data[low - data_pos: high - data_pos + 1]


class ZipEntry:
    __slots__ = ("name", "path", "size", "mtime_ns", "dos_time", "dos_date", "offset", "header")

    def __init__(self, name: str, path: Path, size: int, mtime_ns: int, offset: int) -> None:
        self.name, self.path, self.size, self.mtime_ns, self.offset = name, path, size, mtime_ns, offset
        self.dos_time, self.dos_date = _dos_datetime(mtime_ns / 1e9)
        name_bytes = name.encode("utf-8")
        # flags: bit 3 (sizes/CRC follow the data) + bit 11 (UTF-8 names)
        self.header = struct.pack("<IHHHHHIIIHH", 0x04034B50, 20, 0x0808, 0, self.dos_time, self.dos_date,
                                  0, 0, 0, len(name_bytes), 0) + name_bytes


class ZipPlan:
    """Deterministic layout of an uncompressed ZIP so its exact length and any byte range are known in advance."""

    def __init__(self, files: list[tuple[str, Path]], crc_cache: dict) -> None:
        if len(files) > ZIP_MAX_ENTRIES:
            raise ValueError("too many files for one ZIP")
        self.crc_cache = crc_cache
        self.entries: list[ZipEntry] = []
        offset = 0
        for name, path in files:
            info = path.stat()
            entry = ZipEntry(name, path, info.st_size, info.st_mtime_ns, offset)
            self.entries.append(entry)
            offset += len(entry.header) + entry.size + 16
        self.cd_offset = offset
        self.cd_size = sum(46 + len(e.name.encode("utf-8")) for e in self.entries)
        self.total_size = offset + self.cd_size + 22
        if self.total_size > ZIP_MAX_BYTES:
            raise ValueError("ZIP would exceed the 4 GB limit")

    def _cache_key(self, entry: ZipEntry) -> tuple[str, int, int]:
        return str(entry.path), entry.size, entry.mtime_ns

    def _crc(self, entry: ZipEntry) -> int:
        key = self._cache_key(entry)
        if key not in self.crc_cache:
            crc = 0
            with entry.path.open("rb") as source:
                while True:
                    chunk = source.read(CHUNK_SIZE)
                    if not chunk:
                        break
                    crc = zlib.crc32(chunk, crc)
            self._remember(key, crc)
        return self.crc_cache[key]

    def _remember(self, key: tuple[str, int, int], crc: int) -> None:
        if len(self.crc_cache) > 20000:
            self.crc_cache.clear()
        self.crc_cache[key] = crc

    def _file_bytes(self, entry: ZipEntry, data_start: int, start: int, end: int):
        low, high = max(start, data_start), min(end, data_start + entry.size - 1)
        whole = low == data_start and high == data_start + entry.size - 1
        crc = 0
        with entry.path.open("rb") as source:
            info = os.fstat(source.fileno())
            if info.st_size != entry.size or info.st_mtime_ns != entry.mtime_ns:
                raise OSError("file changed during ZIP transfer")
            source.seek(low - data_start)
            remaining = high - low + 1
            while remaining:
                chunk = source.read(min(CHUNK_SIZE, remaining))
                if not chunk:
                    raise OSError("file changed during ZIP transfer")
                if whole:
                    crc = zlib.crc32(chunk, crc)
                remaining -= len(chunk)
                yield chunk
        if whole:
            self._remember(self._cache_key(entry), crc)

    def iter_range(self, start: int, end: int):
        """Yield bytes [start, end] (inclusive) of the archive."""
        for entry in self.entries:
            if entry.offset > end:
                return
            yield from _slice(entry.header, entry.offset, start, end)
            data_start = entry.offset + len(entry.header)
            data_end = data_start + entry.size
            if entry.size and start < data_end and end >= data_start:
                yield from self._file_bytes(entry, data_start, start, end)
            if start < data_end + 16 and end >= data_end:
                crc = self._crc(entry)
                yield from _slice(struct.pack("<IIII", 0x08074B50, crc, entry.size, entry.size), data_end, start, end)
        if end < self.cd_offset:
            return
        position = self.cd_offset
        for entry in self.entries:
            name_bytes = entry.name.encode("utf-8")
            record = struct.pack("<IHHHHHHIIIHHHHHII", 0x02014B50, 20, 20, 0x0808, 0, entry.dos_time, entry.dos_date,
                                 self._crc(entry) if end >= position and start < position + 46 + len(name_bytes) else 0,
                                 entry.size, entry.size, len(name_bytes), 0, 0, 0, 0, 0, entry.offset) + name_bytes
            yield from _slice(record, position, start, end)
            position += len(record)
        yield from _slice(struct.pack("<IHHHHIIH", 0x06054B50, 0, 0, len(self.entries), len(self.entries),
                                      self.cd_size, self.cd_offset, 0), position, start, end)


def parse_byte_range(header: Optional[str], total: int):
    """Parse a single HTTP byte range. Returns None (serve everything), 'invalid' (416) or (start, end)."""
    if not header or total == 0:
        return None
    match = re.fullmatch(r"bytes=(\d*)-(\d*)", header.strip())
    if not match or (match.group(1) == "" and match.group(2) == ""):
        return None                      # multiple ranges / unsupported syntax: legal to ignore
    first, last = match.groups()
    if first == "":
        count = int(last)
        return "invalid" if count == 0 else (max(total - count, 0), total - 1)
    start = int(first)
    if last and int(last) < start:
        return None
    if start >= total:
        return "invalid"
    return start, min(int(last), total - 1) if last else total - 1


# ---------------------------------------------------------------------------
# Join code and remembered settings
# ---------------------------------------------------------------------------
def generate_join_code() -> str:
    return "".join(secrets.choice(JOIN_ALPHABET) for _ in range(JOIN_CODE_LENGTH))


def format_join_code(code: str) -> str:
    return f"{code[:4]}-{code[4:]}"


def normalize_join_code(raw: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", raw.upper())


def settings_path() -> Path:
    return Path(os.environ.get("LOCALSHARE_SETTINGS") or Path.home() / ".localshare" / "settings.json")


def load_settings() -> dict:
    try:
        data = json.loads(settings_path().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_settings(values: dict) -> None:
    try:
        path = settings_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(values), encoding="utf-8")
    except OSError:
        pass


# ---------------------------------------------------------------------------
# Browser page templates (plain strings; filled in by a single-pass substitution)
# ---------------------------------------------------------------------------
PAGE_TEMPLATE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="referrer" content="no-referrer">
<link rel="icon" type="image/png" href="/favicon.png">
<title>LocalShare - @@TITLE@@</title>
<style>
:root { color-scheme: dark; }
* { box-sizing: border-box; }
html, body { height: 100%; }
body { font-family: system-ui, -apple-system, sans-serif; margin: 0; padding: 12px; background: #07101f; color: #f4f7fb; }
main { max-width: 900px; margin: 0 auto; display: flex; flex-direction: column; gap: 12px;
  height: calc(100vh - 24px); height: calc(100dvh - 24px); min-height: 560px; }
.box { background: #101d30; padding: 14px; border-radius: 12px; border: 1px solid #243650; display: flex; flex-direction: column; min-height: 0; }
#uploadBox, #downloadBox { flex: 0 1 auto; }
#filesBox { flex: 1 1 0; min-height: 150px; }
.top, .bar-row { display: flex; justify-content: space-between; align-items: center; gap: 10px; flex-wrap: wrap; }
h2, h3 { margin: 0 0 8px; }
.brand-mark { width: 34px; height: 34px; object-fit: contain; vertical-align: middle; border-radius: 13px; overflow: hidden; }
h3 { font-size: 16px; }
.scroll { overflow-y: auto; overscroll-behavior: contain; -webkit-overflow-scrolling: touch; min-height: 0; }
.scroll:empty::before { content: attr(data-empty); color: #777; font-size: 13px; display: block; padding: 6px 0; }
#queueList { max-height: 20vh; max-height: 20dvh; }
#downloadQueue { max-height: 24vh; max-height: 24dvh; }
#fileList { flex: 1 1 auto; margin: 0; }
input[type=file], #fileSearch { margin: 6px 0; width: 100%; color: #e8eef7; background: #0b1728; border: 1px solid #2b405c; border-radius: 8px; padding: 11px; }
#fileSearch::placeholder { color: #8292a8; }
#fileList { scroll-behavior: smooth; }
.file-row.search-best-match .file-name { background: #1b3550; border-color: #638fb8; box-shadow: inset 3px 0 #79b8e8; }
#fileActions { margin: 4px 0 8px; }
.file-name { display: flex; flex: 1; min-width: 0; align-items: center; gap: 8px; padding: 10px 12px; border-radius: 10px; background: #14243a; border: 1px solid #243650; overflow-wrap: anywhere; transition: background-color .15s, border-color .15s, box-shadow .15s; }
.file-name .dl-badge { margin-left: auto; }
button { background: #16c978; color: #fff; border: 0; padding: 11px 18px; border-radius: 8px; font-size: 16px; font-weight: 600; cursor: pointer; width: 100%; }
button.small { background: #444; width: auto; padding: 7px 12px; font-size: 13px; }
button.small.accent { background: #16c978; }
button:disabled { background: #3a3a3a; color: #888; cursor: not-allowed; }
ul { list-style: none; padding: 0; }
li { display: flex; align-items: center; gap: 10px; padding: 7px 0; border-bottom: 1px solid #2a2a2a; }
#fileList li[hidden] { display: none !important; }
li input.sel { width: 20px; height: 20px; flex: none; }
a { color: #8cc8ff; text-decoration: none; font-size: 16px; word-break: break-all; }
.file-link { display: flex; flex: 1; min-width: 0; align-items: center; justify-content: space-between; gap: 12px;
  background: #14243a; padding: 12px; border-radius: 10px; border: 1px solid #243650; color: #eee; }
.file-link:hover { background: #303030; }
.dl-badge { color: #81c784; font-size: 12px; white-space: nowrap; }
.fsize { color: #9e9e9e; font-size: 13px; white-space: nowrap; }
.q-item { background: #14243a; padding: 10px; border-radius: 8px; margin-top: 8px; }
.q-head { display: flex; justify-content: space-between; align-items: center; gap: 8px; font-size: 13px; margin-bottom: 6px; }
.fname { word-break: break-all; font-weight: bold; flex: 1; min-width: 0; }
.q-size { color: #aaa; font-size: 12px; white-space: nowrap; font-variant-numeric: tabular-nums; }
.status-text { white-space: nowrap; font-variant-numeric: tabular-nums; }
.q-btn { background: #3a3a3a; color: #eee; border: 0; border-radius: 6px; width: 28px; height: 28px; padding: 0; font-size: 14px; flex: none; }
.bar-bg { width: 100%; height: 8px; background: #3a3a3a; border-radius: 4px; overflow: hidden; }
.bar-fill { height: 100%; width: 0%; background: #16c978; transition: width .15s; }
#banner { background: #123451; border-radius: 8px; padding: 6px 12px; font-size: 13px; text-align: center; }
#banner.warn { background: #6b3b00; }
.backdrop { position: fixed; inset: 0; background: rgba(0,0,0,.65); display: flex; align-items: center; justify-content: center; padding: 16px; z-index: 10; }
.backdrop[hidden], #banner[hidden] { display: none; }
.dlg { background: #101d30; border: 1px solid #444; border-radius: 14px; padding: 18px; max-width: 380px; width: 100%; }
.dlg p { word-break: break-word; margin: 0 0 16px; line-height: 1.4; }
.dlg-actions { display: flex; gap: 10px; justify-content: flex-end; }
.dlg-actions button { width: auto; padding: 10px 16px; font-size: 15px; }
</style>
</head>
<body>
<main>
<div id="banner" hidden></div>
<section class="box" id="uploadBox">
  <div class="top"><h2><img class="brand-mark" src="/favicon.png" alt=""> LocalShare</h2><button id="logoutBtn" class="small" type="button">Log out</button></div>
  <div class="bar-row"><h3>Send Files to Host</h3><button id="clearUploads" class="small" type="button">Clear finished</button></div>
  <input id="fileInput" type="file" multiple>
  <button id="sendBtn" type="button">Upload Selected Files</button>
  <div id="queueList" class="scroll" aria-live="polite" data-empty="No uploads yet"></div>
</section>
<section class="box" id="filesBox">
  <div class="bar-row"><h3>Files in @@TITLE@@</h3></div>
  <input id="fileSearch" type="search" placeholder="Search files in this folder..." autocomplete="off" aria-label="Search files">
  <div class="bar-row" id="fileActions">
    <button id="selAll" class="small" type="button">Select all</button>
    <button id="zipFiles" class="small" type="button" disabled>ZIP selected (0)</button>
    <button id="downloadFiles" class="small accent" type="button" disabled>Download selected (0)</button>
  </div>
  <ul id="fileList" class="scroll" data-dir="@@DIR@@" data-empty="This folder is empty">@@ROWS@@</ul>
</section>
<section class="box" id="downloadBox">
  <div class="bar-row"><h3>Downloads</h3><button id="clearDownloads" class="small" type="button">Clear finished</button></div>
  <div id="downloadQueue" class="scroll" aria-live="polite" data-empty="Select files above and choose Download"></div>
</section>
</main>
<div id="dlgBackdrop" class="backdrop" hidden>
  <div class="dlg" role="dialog" aria-modal="true" aria-labelledby="dlgTitle">
    <h3 id="dlgTitle">Download again?</h3>
    <p id="dlgMsg"></p>
    <div class="dlg-actions">
      <button id="dlgCancel" class="small" type="button">Cancel</button>
      <button id="dlgOk" class="small accent" type="button">Download again</button>
    </div>
  </div>
</div>
<div id="endedBackdrop" class="backdrop" hidden>
  <div class="dlg" role="alertdialog" aria-modal="true"><h3>Session ended</h3>
    <p id="endedMsg">The host ended this session. Ask the host for a new link.</p></div>
</div>
<script>
(function () {
'use strict';
const SESSION_ID = "@@SID@@";
const BASE = '/s/' + SESSION_ID;
const MAX_CONCURRENT_TRANSFERS = 3;
const UPLOAD_SEGMENT_BYTES = 4 * 1024 * 1024;
const MAX_RETRIES = 3;
const RETRY_DELAY_MS = 1500;
const SEGMENT_BYTES = 4 * 1024 * 1024;
const NATIVE_DOWNLOAD_THRESHOLD_BYTES = 256 * 1024 * 1024;
const ZIP_LIMIT_BYTES = 4 * 1024 * 1024 * 1024 - 16 * 1024 * 1024;
const COLOR_OK = '#81c784';
const COLOR_ERROR = '#e57373';
const $ = (id) => document.getElementById(id);

// <pool>
class TransferPool {
  constructor(limit) { this.limit = limit; this.active = 0; this.pending = []; }
  add(task) {
    return new Promise((resolve) => { this.pending.push({ task, resolve }); this.pump(); });
  }
  pump() {
    while (this.active < this.limit && this.pending.length > 0) {
      const next = this.pending.shift();
      this.active += 1;
      Promise.resolve().then(next.task).catch(() => {}).then(() => {
        this.active -= 1;
        next.resolve();
        this.pump();
      });
    }
  }
}
// </pool>

// <history>
class DownloadHistory {
  constructor(storage, key) { this.storage = storage; this.key = key; this.seen = new Set(); this.load(); }
  load() {
    try {
      const raw = this.storage ? this.storage.getItem(this.key) : null;
      const parsed = raw ? JSON.parse(raw) : [];
      if (Array.isArray(parsed)) parsed.forEach((item) => { if (typeof item === 'string') this.seen.add(item); });
    } catch (error) { /* storage unavailable or corrupt: fall back to memory only */ }
  }
  has(href) { return this.seen.has(href); }
  add(href) {
    this.seen.add(href);
    try { if (this.storage) this.storage.setItem(this.key, JSON.stringify(Array.from(this.seen))); } catch (error) { /* ignore */ }
  }
}
// </history>

const HISTORY_KEY_PREFIX = 'localshare:downloaded:';
let storage = null;
try {
  storage = window.localStorage;
  Object.keys(storage).filter((k) => k.startsWith(HISTORY_KEY_PREFIX) && k !== HISTORY_KEY_PREFIX + SESSION_ID)
    .forEach((k) => storage.removeItem(k));
} catch (error) { /* storage blocked: duplicate detection still works for this page view */ }
const downloadHistory = new DownloadHistory(storage, HISTORY_KEY_PREFIX + SESSION_ID);
const pendingDownloads = new Map();   // href -> queued/running/paused jobs for that file

const uploadPool = new TransferPool(MAX_CONCURRENT_TRANSFERS);
const downloadPool = new TransferPool(MAX_CONCURRENT_TRANSFERS);
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

function formatSpeed(bytesPerSec) {
  if (!Number.isFinite(bytesPerSec) || bytesPerSec <= 0) return '0 KB/s';
  const mbps = bytesPerSec / (1024 * 1024);
  if (mbps >= 1) return mbps.toFixed(2) + ' MB/s';
  return (bytesPerSec / 1024).toFixed(0) + ' KB/s';
}
function formatBytes(bytes) {
  if (!Number.isFinite(bytes) || bytes < 0) return 'Unknown size';
  if (bytes < 1024) return bytes + ' B';
  const units = ['KB', 'MB', 'GB', 'TB'];
  let value = bytes / 1024;
  let unitIndex = 0;
  while (value >= 1024 && unitIndex < units.length - 1) { value /= 1024; unitIndex++; }
  return value.toFixed(1) + ' ' + units[unitIndex];
}
function makeCard(name, sizeBytes, withControls) {
  const node = document.createElement('div');
  node.className = 'q-item';
  const head = document.createElement('div');
  head.className = 'q-head';
  const fname = document.createElement('span');
  fname.className = 'fname';
  fname.textContent = name;
  const size = document.createElement('span');
  size.className = 'q-size';
  size.textContent = Number.isFinite(sizeBytes) ? formatBytes(sizeBytes) : '';
  const status = document.createElement('span');
  status.className = 'status-text';
  status.textContent = 'Waiting...';
  head.append(fname, size, status);
  const card = { node, status, bar: null, pauseBtn: null, closeBtn: null };
  if (withControls) {
    card.pauseBtn = document.createElement('button');
    card.pauseBtn.className = 'q-btn';
    card.pauseBtn.type = 'button';
    card.pauseBtn.textContent = '\u23f8';
    card.pauseBtn.title = 'Pause';
    card.pauseBtn.setAttribute('aria-label', 'Pause transfer');
    card.closeBtn = document.createElement('button');
    card.closeBtn.className = 'q-btn';
    card.closeBtn.type = 'button';
    card.closeBtn.textContent = '\u2715';
    card.closeBtn.title = 'Cancel and remove';
    card.closeBtn.setAttribute('aria-label', 'Cancel and remove');
    head.append(card.pauseBtn, card.closeBtn);
  }
  const track = document.createElement('div');
  track.className = 'bar-bg';
  card.bar = document.createElement('div');
  card.bar.className = 'bar-fill';
  track.appendChild(card.bar);
  node.append(head, track);
  return card;
}
function setStatus(card, text, color) {
  card.status.textContent = text;
  card.status.style.color = color || '';
}
function appendCard(list, card) {
  list.appendChild(card.node);
  list.scrollTop = list.scrollHeight;
}
function markFinished(card) { card.node.dataset.finished = '1'; }
function clearFinished(list) {
  Array.from(list.querySelectorAll('.q-item[data-finished="1"]')).forEach((node) => node.remove());
}
function markDownloaded(link) {
  if (!link || link.querySelector('.dl-badge')) return;
  const badge = document.createElement('span');
  badge.className = 'dl-badge';
  badge.textContent = '\u2713 Downloaded';
  link.appendChild(badge);
}
let dialogOpen = false;
function confirmDialog(message, okLabel) {
  return new Promise((resolve) => {
    const backdrop = $('dlgBackdrop');
    const ok = $('dlgOk');
    const cancel = $('dlgCancel');
    $('dlgMsg').textContent = message;
    ok.textContent = okLabel;
    dialogOpen = true;
    backdrop.hidden = false;
    cancel.focus();
    const finish = (answer) => {
      dialogOpen = false;
      backdrop.hidden = true;
      ok.removeEventListener('click', onOk);
      cancel.removeEventListener('click', onCancel);
      document.removeEventListener('keydown', onKey);
      backdrop.removeEventListener('click', onBackdrop);
      resolve(answer);
    };
    const onOk = () => finish(true);
    const onCancel = () => finish(false);
    const onKey = (event) => { if (event.key === 'Escape') finish(false); };
    const onBackdrop = (event) => { if (event.target === backdrop) finish(false); };
    ok.addEventListener('click', onOk);
    cancel.addEventListener('click', onCancel);
    document.addEventListener('keydown', onKey);
    backdrop.addEventListener('click', onBackdrop);
  });
}

// ---------------------------------------------------------------- uploads (chunked, pausable, resumable)
function uploadRequest(job, path, method, body, headers, onProgress) {
  return new Promise((resolve) => {
    const xhr = new XMLHttpRequest();
    job.xhr = xhr;
    job.xhrPhase = path.endsWith('/chunk') ? 'chunk' : 'control';
    xhr.open(method, BASE + path, true);
    xhr.setRequestHeader('X-Requested-With', 'LocalShare');
    Object.entries(headers || {}).forEach(([key, value]) => xhr.setRequestHeader(key, value));
    if (onProgress) xhr.upload.onprogress = onProgress;
    xhr.onload = () => {
      job.xhr = null; job.xhrPhase = '';
      let payload = {};
      try { payload = JSON.parse(xhr.responseText || '{}'); } catch (error) { /* empty body */ }
      resolve({ status: xhr.status, payload });
    };
    xhr.onerror = () => { job.xhr = null; job.xhrPhase = ''; resolve({ status: 0, payload: {} }); };
    xhr.onabort = () => { job.xhr = null; job.xhrPhase = ''; resolve({ status: 0, aborted: true, payload: {} }); };
    xhr.send(body);
  });
}
async function cancelUploadOnServer(job) {
  if (!job.uploadId) return;
  await uploadRequest(job, '/upload/cancel', 'POST', '{}', {
    'Content-Type': 'application/json', 'X-Upload-ID': job.uploadId
  });
  job.uploadId = null;
}
function finishUploadUi(job) {
  job.state = 'done';
  job.card.bar.style.width = '100%';
  setStatus(job.card, 'Done', COLOR_OK);
  markFinished(job.card);
  if (job.card.pauseBtn) job.card.pauseBtn.hidden = true;
  if (job.card.closeBtn) job.card.closeBtn.hidden = true;
}
async function runUpload(job) {
  if (job.state !== 'queued') return;
  job.state = 'running';
  try {
    if (!job.uploadId) {
      const started = await uploadRequest(job, '/upload/start', 'POST', JSON.stringify({ name: job.file.name, size: job.file.size }), { 'Content-Type': 'application/json' });
      if (job.state === 'cancelled') { if (started.payload.upload_id) { job.uploadId = started.payload.upload_id; await cancelUploadOnServer(job); } return; }
      if (started.status !== 200 || !started.payload.upload_id) throw new Error(started.payload.error || 'Could not start upload');
      job.uploadId = started.payload.upload_id;
      job.offset = Number(started.payload.received || 0);
    }
    while (job.state === 'running' && job.offset < job.file.size) {
      const end = Math.min(job.offset + UPLOAD_SEGMENT_BYTES, job.file.size);
      const chunk = job.file.slice(job.offset, end);
      const baseOffset = job.offset;
      let progressTime = performance.now();
      let progressLoaded = 0;
      let result;
      for (let attempt = 0; attempt < 4; attempt += 1) {
        result = await uploadRequest(job, '/upload/chunk', 'POST', chunk, {
          'Content-Type': 'application/octet-stream', 'X-Upload-ID': job.uploadId,
          'X-Upload-Offset': String(baseOffset)
        }, (event) => {
          if (!event.lengthComputable) return;
          const percent = Math.floor(100 * (baseOffset + event.loaded) / Math.max(job.file.size, 1));
          job.card.bar.style.width = percent + '%';
          const now = performance.now();
          if (now - progressTime >= 300) {
            setStatus(job.card, percent + '% · ' + formatSpeed((event.loaded - progressLoaded) / ((now - progressTime) / 1000)));
            progressTime = now;
            progressLoaded = event.loaded;
          }
        });
        if (result.status !== 0 || result.aborted || job.state !== 'running' || attempt === 3) break;
        setStatus(job.card, 'Connection interrupted · retrying');
        await sleep(RETRY_DELAY_MS * (attempt + 1));
      }
      if (job.state === 'cancelled') { await cancelUploadOnServer(job); return; }
      if (job.state === 'paused' || result.aborted) { renderUpload(job); return; }
      if (result.status === 409 && Number.isInteger(result.payload.received)) {
        job.offset = result.payload.received;
        continue;
      }
      if (result.status !== 200) throw new Error(result.payload.error || (result.status ? 'Upload failed (' + result.status + ')' : 'Network error'));
      job.offset = Number(result.payload.received);
      if (!Number.isSafeInteger(job.offset) || job.offset < baseOffset || job.offset > job.file.size) throw new Error('Invalid upload acknowledgement');
      renderUpload(job);
    }
    if (job.state !== 'running') return;
    const finished = await uploadRequest(job, '/upload/finish', 'POST', '{}', {
      'Content-Type': 'application/json', 'X-Upload-ID': job.uploadId
    });
    if (job.state === 'cancelled') return;
    if (finished.status !== 200) throw new Error(finished.payload.error || 'Could not finish upload');
    job.uploadId = null;
    finishUploadUi(job);
  } catch (error) {
    if (job.state === 'cancelled') { await cancelUploadOnServer(job); return; }
    if (job.state === 'paused') { renderUpload(job); return; }
    await cancelUploadOnServer(job);
    job.state = 'failed';
    setStatus(job.card, error.message || 'Upload failed', COLOR_ERROR);
    markFinished(job.card);
    job.card.pauseBtn.hidden = true;
  }
}
function renderUpload(job) {
  const percent = job.file.size ? Math.floor(100 * job.offset / job.file.size) : 0;
  job.card.bar.style.width = percent + '%';
  const paused = job.state === 'paused';
  job.card.pauseBtn.textContent = paused ? '\u25b6' : '\u23f8';
  job.card.pauseBtn.title = paused ? 'Resume upload' : 'Pause upload';
  job.card.pauseBtn.setAttribute('aria-label', paused ? 'Resume upload' : 'Pause upload');
  setStatus(job.card, paused ? 'Paused · ' + percent + '%' : percent + '% uploaded');
}
function pauseOrResumeUpload(job) {
  if (job.state === 'running' || job.state === 'queued') {
    job.state = 'paused';
    if (job.xhr && job.xhrPhase === 'chunk') job.xhr.abort();
    renderUpload(job);
  } else if (job.state === 'paused') {
    job.state = 'queued';
    renderUpload(job);
    uploadPool.add(() => runUpload(job));
  }
}
async function cancelUpload(job) {
  if (job.state === 'done' || job.state === 'failed' || job.state === 'cancelled') { job.card.node.remove(); return; }
  job.state = 'cancelled';
  if (job.xhr && job.xhrPhase === 'chunk') job.xhr.abort();
  await cancelUploadOnServer(job);
  job.card.node.remove();
}
function createUploadJob(file) {
  const card = makeCard(file.name, file.size, true);
  const job = { file, card, uploadId: null, offset: 0, state: 'queued', xhr: null, xhrPhase: '', lastTick: performance.now() };
  card.job = job;
  card.pauseBtn.addEventListener('click', () => pauseOrResumeUpload(job));
  card.closeBtn.addEventListener('click', () => cancelUpload(job));
  appendCard($('queueList'), card);
  uploadPool.add(() => runUpload(job));
}

// ---------------------------------------------------------------- downloads (segmented, pausable, resumable)
function triggerBrowserDownload(href, name) {
  const anchor = document.createElement('a');
  anchor.href = href;
  anchor.download = name;
  anchor.rel = 'noopener';
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
}
function percentOf(job) {
  if (!job.total) return 0;
  return Math.min(100, Math.floor(100 * (job.offset + job.inflight) / job.total));
}
function renderJob(job) {
  const { card } = job;
  const percent = percentOf(job);
  card.bar.style.width = percent + '%';
  if (job.state === 'running') setStatus(card, percent + '% \u00b7 ' + job.speedText);
  else if (job.state === 'paused') setStatus(card, 'Paused \u00b7 ' + percent + '%');
  else if (job.state === 'queued') setStatus(card, 'Waiting...');
  if (card.pauseBtn) {
    const paused = job.state === 'paused';
    card.pauseBtn.textContent = paused ? '\u25b6' : '\u23f8';
    card.pauseBtn.title = paused ? 'Resume' : 'Pause';
    card.pauseBtn.setAttribute('aria-label', paused ? 'Resume download' : 'Pause download');
  }
}
function endJob(job, state, text, color) {
  job.state = state;
  job.parts = [];
  const remaining = (pendingDownloads.get(job.href) || 1) - 1;
  if (remaining > 0) pendingDownloads.set(job.href, remaining); else pendingDownloads.delete(job.href);
  if (text) setStatus(job.card, text, color);
  if (job.card.pauseBtn) job.card.pauseBtn.hidden = true;
  markFinished(job.card);
}
function fetchSegment(job) {
  return new Promise((resolve) => {
    const xhr = new XMLHttpRequest();
    job.xhr = xhr;
    let lastTime = performance.now();
    let lastLoaded = 0;
    xhr.open('GET', job.href, true);
    xhr.responseType = 'arraybuffer';
    xhr.setRequestHeader('Range', 'bytes=' + job.offset + '-' + (job.offset + SEGMENT_BYTES - 1));
    xhr.setRequestHeader('X-Requested-With', 'LocalShare');
    xhr.onprogress = (event) => {
      job.inflight = event.loaded;
      const now = performance.now();
      if (now - lastTime >= 300) {
        job.speedText = formatSpeed((event.loaded - lastLoaded) / ((now - lastTime) / 1000));
        lastTime = now;
        lastLoaded = event.loaded;
      }
      if (job.state === 'running') renderJob(job);
    };
    xhr.onload = () => {
      job.inflight = 0;
      job.xhr = null;
      if (xhr.status === 206) {
        const match = /bytes (\d+)-(\d+)\/(\d+)/.exec(xhr.getResponseHeader('Content-Range') || '');
        if (!match || Number(match[1]) !== job.offset) resolve({ kind: 'error' });
        else resolve({ kind: 'data', buffer: xhr.response, total: Number(match[3]) });
      } else if (xhr.status === 200) {
        if (xhr.responseURL && xhr.responseURL.endsWith(BASE + '/login')) resolve({ kind: 'expired' });
        else resolve({ kind: 'whole', buffer: xhr.response });
      } else if (xhr.status === 416) resolve({ kind: 'range-end' });
      else if (xhr.status === 503 || xhr.status === 429) resolve({ kind: 'busy' });
      else if (xhr.status === 401) resolve({ kind: 'expired' });
      else if (xhr.status === 413) resolve({ kind: 'toolarge' });
      else resolve({ kind: 'error', status: xhr.status });
    };
    xhr.onerror = () => { job.inflight = 0; job.xhr = null; resolve({ kind: 'error' }); };
    xhr.onabort = () => { job.inflight = 0; job.xhr = null; resolve({ kind: 'aborted' }); };
    xhr.send();
  });
}
function completeJob(job) {
  const blob = new Blob(job.parts);
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = job.name;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  setTimeout(() => URL.revokeObjectURL(url), 60000);
  job.card.bar.style.width = '100%';
  endJob(job, 'done', 'Done', COLOR_OK);
  if (job.onSuccess) job.onSuccess();
}
async function runJob(job) {
  if (job.state !== 'queued') return;       // paused or cancelled while waiting for a slot
  job.state = 'running';
  if (job.hint > NATIVE_DOWNLOAD_THRESHOLD_BYTES) {
    // Very large downloads are not buffered in browser memory; the browser's download manager takes over.
    triggerBrowserDownload(job.href, job.name);
    job.card.bar.style.width = '100%';
    endJob(job, 'done', 'Handed to browser downloads', COLOR_OK);
    if (job.onSuccess) job.onSuccess();
    return;
  }
  renderJob(job);
  while (job.state === 'running') {
    const result = await fetchSegment(job);
    if (job.state !== 'running') return;     // paused or cancelled while the request was in flight
    if (result.kind === 'data' || result.kind === 'whole') {
      job.attempts = 0;
      if (result.kind === 'whole') { job.parts = [result.buffer]; job.offset = result.buffer.byteLength; job.total = job.offset; }
      else { job.parts.push(result.buffer); job.offset += result.buffer.byteLength; job.total = result.total; }
      renderJob(job);
      if (job.offset >= job.total) { completeJob(job); return; }
    } else if (result.kind === 'range-end' && job.total !== null && job.offset >= job.total) {
      completeJob(job); return;
    } else if (result.kind === 'busy' && job.attempts < MAX_RETRIES) {
      job.attempts += 1; setStatus(job.card, 'Host busy, retrying...'); await sleep(RETRY_DELAY_MS * job.attempts);
    } else if (result.kind === 'error' && job.attempts < 2) {
      job.attempts += 1; setStatus(job.card, 'Connection problem, retrying...'); await sleep(RETRY_DELAY_MS * job.attempts);
    } else if (result.kind === 'expired') {
      endJob(job, 'failed', 'Session expired - reload', COLOR_ERROR); return;
    } else if (result.kind === 'toolarge') {
      endJob(job, 'failed', 'ZIP too large (max 4 GB)', COLOR_ERROR); return;
    } else {
      endJob(job, 'failed', result.status ? 'Failed (' + result.status + ')' : 'Network error', COLOR_ERROR); return;
    }
  }
}
function pauseOrResume(job) {
  if (job.state === 'running' || job.state === 'queued') {
    job.state = 'paused';
    if (job.xhr) job.xhr.abort();
    renderJob(job);
  } else if (job.state === 'paused') {
    job.state = 'queued';
    renderJob(job);
    downloadPool.add(() => runJob(job));
  }
}
function cancelJob(job) {
  const active = job.state === 'queued' || job.state === 'running' || job.state === 'paused';
  if (active) {
    const wasRunning = job.state === 'running';
    endJob(job, 'cancelled');
    if (wasRunning && job.xhr) job.xhr.abort();
  }
  job.card.node.remove();
}
function startJob(href, name, hintBytes, onSuccess) {
  const card = makeCard(name, hintBytes, true);
  const job = { href, name, hint: hintBytes, card, parts: [], offset: 0, total: null, inflight: 0, state: 'queued',
                xhr: null, attempts: 0, speedText: '0 KB/s', onSuccess };
  card.job = job;
  card.pauseBtn.addEventListener('click', () => pauseOrResume(job));
  card.closeBtn.addEventListener('click', () => cancelJob(job));
  appendCard($('downloadQueue'), card);
  pendingDownloads.set(href, (pendingDownloads.get(href) || 0) + 1);
  downloadPool.add(() => runJob(job));
  return job;
}
async function requestDownload(href, name, hintBytes, link) {
  if (dialogOpen) return;
  const inFlight = (pendingDownloads.get(href) || 0) > 0;
  if (inFlight || downloadHistory.has(href)) {
    const message = inFlight
      ? '\u201c' + name + '\u201d is already queued or downloading. Add it again?'
      : 'You already downloaded \u201c' + name + '\u201d. Download it again?';
    if (!(await confirmDialog(message, 'Download again'))) return;
  }
  startJob(href, name, hintBytes, () => { downloadHistory.add(href); markDownloaded(link); });
}

// ---------------------------------------------------------------- file list: search, select, download, ZIP
const fileList = $('fileList');
const rawDir = decodeURIComponent(fileList.dataset.dir || '');
const checkboxes = () => Array.from(fileList.querySelectorAll('input.sel'));
const checkedBoxes = () => checkboxes().filter((box) => box.checked);
const visibleBoxes = () => checkboxes().filter((box) => box.closest('li').hidden === false);
function refreshFileControls() {
  const all = checkboxes();
  const chosen = checkedBoxes().length;
  const allChosen = all.length > 0 && chosen === all.length;
  $('zipFiles').disabled = chosen === 0;
  $('zipFiles').textContent = allChosen ? 'ZIP all' : 'ZIP selected (' + chosen + ')';
  $('downloadFiles').disabled = chosen === 0;
  $('downloadFiles').textContent = allChosen ? 'Download all' : 'Download selected (' + chosen + ')';
  $('selAll').disabled = all.length === 0;
  $('selAll').textContent = allChosen ? 'Unselect all' : 'Select all';
}
function applyFileSearch() {
  // The input event runs on every keystroke; rank visible matches without reordering
  // rows, so checkbox state and the server-provided file order remain unchanged.
  const query = $('fileSearch').value.trim().normalize('NFKC').toLocaleLowerCase();
  const matches = [];

  fileList.querySelectorAll('li.file-row').forEach((row, index) => {
    const name = row.querySelector('.file-name')?.dataset.name || '';
    const normalizedName = name.normalize('NFKC').toLocaleLowerCase();
    row.classList.remove('search-best-match');
    row.removeAttribute('aria-current');

    if (!query) {
      row.hidden = false;
      return;
    }

    const position = normalizedName.indexOf(query);
    row.hidden = position < 0;
    if (position < 0) return;

    // Exact, filename-prefix, word-prefix, then ordinary substring matches.
    const wordPrefix = normalizedName.split(/[\s._-]+/).some((part) => part.startsWith(query));
    const rank = normalizedName === query ? 0
      : normalizedName.startsWith(query) ? 1
      : wordPrefix ? 2
      : 3;
    matches.push({ row, rank, position, length: normalizedName.length, index });
  });

  if (!query) {
    fileList.scrollTop = 0;
    return;
  }
  if (!matches.length) return;

  matches.sort((a, b) =>
    a.rank - b.rank || a.position - b.position ||
    a.length - b.length || a.index - b.index
  );
  const best = matches[0].row;
  best.classList.add('search-best-match');
  best.setAttribute('aria-current', 'true');

  requestAnimationFrame(() => {
    const listTop = fileList.getBoundingClientRect().top;
    const rowTop = best.getBoundingClientRect().top;
    const targetTop = Math.max(0, fileList.scrollTop + rowTop - listTop);
    fileList.scrollTo({
      top: targetTop,
      behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth'
    });
  });
}
function zipName(count) {
  const folder = rawDir.split('/').filter(Boolean).pop() || 'shared';
  const safe = folder.replace(/[^A-Za-z0-9._-]+/g, '_').replace(/^_+|_+$/g, '') || 'shared';
  return 'LocalShare_' + safe + '_' + count + 'files.zip';
}
function startZip(boxes) {
  if (!boxes.length) return;
  const all = checkboxes();
  const everything = boxes.length === all.length;
  const total = boxes.reduce((sum, box) => sum + Number(box.dataset.size || 0), 0);
  let href = BASE + '/zip?dir=' + encodeURIComponent(rawDir);
  if (!everything) boxes.forEach((box) => { href += '&f=' + encodeURIComponent(box.dataset.name); });
  const name = zipName(boxes.length);
  if (total > ZIP_LIMIT_BYTES) {
    const card = makeCard(name, total, false);
    appendCard($('downloadQueue'), card);
    setStatus(card, 'Too large for one ZIP (max 4 GB) - select fewer files', COLOR_ERROR);
    markFinished(card);
    return;
  }
  requestDownload(href, name, total, null);
}
fileList.addEventListener('change', refreshFileControls);
$('fileSearch').addEventListener('input', applyFileSearch);
$('selAll').addEventListener('click', () => {
  const all = checkboxes();
  const select = checkedBoxes().length !== all.length;
  all.forEach((box) => { box.checked = select; });
  refreshFileControls();
});
$('zipFiles').addEventListener('click', () => startZip(checkedBoxes()));
$('downloadFiles').addEventListener('click', async () => {
  const chosen = checkedBoxes();
  for (const box of chosen) {
    const href = box.dataset.href;
    const name = box.dataset.name || 'download';
    const row = box.closest('li');
    const label = row?.querySelector('.file-name');
    await requestDownload(href, name, Number(box.dataset.size || 0), label);
  }
});
function markDownloaded(label) {
  if (!label || label.querySelector('.dl-badge')) return;
  const badge = document.createElement('span');
  badge.className = 'dl-badge';
  badge.textContent = '\u2713 Downloaded';
  label.appendChild(badge);
}
checkboxes().forEach((box) => {
  const label = box.closest('li')?.querySelector('.file-name');
  if (downloadHistory.has(box.dataset.href)) markDownloaded(label);
});
refreshFileControls();

$('sendBtn').addEventListener('click', () => {
  const input = $('fileInput');
  const files = Array.from(input.files || []);
  if (files.length === 0) return;
  input.value = '';
  files.forEach(createUploadJob);
});
$('clearUploads').addEventListener('click', () => clearFinished($('queueList')));
$('clearDownloads').addEventListener('click', () => clearFinished($('downloadQueue')));

// ---------------------------------------------------------------- session countdown / end
let remainingSeconds = null;
let sessionEnded = false;
let failedPolls = 0;
function showEnded(message) {
  if (sessionEnded) return;
  sessionEnded = true;
  $('endedMsg').textContent = message;
  $('endedBackdrop').hidden = false;
}
function pollStatus() {
  const xhr = new XMLHttpRequest();
  xhr.open('GET', BASE + '/status', true);
  xhr.setRequestHeader('X-Requested-With', 'LocalShare');
  xhr.onload = () => {
    failedPolls = 0;
    if (xhr.status === 200) {
      try { remainingSeconds = JSON.parse(xhr.responseText).remaining; } catch (error) { remainingSeconds = null; }
    } else {
      showEnded('The host ended this session. Ask the host for a new link.');
    }
  };
  xhr.onerror = () => { failedPolls += 1; if (failedPolls >= 2) showEnded('Lost contact with the host. LocalShare may have been stopped.'); };
  xhr.send();
}
function tick() {
  const banner = $('banner');
  if (sessionEnded || remainingSeconds === null) { banner.hidden = true; return; }
  remainingSeconds = Math.max(0, remainingSeconds - 1);
  const minutes = Math.floor(remainingSeconds / 60);
  const seconds = String(remainingSeconds % 60).padStart(2, '0');
  banner.hidden = false;
  banner.className = remainingSeconds < 300 ? 'warn' : '';
  banner.textContent = 'Session ends in ' + minutes + ':' + seconds;
  if (remainingSeconds === 0) pollStatus();
}
pollStatus();
setInterval(pollStatus, 15000);
setInterval(tick, 1000);

$('logoutBtn').addEventListener('click', () => {
  const xhr = new XMLHttpRequest();
  xhr.open('DELETE', BASE + '/logout', true);
  xhr.onloadend = () => { window.location.href = BASE + '/login'; };
  xhr.send();
});
})();
</script>
</body></html>"""

LOGIN_TEMPLATE = r"""<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="referrer" content="no-referrer"><link rel="icon" type="image/png" href="/favicon.png"><title>LocalShare Login</title><style>
body{background:#121212;color:#eee;font-family:system-ui;margin:24px}
main{max-width:420px;margin:10vh auto;background:#222;padding:24px;border-radius:16px}
input,button{box-sizing:border-box;width:100%;padding:14px;margin:8px 0;border-radius:8px;font-size:18px}
button{background:#2e7d32;color:white;border:0;font-weight:bold}
.err{color:#e57373;font-size:15px}.brand-mark{width:64px;height:64px;object-fit:contain;border-radius:16px;overflow:hidden;display:block;margin:0 auto 12px}</style>
<main><h2 style="text-align:center"><img class="brand-mark" src="/favicon.png" alt="">LocalShare</h2><p>Enter the host's six-digit PIN.</p>@@ERROR@@
<form method="post" action="/s/@@SID@@/login">
<input name="pin" inputmode="numeric" autocomplete="one-time-code" pattern="[0-9]{6}" maxlength="6" required placeholder="000000" autofocus>
<button>Join session</button></form></main>"""

JOIN_TEMPLATE = r"""<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="referrer" content="no-referrer"><link rel="icon" type="image/png" href="/favicon.png"><title>Join LocalShare</title><style>
body{background:#121212;color:#eee;font-family:system-ui;margin:24px}
main{max-width:420px;margin:10vh auto;background:#222;padding:24px;border-radius:16px}
input,button{box-sizing:border-box;width:100%;padding:14px;margin:8px 0;border-radius:8px;font-size:20px;letter-spacing:2px;text-transform:uppercase}
button{background:#2e7d32;color:white;border:0;font-weight:bold;letter-spacing:0;text-transform:none}
.err{color:#e57373;font-size:15px}.muted{color:#aaa;font-size:14px}.brand-mark{width:72px;height:72px;object-fit:contain;border-radius:18px;overflow:hidden;display:block;margin:0 auto 12px}.join-brand{text-align:center;margin:0 0 20px}.join-brand h2{margin:0;font-size:22px}</style>
<main><div class="join-brand"><img class="brand-mark" src="/favicon.png" alt=""><h2>Join LocalShare</h2></div>@@ERROR@@@@BODY@@</main>"""

JOIN_FORM = """<p>Enter the <b>join code</b> shown on the host's screen. You will be asked for the PIN next.</p>
<form method="post" action="/join"><input id="joinCodeInput" name="code" autocomplete="off" autocapitalize="characters" spellcheck="false" maxlength="9" inputmode="text" pattern="[A-Z0-9]{4}-[A-Z0-9]{4}" required placeholder="ABCD-EFGH" autofocus>
<button>Continue</button></form><p class="muted">Tip: scanning the host's QR code skips this step.</p>
<script>
(() => {
  const input = document.getElementById('joinCodeInput');
  if (!input) return;
  const format = () => {
    const old = input.value;
    const cursor = input.selectionStart ?? old.length;
    const charsBeforeCursor = old.slice(0, cursor).replace(/[^A-Za-z0-9]/g, '').length;
    const code = old.replace(/[^A-Za-z0-9]/g, '').toUpperCase().slice(0, 8);
    const formatted = code.length >= 4 ? code.slice(0, 4) + '-' + code.slice(4) : code;
    input.value = formatted;
    const nextCursor = charsBeforeCursor >= 4 ? charsBeforeCursor + 1 : charsBeforeCursor;
    input.setSelectionRange(Math.min(nextCursor, formatted.length), Math.min(nextCursor, formatted.length));
  };
  input.addEventListener('input', format);
  input.addEventListener('paste', () => requestAnimationFrame(format));
})();
</script>"""


def fill_template(template: str, values: dict[str, str]) -> str:
    """Single-pass @@KEY@@ substitution: inserted values are never re-scanned for placeholders."""
    return re.sub(r"@@(\w+)@@", lambda match: values[match.group(1)], template)


HOST_PAGE_TEMPLATE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="referrer" content="no-referrer"><link rel="icon" type="image/png" href="/favicon.png"><title>LocalShare - Host</title>
<style>
:root { color-scheme: dark; }
* { box-sizing: border-box; }
body { font-family: system-ui, -apple-system, sans-serif; margin: 0; padding: 14px; background: #07101f; color: #f4f7fb; }
main { max-width: 760px; margin: 0 auto; display: flex; flex-direction: column; gap: 14px; }
header { display: flex; justify-content: space-between; align-items: center; gap: 10px; flex-wrap: wrap; }
h1 { margin: 0; font-size: 22px; display: flex; align-items: center; gap: 9px; } .brand-mark { width: 38px; height: 38px; object-fit: contain; border-radius: 13px; overflow: hidden; }
h2 { margin: 0 0 8px; font-size: 15px; color: #d4deeb; font-weight: 600; }
.card { background: #101d30; border: 1px solid #243650; border-radius: 14px; padding: 16px; }
.chip { background: #263238; border-radius: 999px; padding: 4px 12px; font-size: 12px; color: #b0bec5; }
button, select, input { font: inherit; }
button { background: #16c978; color: #fff; border: 0; border-radius: 10px; padding: 12px 16px; font-weight: 600; cursor: pointer; }
button.ghost { background: #3a3a3a; } button.danger { background: #b3261e; } button.small { padding: 7px 12px; font-size: 13px; }
button:disabled { background: #3a3a3a; color: #888; cursor: not-allowed; }
.pick { width: 100%; text-align: left; background: #14243a; border: 1px solid #3a3a3a; font-weight: 500; word-break: break-all; margin-bottom: 14px; }
select, input[type=text], input[type=number] { width: 100%; background: #14243a; color: #eee; border: 1px solid #3a3a3a; border-radius: 10px; padding: 11px; margin-bottom: 14px; }
.row { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
.grow { flex: 1; min-width: 0; }
.err { color: #e57373; min-height: 1.3em; margin: 8px 0 0; }
.big { font-size: 34px; letter-spacing: 6px; font-weight: 700; font-variant-numeric: tabular-nums; }
.code { font-size: 22px; letter-spacing: 3px; font-weight: 700; }
.kv { display: flex; justify-content: space-between; gap: 12px; align-items: center; padding: 8px 0; border-bottom: 1px solid #2a2a2a; }
.kv span:first-child { color: #9e9e9e; font-size: 13px; } .link { word-break: break-all; color: #8cc8ff; font-size: 14px; }
#qrBox { background: #fff; border-radius: 12px; padding: 6px; width: min(80vw, 300px); margin: 0 auto 12px; }
#qrBox svg { width: 100%; height: auto; display: block; }
#events { max-height: 220px; overflow-y: auto; font-size: 13px; margin: 0; padding: 0; list-style: none; }
#events li { padding: 5px 0; border-bottom: 1px solid #2a2a2a; color: #cfcfcf; } #events li time { color: #888; margin-right: 8px; }
.backdrop { position: fixed; inset: 0; background: rgba(0,0,0,.7); display: flex; align-items: flex-end; justify-content: center; z-index: 10; }
.backdrop[hidden] { display: none; }
.sheet { background: #101d30; width: min(640px, 100%); max-height: 86vh; border-radius: 16px 16px 0 0; padding: 16px; display: flex; flex-direction: column; gap: 10px; }
#dirList { overflow-y: auto; flex: 1; min-height: 180px; border: 1px solid #2f2f2f; border-radius: 10px; }
#dirList button { display: block; width: 100%; text-align: left; background: transparent; border-radius: 0; border-bottom: 1px solid #2a2a2a; font-weight: 500; }
#places { display: flex; gap: 6px; flex-wrap: wrap; }
.mono { font-family: ui-monospace, Menlo, Consolas, monospace; font-size: 13px; word-break: break-all; color: #cfcfcf; }
</style></head><body><main>
<header><h1><img class="brand-mark" src="/favicon.png" alt=""> LocalShare <span class="chip">host panel</span></h1><span id="networkChip" class="chip"></span></header>

<section id="setup" class="card" hidden>
  <h2>1 &middot; Folder to share (guests can browse and download)</h2>
  <button id="pickShared" class="pick" type="button"><span id="sharedLabel">Choose a folder&hellip;</span></button>
  <h2>2 &middot; Folder for files guests send you</h2>
  <button id="pickReceive" class="pick" type="button"><span id="receiveLabel"></span></button>
  <h2>3 &middot; Your Wi-Fi / hotspot address</h2>
  <input id="ipInput" type="text" list="ipList" autocomplete="off" inputmode="decimal" placeholder="e.g. 192.168.1.20">
  <datalist id="ipList"></datalist>
  <h2>4 &middot; Stop automatically after</h2>
  <select id="minutes">
    <option value="0">Never (I will stop it myself)</option><option value="15">15 minutes</option><option value="30">30 minutes</option>
    <option value="60">1 hour</option><option value="120">2 hours</option><option value="240">4 hours</option>
  </select>
  <button id="startBtn" type="button" style="width:100%;font-size:17px">Start sharing</button>
  <p id="setupError" class="err" role="alert"></p>
</section>

<section id="running" hidden>
  <div class="card" style="text-align:center">
    <div id="qrBox"></div>
    <div class="muted" style="color:#aaa;font-size:13px">Guests scan this, then type the PIN</div>
    <div style="margin:10px 0 2px;color:#9e9e9e;font-size:13px">PIN</div><div id="pin" class="big"></div>
  </div>
  <div class="card">
    <h2>Manual join (if a guest cannot scan)</h2>
    <div class="kv"><span>Address</span><span class="link grow" id="joinUrl" style="text-align:right"></span><button class="small ghost" data-copy="joinUrl" type="button">Copy</button></div>
    <div class="kv"><span>Join code</span><span class="code" id="joinCode"></span><button class="small ghost" data-copy="joinCode" type="button">Copy</button></div>
    <div class="kv"><span>Full session link</span><span class="link grow" id="sessionUrl" style="text-align:right"></span><button class="small ghost" data-copy="sessionUrl" type="button">Copy</button></div>
    <p id="networkNote" style="color:#9e9e9e;font-size:12px;margin:8px 0 0"></p>
  </div>
  <div class="card">
    <div class="kv"><span>Guests connected</span><b id="guests">0</b></div>
    <div class="kv"><span>Time left</span><b id="remaining"></b></div>
    <div class="kv"><span>Sharing</span><span class="mono grow" id="sharedPath" style="text-align:right"></span></div>
    <div class="kv"><span>Received files go to</span><span class="mono grow" id="receivePath" style="text-align:right"></span></div>
    <div class="row" style="margin-top:12px">
      <button id="extendBtn" class="ghost" type="button">+15 min</button>
      <button id="stopBtn" class="danger" type="button">Stop sharing</button>
    </div>
  </div>
  <div class="card"><h2>Activity</h2><ul id="events"></ul></div>
</section>
<div style="text-align:center"><button id="quitBtn" class="ghost small" type="button">Quit LocalShare</button></div>
</main>

<div id="pickerBackdrop" class="backdrop" hidden>
  <div class="sheet" role="dialog" aria-modal="true" aria-labelledby="pickerTitle">
    <h2 id="pickerTitle" style="margin:0;color:#eee;font-size:17px">Choose a folder</h2>
    <div id="places"></div>
    <div id="crumb" class="mono"></div>
    <div id="dirList"></div>
    <div class="row"><button id="pickerCancel" class="ghost grow" type="button">Cancel</button>
      <button id="pickerUse" class="grow" type="button">Use this folder</button></div>
  </div>
</div>
<script>
(function () {
'use strict';
const $ = (id) => document.getElementById(id);
const state = { data: null, shared: '', receive: '', picker: null, pickerPath: '', setupSeeded: false, lastQr: '' };

async function api(path, method, body) {
  const options = { method: method || 'GET', headers: { 'X-LocalShare-Host': '1' } };
  if (body !== undefined) { options.headers['Content-Type'] = 'application/json'; options.body = JSON.stringify(body); }
  const response = await fetch(path, options);
  let payload = {};
  try { payload = await response.json(); } catch (error) { /* non-JSON error body */ }
  if (!response.ok) throw new Error(payload.error || ('Request failed (' + response.status + ')'));
  return payload;
}
function fmtTime(seconds) {
  if (seconds === null || seconds === undefined) return 'No limit';
  const h = Math.floor(seconds / 3600), m = Math.floor((seconds % 3600) / 60), s = seconds % 60;
  return (h ? h + ':' + String(m).padStart(2, '0') : m) + ':' + String(s).padStart(2, '0');
}
function render(data) {
  state.data = data;
  $('networkChip').textContent = data.network_label + ' \u00b7 ' + data.network_status;
  $('setup').hidden = data.active;
  $('running').hidden = !data.active;
  if (!data.active) {
    if (!state.setupSeeded) {
      state.setupSeeded = true;
      state.shared = data.settings.shared || '';
      state.receive = data.settings.receive || data.default_receive;
      $('ipInput').value = data.host_ip;
      if (data.settings.minutes !== undefined) $('minutes').value = String(data.settings.minutes);
    }
    $('sharedLabel').textContent = state.shared || 'Choose a folder\u2026';
    $('receiveLabel').textContent = state.receive;
    const list = $('ipList');
    list.replaceChildren(...data.ips.map((ip) => { const o = document.createElement('option'); o.value = ip; return o; }));
    return;
  }
  state.setupSeeded = false;
  if (state.lastQr !== data.session_url) { $('qrBox').innerHTML = data.qr_svg; state.lastQr = data.session_url; }
  $('pin').textContent = data.pin;
  $('joinUrl').textContent = data.friendly_url;
  $('joinCode').textContent = data.join_code;
  $('sessionUrl').textContent = data.session_url;
  $('networkNote').textContent = 'Use the IP address above, then enter the join code and PIN. The QR code is the most reliable way to join. LocalShare does not depend on a custom DNS suffix.';
  $('guests').textContent = String(data.guests);
  $('remaining').textContent = fmtTime(data.remaining);
  $('sharedPath').textContent = data.shared_root;
  $('receivePath').textContent = data.receive_dir;
  const events = $('events');
  events.replaceChildren(...data.events.slice().reverse().map((event) => {
    const li = document.createElement('li');
    const time = document.createElement('time');
    time.textContent = new Date(event.t * 1000).toLocaleTimeString();
    li.append(time, document.createTextNode(event.text));
    return li;
  }));
}
async function refresh() {
  try { render(await api('/host/api/state')); } catch (error) { $('networkChip').textContent = 'host panel offline'; }
}

// ---- folder picker
async function loadDir(path) {
  try {
    const data = await api('/host/api/browse?path=' + encodeURIComponent(path || ''));
    state.pickerPath = data.path;
    $('crumb').textContent = data.path || 'Drives';
    $('pickerUse').disabled = !data.path;
    $('places').replaceChildren(...data.places.map((place) => {
      const b = document.createElement('button'); b.className = 'small ghost'; b.type = 'button'; b.textContent = place.label;
      b.addEventListener('click', () => loadDir(place.path)); return b;
    }));
    const rows = [];
    if (data.parent !== null) rows.push({ label: '\u2191 Up', path: data.parent });
    data.dirs.forEach((d) => rows.push({ label: '\ud83d\udcc1 ' + d.name, path: d.path }));
    $('dirList').replaceChildren(...rows.map((row) => {
      const b = document.createElement('button'); b.type = 'button'; b.textContent = row.label;
      b.addEventListener('click', () => loadDir(row.path)); return b;
    }));
    if (rows.length === 0) $('dirList').textContent = 'No sub-folders here';
  } catch (error) { $('dirList').textContent = error.message; }
}
function openPicker(target) {
  state.picker = target;
  $('pickerTitle').textContent = target === 'shared' ? 'Choose the folder to share' : 'Choose where received files go';
  $('pickerBackdrop').hidden = false;
  loadDir(target === 'shared' ? state.shared : state.receive);
}
$('pickShared').addEventListener('click', () => openPicker('shared'));
$('pickReceive').addEventListener('click', () => openPicker('receive'));
$('pickerCancel').addEventListener('click', () => { $('pickerBackdrop').hidden = true; });
$('pickerUse').addEventListener('click', () => {
  if (!state.pickerPath) return;
  state[state.picker] = state.pickerPath;
  $('pickerBackdrop').hidden = true;
  $('sharedLabel').textContent = state.shared || 'Choose a folder\u2026';
  $('receiveLabel').textContent = state.receive;
});

// ---- actions
$('startBtn').addEventListener('click', async () => {
  $('setupError').textContent = '';
  if (!state.shared) { $('setupError').textContent = 'Choose the folder to share first.'; return; }
  $('startBtn').disabled = true;
  try {
    render(await api('/host/api/start', 'POST', { shared: state.shared, receive: state.receive,
      host_ip: $('ipInput').value.trim(), minutes: Number($('minutes').value) }));
  } catch (error) { $('setupError').textContent = error.message; }
  $('startBtn').disabled = false;
});
$('stopBtn').addEventListener('click', async () => {
  if (!window.confirm('Stop sharing? All guests will be disconnected.')) return;
  try { render(await api('/host/api/stop', 'POST', {})); } catch (error) { window.alert(error.message); }
});
$('extendBtn').addEventListener('click', async () => {
  try { render(await api('/host/api/extend', 'POST', { minutes: 15 })); } catch (error) { window.alert(error.message); }
});
$('quitBtn').addEventListener('click', async () => {
  if (!window.confirm('Quit LocalShare completely?')) return;
  try { await api('/host/api/quit', 'POST', {}); } catch (error) { /* server closing */ }
  document.body.innerHTML = `
    <main class="stopped-screen">
      <div class="stopped-orbit" aria-hidden="true">
        <svg viewBox="0 0 220 220" role="img">
          <defs>
            <linearGradient id="stoppedGlow" x1="0" y1="0" x2="1" y2="1">
              <stop offset="0" stop-color="#16c978"/>
              <stop offset="1" stop-color="#80e5b3"/>
            </linearGradient>
          </defs>
          <circle class="orbit orbit-one" cx="110" cy="110" r="78"/>
          <circle class="orbit orbit-two" cx="110" cy="110" r="58"/>
          <circle cx="110" cy="110" r="31" fill="url(#stoppedGlow)"/>
          <path d="M110 91v38M91 110h38" fill="none" stroke="#fff" stroke-width="9" stroke-linecap="round" opacity=".86"/>
          <circle class="orbit-dot dot-one" cx="188" cy="110" r="7" fill="#16c978"/>
          <circle class="orbit-dot dot-two" cx="110" cy="52" r="5" fill="#80e5b3"/>
        </svg>
      </div>
      <h1>LocalShare has stopped</h1>
      <p>All guest sessions have ended.</p>
      <button id="closeStopped" type="button">Close LocalShare</button>
    </main>`;
  const style = document.createElement('style');
  style.textContent = `
    .stopped-screen {
      min-height: 100vh;
      box-sizing: border-box;
      display: flex;
      flex-direction: column;
      align-items: center;
      justify-content: center;
      padding: 32px;
      text-align: center;
      background:
        radial-gradient(circle at 50% 42%, rgba(22,201,120,.1), transparent 180px),
        #07101f;
    }
    .stopped-orbit {
      width: min(220px, 55vw);
      margin-bottom: 12px;
      filter: drop-shadow(0 18px 30px rgba(22,201,120,.14));
    }
    .stopped-orbit svg { width: 100%; display: block; }
    .orbit {
      fill: none;
      stroke: #16c978;
      stroke-width: 2;
      stroke-dasharray: 5 9;
      opacity: .38;
      transform-origin: 110px 110px;
    }
    .orbit-one { animation: stopped-spin 18s linear infinite; }
    .orbit-two { stroke: #80e5b3; animation: stopped-spin 12s linear infinite reverse; }
    .orbit-dot { transform-origin: 110px 110px; }
    .dot-one { animation: stopped-pulse 2.4s ease-in-out infinite; }
    .dot-two { animation: stopped-pulse 2.4s ease-in-out infinite .8s; }
    .stopped-screen h1 { margin: 8px 0 8px; color: #f2f2f2; font-size: 30px; }
    .stopped-screen p { margin: 0 0 24px; color: #aaa; }
    #closeStopped {
      min-width: 180px;
      padding: 12px 18px;
      border: 1px solid #243650;
      border-radius: 12px;
      background: #16c978;
      color: #fff;
      cursor: pointer;
      font-weight: 700;
      transition: transform .15s ease, background .15s ease;
    }
    #closeStopped:hover { background: #12ad67; transform: translateY(-1px); }
    #closeStopped:active { transform: translateY(1px); }
    @keyframes stopped-spin { to { transform: rotate(360deg); } }
    @keyframes stopped-pulse {
      0%, 100% { opacity: .35; }
      50% { opacity: 1; }
    }
    @media (prefers-reduced-motion: reduce) {
      .orbit-one, .orbit-two, .orbit-dot { animation: none; }
    }
  `;
  document.head.append(style);
  document.getElementById('closeStopped').addEventListener('click', () => window.close());
});
document.querySelectorAll('[data-copy]').forEach((button) => {
  button.addEventListener('click', async () => {
    const text = $(button.dataset.copy).textContent;
    try { await navigator.clipboard.writeText(text); button.textContent = 'Copied'; }
    catch (error) { window.prompt('Copy this text:', text); }
    setTimeout(() => { button.textContent = 'Copy'; }, 1500);
  });
});
refresh();
setInterval(refresh, 2000);
})();
</script></body></html>"""

HOST_QR_TEMPLATE = r"""<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="referrer" content="no-referrer"><link rel="icon" type="image/png" href="/favicon.png"><title>LocalShare host QR</title><style>
body{background:#121212;color:#eee;font-family:system-ui;margin:24px;text-align:center}
svg{width:min(88vw,460px);height:auto;border-radius:8px}
code{word-break:break-all;color:#64b5f6}</style>
<h2>LocalShare session QR</h2>
<p>Let guests scan this code, then give them the PIN shown in the host panel or terminal.<br>The PIN is intentionally not shown here.</p>
@@SVG@@<p><code>@@URL@@</code></p>"""


# ---------------------------------------------------------------------------
# Host-panel helpers
# ---------------------------------------------------------------------------
def browse_directories(path_str: str) -> dict:
    """List sub-folders of `path_str` for the host-panel folder picker (host-only API)."""
    home = Path.home()
    places = []
    for label, candidate in (("Downloads", get_downloads_directory()), ("Documents", home / "Documents"),
                             ("Pictures", home / "Pictures"), ("Music", home / "Music"), ("Home", home)):
        if candidate.is_dir():
            places.append({"label": label, "path": str(candidate)})
    for android in ("/storage/emulated/0", "/sdcard"):
        if Path(android).is_dir():
            places.insert(0, {"label": "Phone storage", "path": android})
            break
    if sys.platform == "win32":
        places.append({"label": "Drives", "path": "::drives"})

    if path_str == "::drives":
        drives = [f"{letter}:\\" for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ" if os.path.exists(f"{letter}:\\")]
        return {"path": "", "parent": None, "places": places,
                "dirs": [{"name": drive, "path": drive} for drive in drives]}

    start = Path(path_str).expanduser() if path_str else (Path(places[0]["path"]) if places else home)
    if not start.is_dir():
        start = home
    folder = start.resolve()
    dirs = []
    for item in sorted(folder.iterdir(), key=lambda p: p.name.casefold()):
        try:
            if item.is_dir() and not item.name.startswith("."):
                dirs.append({"name": item.name, "path": str(item)})
        except OSError:
            continue
    parent: Optional[str] = None if folder == folder.parent else str(folder.parent)
    if parent is None and sys.platform == "win32":
        parent = "::drives"
    return {"path": str(folder), "parent": parent, "dirs": dirs, "places": places}


# ---------------------------------------------------------------------------
# HTTP server
# ---------------------------------------------------------------------------
class TwoWayShareHandler(http.server.BaseHTTPRequestHandler):
    """Guest file browser/transfer endpoints plus the host-only control panel."""

    server_version = "LocalShare/1.0"
    protocol_version = "HTTP/1.1"
    timeout = SOCKET_TIMEOUT_SECONDS

    # -- convenience accessors ------------------------------------------------
    @property
    def session_id(self) -> str:
        return self.server.session_id or ""  # type: ignore[attr-defined]

    @property
    def shared_root(self) -> Path:
        return self.server.shared_root  # type: ignore[attr-defined]

    @property
    def receive_dir(self) -> Path:
        return self.server.receive_dir  # type: ignore[attr-defined]

    def log_message(self, message_format: str, *args: object) -> None:
        text = message_format % args
        if self.server.session_id:  # type: ignore[attr-defined]
            text = text.replace(self.server.session_id, "<session>")  # type: ignore[attr-defined]
        print(f"[Activity] {self.client_address[0]} -> {text}")

    # -- response helpers -----------------------------------------------------
    def _send_bytes(self, status: int, body: bytes, content_type: str = "text/plain; charset=utf-8",
                    extra_headers: tuple[tuple[str, str], ...] = ()) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        if content_type.startswith(("text/html", "application/json")):
            self.send_header("Cache-Control", "no-store")
        for key, value in extra_headers:
            self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _send_json(self, status: int, payload: object) -> None:
        self._send_bytes(status, json.dumps(payload).encode("utf-8"), "application/json; charset=utf-8")

    def _send_busy(self) -> None:
        """Reject an over-limit transfer. The connection is closed because a request body may be unread."""
        self.close_connection = True
        self._send_bytes(503, b"Too many simultaneous transfers", extra_headers=(("Retry-After", "2"), ("Connection", "close")))

    def _redirect(self, location: str) -> None:
        self.send_response(303)
        self.send_header("Location", location)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _wants_status_codes(self) -> bool:
        return self.headers.get("X-Requested-With") == "LocalShare"

    # -- authentication -------------------------------------------------------
    def _session_token(self) -> Optional[str]:
        """Return the guest token if it is currently valid, else None."""
        token = ""
        for part in self.headers.get("Cookie", "").split(";"):
            key, separator, value = part.strip().partition("=")
            if separator and key == "guest":
                token = value
                break
        if not token:
            return None
        with self.server.auth_lock:  # type: ignore[attr-defined]
            expiry = self.server.guest_sessions.get(token)  # type: ignore[attr-defined]
            if expiry is not None and expiry > time.time():
                return token
            self.server.guest_sessions.pop(token, None)  # type: ignore[attr-defined]
        return None

    def _require_guest(self) -> Optional[str]:
        token = self._session_token()
        if token is None:
            if self._wants_status_codes():
                self.send_error(401, "Authentication required")
            else:
                self._redirect(f"/s/{self.session_id}/login")
        return token

    def _subpath(self, url_path: str) -> Optional[str]:
        """Return the path below /s/<session>, always starting with '/', or None if outside the session."""
        if not self.server.active or not self.server.session_id:  # type: ignore[attr-defined]
            return None
        prefix = f"/s/{self.session_id}"
        if url_path == prefix:
            return "/"
        if url_path.startswith(prefix + "/"):
            return url_path[len(prefix):]
        return None

    def _read_form(self) -> Optional[dict[str, list[str]]]:
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length < 0 or length > MAX_LOGIN_BODY_BYTES:
                return None
            return urllib.parse.parse_qs(self.rfile.read(length).decode("utf-8"))
        except (ValueError, UnicodeError):
            return None

    def _serve_login(self, error: str = "", status: int = 200, extra: tuple[tuple[str, str], ...] = ()) -> None:
        error_html = f'<p class="err">{html.escape(error)}</p>' if error else ""
        page = fill_template(LOGIN_TEMPLATE, {"SID": self.session_id, "ERROR": error_html})
        self._send_bytes(status, page.encode(), "text/html; charset=utf-8", extra)

    def _serve_join(self, error: str = "", status: int = 200, extra: tuple[tuple[str, str], ...] = ()) -> None:
        error_html = f'<p class="err">{html.escape(error)}</p>' if error else ""
        body = JOIN_FORM if self.server.active else '<p>The host is not sharing right now. Ask them to start LocalShare.</p>'  # type: ignore[attr-defined]
        page = fill_template(JOIN_TEMPLATE, {"ERROR": error_html, "BODY": body})
        self._send_bytes(status, page.encode(), "text/html; charset=utf-8", extra)

    def _locked_out(self) -> bool:
        if self.server.is_locked(self.client_address[0]):  # type: ignore[attr-defined]
            self.close_connection = True
            return True
        return False

    def _login_post(self) -> None:
        server = self.server
        ip = self.client_address[0]
        if self._locked_out():
            self._serve_login("Too many incorrect attempts. Wait a few minutes and try again.", 429,
                              (("Retry-After", str(PIN_WINDOW_SECONDS)), ("Connection", "close")))
            return
        data = self._read_form()
        if data is None:
            self.send_error(400, "Invalid login request")
            return
        supplied = data.get("pin", [""])[0]
        # Bytes comparison: compare_digest raises TypeError on non-ASCII str input.
        if not secrets.compare_digest(supplied.encode("utf-8"), server.pin.encode("utf-8")):  # type: ignore[attr-defined]
            server.register_failure(ip)  # type: ignore[attr-defined]
            self._serve_login("Incorrect PIN.", 403)
            return
        token = secrets.token_urlsafe(32)
        now = time.time()
        with server.auth_lock:  # type: ignore[attr-defined]
            server.guest_sessions = {t: e for t, e in server.guest_sessions.items() if e > now}  # type: ignore[attr-defined]
            server.guest_sessions[token] = now + GUEST_SESSION_SECONDS  # type: ignore[attr-defined]
        server.clear_failures(ip)  # type: ignore[attr-defined]
        server.log_event("login", f"{ip} joined")  # type: ignore[attr-defined]
        self.send_response(303)
        self.send_header("Location", f"/s/{self.session_id}/")
        self.send_header("Set-Cookie", f"guest={token}; HttpOnly; SameSite=Strict; Max-Age={GUEST_SESSION_SECONDS}; Path=/s/{self.session_id}/")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _join_post(self) -> None:
        server = self.server
        if not server.active:  # type: ignore[attr-defined]
            self._redirect("/")
            return
        if self._locked_out():
            self._serve_join("Too many incorrect attempts. Wait a few minutes and try again.", 429,
                             (("Retry-After", str(PIN_WINDOW_SECONDS)), ("Connection", "close")))
            return
        data = self._read_form()
        if data is None:
            self.send_error(400, "Invalid request")
            return
        supplied = normalize_join_code(data.get("code", [""])[0])
        if not secrets.compare_digest(supplied.encode("utf-8"), server.join_code.encode("utf-8")):  # type: ignore[attr-defined]
            server.register_failure(self.client_address[0])  # type: ignore[attr-defined]
            self._serve_join("That code is not right.", 403)
            return
        self._redirect(f"/s/{self.session_id}/login")

    # -- filesystem confinement ----------------------------------------------
    def _confine(self, relative: str) -> Optional[Path]:
        """Resolve a decoded relative path; reject traversal, symlink escapes and the receiving inbox."""
        if "\x00" in relative or "\\" in relative:
            return None
        try:
            candidate = (self.shared_root / relative.lstrip("/")).resolve(strict=False)
            candidate.relative_to(self.shared_root)
            try:
                candidate.relative_to(self.receive_dir)
                return None
            except ValueError:
                pass
        except (OSError, ValueError):
            return None
        return candidate

    def _resolve_shared_path(self, sub_path: str) -> Optional[Path]:
        return self._confine(urllib.parse.unquote(sub_path))

    # -- host-only access control --------------------------------------------
    def _host_ok(self, write: bool = False) -> bool:
        """Only the host device itself, addressed by a host name we know (blocks DNS rebinding), may pass."""
        server = self.server
        if self.client_address[0] not in server.local_addresses():  # type: ignore[attr-defined]
            self.send_error(404, "Not found")
            return False
        host_header = self.headers.get("Host", "")
        hostname = urllib.parse.urlsplit("//" + host_header).hostname or ""
        if hostname not in {"127.0.0.1", "localhost", "::1"} | server.local_addresses():  # type: ignore[attr-defined]
            self.send_error(403, "Unexpected host name")
            return False
        if write:
            origin = self.headers.get("Origin")
            if self.headers.get("X-LocalShare-Host") != "1" or (origin and urllib.parse.urlsplit(origin).netloc != host_header):
                self.send_error(403, "Host panel requests only")
                return False
        return True

    # -- GET / HEAD -----------------------------------------------------------
    def do_GET(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler API
        split = urllib.parse.urlsplit(self.path)
        url_path = split.path

        if url_path == "/favicon.png":
            self._send_bytes(200, base64.b64decode(FAVICON_PNG_B64), "image/png", extra_headers=(("Cache-Control", "public, max-age=86400"),))
            return
        if url_path == "/":
            self._serve_join()
            return
        if url_path in ("/host", "/host/"):
            if self._host_ok():
                self._send_bytes(200, HOST_PAGE_TEMPLATE.encode("utf-8"), "text/html; charset=utf-8")
            return
        if url_path == "/host/qr":
            self._serve_host_qr()
            return
        if url_path.startswith("/host/api/"):
            if self._host_ok():
                self._host_api_get(url_path, split.query)
            return

        sub_path = self._subpath(url_path)
        if sub_path is None:
            # Deliberately no redirect: it would reveal the session identifier to anyone probing the port.
            self.send_error(404, "Not found")
            return
        if sub_path == "/login":
            self._serve_login()
            return
        token = self._require_guest()
        if token is None:
            return
        if url_path == f"/s/{self.session_id}":
            self._redirect(f"/s/{self.session_id}/")
            return
        if sub_path == "/status":
            self._send_json(200, {"remaining": self.server.remaining_seconds()})  # type: ignore[attr-defined]
            return
        if sub_path == "/zip":
            self._serve_zip(token, split.query)
            return

        target = self._resolve_shared_path(sub_path)
        if target is None:
            self.send_error(403, "Path is outside the shared directory")
            return
        if not target.exists():
            self.send_error(404, "File or directory not found")
            return
        try:
            if target.is_dir():
                self._serve_directory(target)
            elif target.is_file():
                self._serve_file(target, token)
            else:
                self.send_error(403, "Unsupported filesystem entry")
        except PermissionError:
            self.send_error(403, "Permission denied")
        except OSError as exc:
            print(f"[File access error] {exc}")
            self.send_error(500, "Unable to access this item")

    def do_HEAD(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler API
        self.do_GET()

    def _serve_host_qr(self) -> None:
        """Host-only crisp QR page: only reachable from this machine, never from guests."""
        if not self._host_ok():
            return
        if not self.server.active:  # type: ignore[attr-defined]
            self._send_bytes(200, b"Not sharing yet. Start sharing from the host panel first.")
            return
        page = fill_template(HOST_QR_TEMPLATE, {
            "SVG": build_qr_svg(self.server.session_url),  # type: ignore[attr-defined]
            "URL": html.escape(self.server.session_url),  # type: ignore[attr-defined]
        })
        self._send_bytes(200, page.encode("utf-8"), "text/html; charset=utf-8")

    def _host_api_get(self, url_path: str, query: str) -> None:
        if url_path == "/host/api/state":
            self._send_json(200, self.server.snapshot())  # type: ignore[attr-defined]
        elif url_path == "/host/api/browse":
            requested = urllib.parse.parse_qs(query).get("path", [""])[0]
            try:
                self._send_json(200, browse_directories(requested))
            except OSError as exc:
                self._send_json(403, {"error": f"Cannot open that folder: {exc.strerror or exc}"})
        else:
            self.send_error(404, "Unknown endpoint")

    def _serve_directory(self, directory: Path) -> None:
        relative = directory.relative_to(self.shared_root).as_posix()
        display_path = "/" + relative if relative != "." else "/"
        base = f"/s/{self.session_id}/"
        try:
            entries = list(directory.iterdir())
        except OSError:
            self.send_error(403, "No permission to list this directory")
            return
        entries = [entry for entry in entries if not entry.name.startswith(".")]
        entries.sort(key=lambda item: (not item.is_dir(), item.name.casefold()))

        rows: list[str] = []
        if directory != self.shared_root:
            parent = directory.parent.relative_to(self.shared_root).as_posix()
            parent_url = base + (urllib.parse.quote(parent, safe="/") if parent != "." else "")
            rows.append('<li><a class="file-link dir-link" href="' + html.escape(parent_url, quote=True) + '">\U0001F4C1 ..</a>'
                        '<span class="fsize">Parent folder</span></li>')
        for entry in entries:
            try:
                is_directory = entry.is_dir()
                resolved = entry.resolve(strict=False)
                resolved.relative_to(self.shared_root)       # symlinks cannot lead outside the root
                try:
                    resolved.relative_to(self.receive_dir)
                    continue
                except ValueError:
                    pass
                if is_directory and entry.is_symlink():
                    continue                                  # symlinked directories are not traversable
                relative_entry = entry.relative_to(self.shared_root).as_posix()
                href = html.escape(base + urllib.parse.quote(relative_entry, safe="/"), quote=True)
                label = html.escape(entry.name)
                if is_directory:
                    rows.append(f'<li><a class="file-link dir-link" href="{href}">\U0001F4C1 {label}/</a><span class="fsize">Folder</span></li>')
                elif entry.is_file():
                    size = entry.stat().st_size
                    attr_name = html.escape(entry.name, quote=True)
                    rows.append(
                        f'<li class="file-row"><input type="checkbox" class="sel" data-name="{attr_name}" data-href="{href}" data-size="{size}" aria-label="Select {attr_name}">'
                        f'<span class="file-name" data-name="{attr_name}">\U0001F4C4 {label}</span>'
                        f'<span class="fsize">{format_bytes(size)}</span></li>')
            except (OSError, ValueError):
                continue
        page = fill_template(PAGE_TEMPLATE, {
            "TITLE": html.escape(display_path),
            "ROWS": "\n".join(rows),
            "SID": self.session_id,
            "DIR": html.escape(urllib.parse.quote("" if relative == "." else relative, safe=""), quote=True),
        })
        self._send_bytes(200, page.encode("utf-8"), "text/html; charset=utf-8")

    # -- downloads (single files and ZIP), with byte-range support ------------
    def _serve_file(self, file_path: Path, token: str) -> None:
        content_type = mimetypes.guess_type(file_path.name)[0] or "application/octet-stream"
        try:
            source = file_path.open("rb")     # open first so a permission error is reported before headers
        except PermissionError:
            self.send_error(403, "Permission denied")
            return
        with source:
            total = os.fstat(source.fileno()).st_size

            def produce(start: int, end: int):
                source.seek(start)
                remaining = end - start + 1
                while remaining:
                    chunk = source.read(min(CHUNK_SIZE, remaining))
                    if not chunk:
                        raise OSError("file changed during transfer")
                    remaining -= len(chunk)
                    yield chunk

            self._send_stream(token, total, file_path.name, content_type, produce)

    def _serve_zip(self, token: str, query: str) -> None:
        params = urllib.parse.parse_qs(query, keep_blank_values=True)
        rel_dir = params.get("dir", [""])[0].strip("/")
        base_dir = self._confine(rel_dir)
        if base_dir is None or not base_dir.is_dir():
            self.send_error(404, "Folder not found")
            return
        requested = params.get("f")
        try:
            names = [e.name for e in sorted(base_dir.iterdir(), key=lambda p: p.name.casefold())] if requested is None else requested
        except OSError:
            self.send_error(403, "No permission to list this folder")
            return
        files: list[tuple[str, Path]] = []
        seen: set[str] = set()
        for name in names:
            if not name or name in seen or name.startswith(".") or "/" in name or "\\" in name or "\x00" in name:
                if requested is not None and name not in seen:
                    self.send_error(400, "Invalid file name")
                    return
                continue
            seen.add(name)
            target = self._confine((rel_dir + "/" if rel_dir else "") + name)
            try:
                if target is not None and target.is_file():
                    files.append((name, target))
            except OSError:
                continue
        if not files:
            self.send_error(404, "No files to archive")
            return
        try:
            plan = ZipPlan(files, self.server.zip_crc_cache)  # type: ignore[attr-defined]
        except ValueError as exc:
            self.send_error(413, str(exc))
            return
        except OSError:
            self.send_error(500, "Unable to read the selected files")
            return
        folder = base_dir.name if base_dir != self.shared_root else "shared"
        safe = re.sub(r"[^A-Za-z0-9._-]+", "_", folder).strip("_") or "shared"
        self._send_stream(token, plan.total_size, f"LocalShare_{safe}_{len(files)}files.zip", "application/zip", plan.iter_range)

    def _send_stream(self, token: str, total: int, filename: str, content_type: str, producer) -> None:
        """Send `total` bytes produced by producer(start, end), honouring a single Range request."""
        requested = parse_byte_range(self.headers.get("Range"), total)
        if requested == "invalid":
            self._send_bytes(416, b"", extra_headers=(("Content-Range", f"bytes */{total}"),))
            return
        start, end = requested if requested else (0, total - 1)
        length = end - start + 1 if total else 0
        limiter: TransferLimiter = self.server.download_limiter  # type: ignore[attr-defined]
        counted = self.command != "HEAD"
        if counted and not limiter.acquire(token):
            self._send_busy()
            return
        try:
            self.send_response(206 if requested else 200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(length))
            self.send_header("Accept-Ranges", "bytes")
            if requested:
                self.send_header("Content-Range", f"bytes {start}-{end}/{total}")
            self.send_header("Content-Disposition", f"attachment; filename*=UTF-8''{urllib.parse.quote(filename, safe='')}")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            if not counted or length == 0:
                return
            if start == 0:
                self.server.log_event("download", f"{self.client_address[0]} downloading {filename}")  # type: ignore[attr-defined]
            sent = 0
            try:
                for chunk in producer(start, end):
                    self.wfile.write(chunk)
                    sent += len(chunk)
            except OSError as exc:               # client left, timed out, or a file could not be read
                self.close_connection = True
                print(f"[Download interrupted] {self.client_address[0]} -> {filename}: {exc}")
                return
            if sent != length:
                self.close_connection = True
            elif end == total - 1:
                self.server.log_event("download", f"{self.client_address[0]} finished {filename}")  # type: ignore[attr-defined]
        finally:
            if counted:
                limiter.release(token)

    # -- POST (login, join, upload, host actions) -------------------------------
    def do_POST(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler API
        post_path = urllib.parse.urlsplit(self.path).path
        if post_path == "/join":
            self._join_post()
        elif post_path.startswith("/host/api/"):
            if self._host_ok(write=True):
                self._host_api_post(post_path)
        elif self.server.active and post_path == f"/s/{self.session_id}/login":  # type: ignore[attr-defined]
            self._login_post()
        elif self.server.active and post_path == f"/s/{self.session_id}/upload":  # type: ignore[attr-defined]
            self._handle_upload()
        elif self.server.active and post_path == f"/s/{self.session_id}/upload/start":  # type: ignore[attr-defined]
            self._upload_start()
        elif self.server.active and post_path == f"/s/{self.session_id}/upload/chunk":  # type: ignore[attr-defined]
            self._upload_chunk()
        elif self.server.active and post_path == f"/s/{self.session_id}/upload/finish":  # type: ignore[attr-defined]
            self._upload_finish()
        elif self.server.active and post_path == f"/s/{self.session_id}/upload/cancel":  # type: ignore[attr-defined]
            self._upload_cancel()
        else:
            self.send_error(404, "Unknown endpoint")

    def _host_api_post(self, post_path: str) -> None:
        server = self.server
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 <= length <= 8192:
                raise ValueError("bad length")
            body = json.loads(self.rfile.read(length) or b"{}")
            if not isinstance(body, dict):
                raise ValueError("body must be an object")
        except (ValueError, UnicodeError):
            self._send_json(400, {"error": "Invalid request"})
            return
        try:
            if post_path == "/host/api/start":
                server.start_from_host(body)  # type: ignore[attr-defined]
            elif post_path == "/host/api/stop":
                server.end_session("Sharing stopped by the host")  # type: ignore[attr-defined]
            elif post_path == "/host/api/extend":
                server.extend(int(body.get("minutes", 15)))  # type: ignore[attr-defined]
            elif post_path == "/host/api/quit":
                self._send_json(200, {"ok": True})
                threading.Thread(target=server.shutdown, daemon=True).start()
                return
            else:
                self.send_error(404, "Unknown endpoint")
                return
        except (ValueError, OSError) as exc:
            self._send_json(400, {"error": str(exc)})
            return
        self._send_json(200, server.snapshot())  # type: ignore[attr-defined]

    def _discard_small_request_body(self) -> None:
        """Consume the tiny JSON body on control endpoints to preserve HTTP/1.1 framing."""
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self.close_connection = True
            return
        if not 0 <= length <= 8192:
            self.close_connection = True
            return
        if length:
            self.rfile.read(length)

    def _upload_start(self) -> None:
        token = self._require_guest_for_post()
        if token is None:
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 <= length <= 8192:
                raise ValueError
            body = json.loads(self.rfile.read(length) or b"{}")
            if not isinstance(body, dict):
                raise ValueError
            name = sanitize_filename(str(body.get("name") or ""))
            size = int(body.get("size"))
            if name is None or not 0 <= size <= MAX_UPLOAD_BYTES:
                raise ValueError
        except (ValueError, TypeError, UnicodeError):
            self._send_json(400, {"error": "Invalid upload metadata"})
            return
        try:
            self.receive_dir.mkdir(parents=True, exist_ok=True)
            if shutil.disk_usage(self.receive_dir).free < size:
                self._send_json(507, {"error": "Not enough free space on the host"})
                return
        except OSError:
            self._send_json(500, {"error": "Receiving directory is unavailable"})
            return
        upload_id = secrets.token_urlsafe(18)
        temp_path = self.receive_dir / f".localshare_{secrets.token_hex(12)}.part"
        try:
            with temp_path.open("xb"):
                pass
            with self.server.upload_jobs_lock:  # type: ignore[attr-defined]
                self.server.upload_jobs[upload_id] = {  # type: ignore[attr-defined]
                    "token": token, "name": name, "size": size, "received": 0,
                    "path": temp_path, "updated": time.time(),
                }
        except OSError:
            try:
                temp_path.unlink(missing_ok=True)
            except OSError:
                pass
            self._send_json(500, {"error": "Could not create temporary upload"})
            return
        self._send_json(200, {"upload_id": upload_id, "received": 0})

    def _get_upload_job(self, token: str):
        upload_id = self.headers.get("X-Upload-ID", "")
        with self.server.upload_jobs_lock:  # type: ignore[attr-defined]
            job = self.server.upload_jobs.get(upload_id)  # type: ignore[attr-defined]
            if not job or not secrets.compare_digest(job["token"], token):
                return None, upload_id
            return job, upload_id

    def _upload_chunk(self) -> None:
        token = self._require_guest_for_post()
        if token is None:
            return
        job, _ = self._get_upload_job(token)
        if job is None:
            self.send_error(404, "Upload session not found")
            return
        try:
            offset = int(self.headers.get("X-Upload-Offset", "-1"))
            length = int(self.headers.get("Content-Length", "-1"))
        except ValueError:
            self.close_connection = True
            self.send_error(400, "Invalid chunk headers")
            return
        if length <= 0 or length > UPLOAD_CHUNK_BYTES or offset < 0:
            self.close_connection = True
            self.send_error(400, "Invalid chunk size or offset")
            return
        limiter: TransferLimiter = self.server.upload_limiter  # type: ignore[attr-defined]
        if not limiter.acquire(token):
            self._send_busy()
            return
        try:
            with self.server.upload_jobs_lock:  # type: ignore[attr-defined]
                current = self.server.upload_jobs.get(self.headers.get("X-Upload-ID", ""))  # type: ignore[attr-defined]
                if current is not job:
                    self._send_json(404, {"error": "Upload session not found"})
                    return
                received = job["received"]
                if offset != received or offset + length > job["size"]:
                    try:
                        self.rfile.read(length)
                    except OSError:
                        self.close_connection = True
                    self._send_json(409, {"error": "Upload offset mismatch", "received": received})
                    return
                try:
                    with job["path"].open("r+b") as output:
                        output.seek(received)
                        remaining = length
                        while remaining:
                            chunk = self.rfile.read(min(CHUNK_SIZE, remaining))
                            if not chunk:
                                raise ConnectionError("Client disconnected during upload chunk")
                            output.write(chunk)
                            remaining -= len(chunk)
                        output.flush()
                    job["received"] = received + length
                    job["updated"] = time.time()
                except OSError as exc:
                    try:
                        with job["path"].open("r+b") as output:
                            output.truncate(received)
                    except OSError:
                        pass
                    self.close_connection = True
                    if not isinstance(exc, (ConnectionError, TimeoutError)):
                        print(f"[Upload chunk error] {exc!r}")
                    return
                self._send_json(200, {"received": job["received"]})
        finally:
            limiter.release(token)

    def _upload_finish(self) -> None:
        self._discard_small_request_body()
        token = self._require_guest_for_post()
        if token is None:
            return
        job, upload_id = self._get_upload_job(token)
        if job is None:
            self._send_json(404, {"error": "Upload session not found"})
            return
        with self.server.upload_jobs_lock:  # type: ignore[attr-defined]
            if job["received"] != job["size"]:
                self._send_json(409, {"error": "Upload is incomplete", "received": job["received"]})
                return
            try:
                with job["path"].open("r+b") as output:
                    output.flush()
                    os.fsync(output.fileno())
                destination = self._commit_upload(job["path"], job["name"])
            except OSError as exc:
                self._send_json(500, {"error": f"Could not commit upload: {exc}"})
                return
            self.server.upload_jobs.pop(upload_id, None)  # type: ignore[attr-defined]
        self.server.log_event("upload", f"{self.client_address[0]} sent {destination.name} ({format_bytes(job['size'])})")  # type: ignore[attr-defined]
        self._send_json(200, {"ok": True, "name": destination.name})

    def _upload_cancel(self) -> None:
        self._discard_small_request_body()
        token = self._require_guest_for_post()
        if token is None:
            return
        job, upload_id = self._get_upload_job(token)
        if job is None:
            self._send_json(200, {"ok": True})
            return
        with self.server.upload_jobs_lock:  # type: ignore[attr-defined]
            removed = self.server.upload_jobs.pop(upload_id, None)  # type: ignore[attr-defined]
        if removed is job:
            try:
                job["path"].unlink(missing_ok=True)
            except OSError:
                pass
        self._send_json(200, {"ok": True})

    def _handle_upload(self) -> None:
        token = self._require_guest_for_post()
        if token is None:
            return
        try:
            decoded_name = urllib.parse.unquote(self.headers.get("X-Filename", "").strip())
        except (UnicodeError, ValueError):
            self.send_error(400, "Invalid filename encoding")
            return
        safe_name = sanitize_filename(decoded_name)
        if safe_name is None:
            self.send_error(400, "Invalid or missing filename")
            return
        try:
            content_length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            content_length = -1
        if content_length < 0:
            self.send_error(411, "A valid Content-Length is required")
            return
        if content_length > MAX_UPLOAD_BYTES:
            self.send_error(413, "Upload exceeds the configured size limit")
            return
        try:
            self.receive_dir.mkdir(parents=True, exist_ok=True)
            if not self.receive_dir.is_dir():
                raise OSError("Receiving path is not a directory")
            free_bytes = shutil.disk_usage(self.receive_dir).free
        except OSError as exc:
            print(f"[Upload error] Cannot prepare receiving directory: {exc}")
            self.send_error(500, "Receiving directory is unavailable")
            return
        if content_length > free_bytes:
            self.send_error(507, "Not enough free space on the host")
            return

        limiter: TransferLimiter = self.server.upload_limiter  # type: ignore[attr-defined]
        if not limiter.acquire(token):
            self._send_busy()
            return
        temp_path: Optional[Path] = None
        try:
            temp_path = self.receive_dir / f".{secrets.token_hex(8)}.part"
            started = time.perf_counter()
            received = 0
            try:
                with temp_path.open("xb") as output:
                    remaining = content_length
                    while remaining:
                        chunk = self.rfile.read(min(CHUNK_SIZE, remaining))
                        if not chunk:
                            raise ConnectionError("Client disconnected before upload completed")
                        output.write(chunk)
                        received += len(chunk)
                        remaining -= len(chunk)
                    output.flush()
                    try:
                        os.fsync(output.fileno())
                    except OSError as exc:
                        if exc.errno not in (errno.EINVAL, errno.ENOTSUP):
                            raise
                destination = self._commit_upload(temp_path, safe_name)
            except OSError as exc:                       # ConnectionError and timeouts are OSErrors
                print(f"[Upload failed] {self.client_address[0]} -> {safe_name}: {exc}")
                self.close_connection = True
                if not isinstance(exc, (ConnectionError, TimeoutError)) and getattr(exc, "errno", None) not in (errno.EPIPE, errno.ECONNRESET):
                    try:
                        self.send_error(500, "Upload did not complete")
                    except OSError:
                        pass
                return
            temp_path = None                             # committed; nothing to clean up
            elapsed = max(time.perf_counter() - started, 0.001)
            mb_size = received / (1024 * 1024)
            print(f"[Received from {self.client_address[0]}] {destination.name} ({mb_size:.2f} MB in {elapsed:.1f}s @ {mb_size / elapsed:.2f} MB/s)")
            self.server.log_event("upload", f"{self.client_address[0]} sent {destination.name} ({format_bytes(received)})")  # type: ignore[attr-defined]
            self._send_bytes(200, b"OK")
        finally:
            limiter.release(token)
            if temp_path is not None:
                try:
                    temp_path.unlink(missing_ok=True)
                except OSError:
                    pass

    def _require_guest_for_post(self) -> Optional[str]:
        token = self._session_token()
        if token is None:
            self.send_error(401, "Authentication required")
        return token

    def _commit_upload(self, temp_path: Path, filename: str) -> Path:
        """Move a finished temp file to a unique final name under one lock (no two uploads share a name)."""
        original = Path(filename)
        stem, suffix = original.stem, original.suffix
        with self.server.commit_lock:  # type: ignore[attr-defined]
            for index in range(10000):
                candidate = self.receive_dir / (filename if index == 0 else f"{stem}_{index}{suffix}")
                if not candidate.exists():
                    os.replace(temp_path, candidate)
                    return candidate
        raise OSError("Could not find a free destination filename")

    # -- DELETE (logout) ------------------------------------------------------
    def do_DELETE(self) -> None:  # noqa: N802
        """Allow a guest to cancel an upload or invalidate only their own token."""
        path = urllib.parse.urlsplit(self.path).path
        if not self.server.active:
            self.send_error(404, "Unknown endpoint")
            return
        if path == f"/s/{self.session_id}/upload/cancel":
            self._upload_cancel()
            return
        if path != f"/s/{self.session_id}/logout":
            self.send_error(404, "Unknown endpoint")
            return
        token = ""
        for part in self.headers.get("Cookie", "").split(";"):
            key, _, value = part.strip().partition("=")
            if key == "guest":
                token = value
                break
        with self.server.auth_lock:  # type: ignore[attr-defined]
            self.server.guest_sessions.pop(token, None)  # type: ignore[attr-defined]
        self.send_response(204)
        self.send_header("Set-Cookie", f"guest=; Max-Age=0; HttpOnly; SameSite=Strict; Path=/s/{self.session_id}/")
        self.end_headers()


class LocalShareServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    """Threaded HTTP server. Holds the (restartable) sharing session and all per-session state."""

    allow_reuse_address = True
    daemon_threads = True
    request_queue_size = 32

    def __init__(self, server_address: tuple[str, int], handler_class: type[http.server.BaseHTTPRequestHandler],
                 shared_root: Optional[Path] = None, receive_dir: Optional[Path] = None,
                 session_id: Optional[str] = None, pin: Optional[str] = None, host_ip: str = "127.0.0.1",
                 minutes: Optional[int] = None) -> None:
        self.host_ip = host_ip
        self.on_expire = None
        self.active = False
        self.shared_root = self.receive_dir = Path(".")
        self.session_id = self.pin = self.join_code = self.session_url = None
        self.deadline: Optional[float] = None
        self.guest_sessions: dict[str, float] = {}
        self.pin_attempts: dict[str, list[float]] = {}
        self.global_failures: list[float] = []
        self.events: collections.deque = collections.deque(maxlen=200)
        self.zip_crc_cache: dict = {}
        self.auth_lock = threading.Lock()
        self.commit_lock = threading.Lock()
        self.upload_limiter = TransferLimiter(MAX_CONCURRENT_UPLOADS_PER_GUEST)
        self.download_limiter = TransferLimiter(MAX_CONCURRENT_DOWNLOADS_PER_GUEST)
        self.upload_jobs: dict[str, dict] = {}
        self.upload_jobs_lock = threading.Lock()
        self._timer_stop = threading.Event()
        self._ip_cache: tuple[float, set[str]] = (0.0, set())
        self._qr_cache: tuple[str, str] = ("", "")
        super().__init__(server_address, handler_class)
        if shared_root is not None and receive_dir is not None:
            self.start_session(shared_root, receive_dir, host_ip=host_ip, minutes=minutes, session_id=session_id, pin=pin)

    # -- session lifecycle ----------------------------------------------------
    @property
    def port(self) -> int:
        return self.server_address[1]

    def start_session(self, shared_root: Path, receive_dir: Path, host_ip: Optional[str] = None,
                      minutes: Optional[int] = None, session_id: Optional[str] = None, pin: Optional[str] = None) -> None:
        if self.active:
            raise ValueError("Already sharing; stop first")
        generated_id, generated_pin = generate_session_credentials()
        with self.auth_lock:
            self.shared_root = Path(shared_root).resolve()
            self.receive_dir = Path(receive_dir).expanduser().resolve()
            self.session_id, self.pin = session_id or generated_id, pin or generated_pin
            self.join_code = generate_join_code()
            self.host_ip = host_ip or self.host_ip
            self.guest_sessions, self.pin_attempts, self.global_failures = {}, {}, []
            self.session_url = f"http://{self.host_ip}:{self.port}/s/{self.session_id}/"
            self.deadline = time.time() + minutes * 60 if minutes else None
            self.active = True
        self._restart_timer()
        self.log_event("session", "Sharing started")

    def start_from_host(self, body: dict) -> None:
        """Validate and apply a 'start sharing' request from the host panel. Raises ValueError/OSError."""
        shared_text = str(body.get("shared") or "").strip()
        if not shared_text:
            raise ValueError("Choose the folder to share first")
        shared = Path(shared_text).expanduser()
        if not shared.is_dir():
            raise ValueError("The folder to share does not exist")
        receive = Path(str(body.get("receive") or RECEIVE_DIR)).expanduser()
        receive = prepare_receive_directory(receive)
        shared = shared.resolve()
        if shared == receive or receive in shared.parents:
            raise ValueError("The shared folder must not be the receiving folder or inside it")
        host_ip = validate_host_ip(str(body.get("host_ip") or self.host_ip))
        minutes = int(body.get("minutes") or 0)
        if not 0 <= minutes <= MAX_AUTO_STOP_MINUTES:
            raise ValueError("Auto-stop must be between 0 and 1440 minutes")
        self.start_session(shared, receive, host_ip=host_ip, minutes=minutes or None)
        save_settings({"shared": str(shared), "receive": str(receive), "minutes": minutes})

    def end_session(self, reason: str = "Sharing stopped") -> None:
        with self.auth_lock:
            was_active = self.active
            self.active = False
            self.guest_sessions.clear()
            self.session_id = self.pin = self.join_code = self.session_url = None
            self.deadline = None
        self._timer_stop.set()
        with self.upload_jobs_lock:
            abandoned = list(self.upload_jobs.values())
            self.upload_jobs.clear()
        for job in abandoned:
            try:
                job["path"].unlink(missing_ok=True)
            except OSError:
                pass
        if was_active:
            self.log_event("session", reason)

    def invalidate_all_sessions(self) -> None:
        with self.auth_lock:
            self.guest_sessions.clear()

    def extend(self, minutes: int) -> None:
        if not self.active:
            raise ValueError("Not sharing")
        if not 1 <= minutes <= MAX_AUTO_STOP_MINUTES:
            raise ValueError("Invalid number of minutes")
        self.deadline = max(self.deadline or time.time(), time.time()) + minutes * 60
        self._restart_timer()
        self.log_event("session", f"Time extended by {minutes} minutes")

    def remaining_seconds(self) -> Optional[int]:
        deadline = self.deadline
        return None if deadline is None else max(0, int(deadline - time.time() + 0.999))

    def _restart_timer(self) -> None:
        self._timer_stop.set()
        self._timer_stop = stop = threading.Event()
        if self.deadline is None:
            return

        def watch() -> None:
            while not stop.wait(0.25):
                deadline = self.deadline
                if deadline is not None and time.time() >= deadline:
                    self.end_session("Auto-stop time reached")
                    if self.on_expire is not None:
                        self.on_expire()
                    return

        threading.Thread(target=watch, daemon=True).start()

    # -- PIN / join-code throttling ------------------------------------------------
    def is_locked(self, ip: str) -> bool:
        now = time.time()
        with self.auth_lock:
            attempts = self.pin_attempts.setdefault(ip, [])
            attempts[:] = [t for t in attempts if now - t < PIN_WINDOW_SECONDS]
            self.global_failures[:] = [t for t in self.global_failures if now - t < PIN_WINDOW_SECONDS]
            return len(attempts) >= MAX_PIN_FAILURES_PER_IP or len(self.global_failures) >= MAX_PIN_FAILURES_GLOBAL

    def register_failure(self, ip: str) -> None:
        now = time.time()
        with self.auth_lock:
            self.pin_attempts.setdefault(ip, []).append(now)
            self.global_failures.append(now)

    def clear_failures(self, ip: str) -> None:
        with self.auth_lock:
            self.pin_attempts.pop(ip, None)

    # -- host panel support -------------------------------------------------------
    def log_event(self, kind: str, text: str) -> None:
        self.events.append({"t": time.time(), "kind": kind, "text": text})

    def local_addresses(self) -> set[str]:
        stamp, cached = self._ip_cache
        if time.time() - stamp > 30:
            cached = {ip for _, ip in list_candidate_ips()}
            self._ip_cache = (time.time(), cached)
        return {"127.0.0.1", "::1", self.host_ip} | cached

    def friendly_url(self) -> str:
        """Return the dependable LAN address; no unsupported custom DNS suffix is assumed."""
        return f"http://{self.host_ip}:{self.port}/"

    def snapshot(self) -> dict:
        now = time.time()
        with self.auth_lock:
            guests = sum(1 for expiry in self.guest_sessions.values() if expiry > now)
        data: dict = {
            "active": self.active, "host_ip": self.host_ip, "port": self.port,
            "ips": sorted({ip for _, ip in list_candidate_ips()} | {self.host_ip}),
            "network_status": "IP-based (no DNS dependency)",
            "network_label": "LAN IP",
            "events": list(self.events)[-60:], "default_receive": str(RECEIVE_DIR), "settings": load_settings(),
        }
        if self.active:
            if self._qr_cache[0] != self.session_url:
                self._qr_cache = (self.session_url, build_qr_svg(self.session_url))
            data.update({
                "session_url": self.session_url, "qr_svg": self._qr_cache[1], "pin": self.pin,
                "join_code": format_join_code(self.join_code), "friendly_url": self.friendly_url(),
                "guests": guests,
                "remaining": self.remaining_seconds(), "shared_root": str(self.shared_root), "receive_dir": str(self.receive_dir),
            })
        return data

    def handle_error(self, request: object, client_address: object) -> None:
        exc = sys.exc_info()[1]
        if isinstance(exc, (ConnectionError, TimeoutError)):
            return  # routine: guest closed the tab, lost Wi-Fi, or idled out
        print(f"[Server error] {client_address}: {exc!r}")


# ---------------------------------------------------------------------------
# Startup
# ---------------------------------------------------------------------------
def generate_session_credentials() -> tuple[str, str]:
    """Fresh session identifier and zero-padded random PIN (leading zeros preserved)."""
    return secrets.token_urlsafe(SESSION_ID_BYTES), f"{secrets.randbelow(10 ** PIN_DIGITS):0{PIN_DIGITS}d}"


def choose_host_ip(supplied_ip: Optional[str], interactive: bool = True) -> str:
    """Resolve the advertised host IP: argument, environment, then detection (confirmed by the host in terminal mode)."""
    explicit = supplied_ip or os.environ.get("LOCALSHARE_HOST_IP")
    if explicit:
        try:
            return validate_host_ip(explicit)
        except ValueError as exc:
            raise SystemExit(str(exc)) from exc
    detected = get_best_local_ip()
    if not interactive:
        return detected or "127.0.0.1"
    candidates = list_candidate_ips()
    if candidates:
        print("\nNetwork interfaces found:")
        for iface, address in candidates:
            print(f"  {iface}: {address}")
    if not detected:
        print("\nCould not detect a local IPv4 address.")
    while True:
        prompt = (f"\nHost IP guests will use [{detected}] (Enter to accept, or type another): " if detected
                  else "\nType the host's Wi-Fi/hotspot IPv4 address: ")
        typed = input(prompt).strip()
        if not typed and detected:
            return detected
        try:
            return validate_host_ip(typed)
        except ValueError as exc:
            print(exc)


def _can_open_browser() -> bool:
    if "ru.iiec.pydroid3" in os.getcwd() or Path("/sdcard").is_dir():
        return False                              # Android: the user opens the printed link
    return sys.platform in ("win32", "darwin") or bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


def application_icon_path() -> Optional[str]:
    """Resolve the bundled platform icon for the native pywebview window."""
    bundle_root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    icon_name = "localshare.ico" if sys.platform == "win32" else "localshare.icns" if sys.platform == "darwin" else "localshare.png"
    icon_path = bundle_root / "localshare_assets" / icon_name
    return str(icon_path) if icon_path.is_file() else None


def _configure_silent_stdio() -> None:
    """Keep diagnostics in a per-user log when packaged without a console window."""
    if sys.stdout is not None and sys.stderr is not None:
        return
    try:
        if sys.platform == "win32":
            base = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "LocalShare" / "logs"
        else:
            base = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state") / "localshare"
        base.mkdir(parents=True, exist_ok=True)
        stream = (base / "localshare.log").open("a", encoding="utf-8", buffering=1)
        if sys.stdout is None:
            sys.stdout = stream
        if sys.stderr is None:
            sys.stderr = stream
    except OSError:
        # A GUI build must still launch if the log directory is unavailable.
        sys.stdout = sys.stdout or io.StringIO()
        sys.stderr = sys.stderr or io.StringIO()


def main() -> None:
    """Start LocalShare in host-panel mode (default) or classic terminal mode (--terminal)."""
    _configure_silent_stdio()
    positional = [arg for arg in sys.argv[1:] if not arg.startswith("--")]
    terminal = "--terminal" in sys.argv or os.environ.get("LOCALSHARE_MODE", "").lower() == "terminal"
    try:
        (run_terminal if terminal else run_host)(positional[0] if positional else None)
    except (KeyboardInterrupt, EOFError):
        print("\nStopped.")


def run_host(supplied_ip: Optional[str]) -> None:
    """Run the host panel in an embedded WebView, with browser fallback for source installs."""
    host_ip = choose_host_ip(supplied_ip, interactive=False)
    try:
        server = LocalShareServer((SERVER_BIND, PORT), TwoWayShareHandler, host_ip=host_ip)
    except OSError as exc:
        raise SystemExit(f"Could not start LocalShare on port {PORT}: {exc}") from exc

    panel = f"http://127.0.0.1:{PORT}/host"
    server_thread = threading.Thread(
        target=server.serve_forever,
        kwargs={"poll_interval": 0.5},
        name="LocalShareHTTP",
        daemon=True,
    )
    server_thread.start()
    print(f"LocalShare host panel: {panel}")

    try:
        try:
            import webview  # type: ignore[import-not-found]
        except ImportError:
            webview = None

        if webview is None and getattr(sys, "frozen", False):
            raise RuntimeError("The embedded WebView component is missing from this packaged build.")

        if webview is not None and _can_open_browser():
            print("Opening the LocalShare desktop window.")
            webview.create_window(
                "LocalShare",
                panel,
                width=1080,
                height=800,
                min_size=(760, 600),
            )
            # Force WebView2 on Windows. This avoids silently falling back to the
            # legacy MSHTML engine; the Windows installer provisions Evergreen WebView2.
            # pywebview owns the GUI event loop and must run on the main thread.
            window_icon = application_icon_path()
            if sys.platform == "win32":
                webview.start(gui="edgechromium", debug=False, icon=window_icon)
            else:
                webview.start(debug=False, icon=window_icon)
        else:
            if webview is None:
                print("Embedded WebView unavailable; opening the system browser instead.")
            else:
                print("No desktop display detected; open the host panel at", panel)
            if _can_open_browser():
                try:
                    webbrowser.open(panel)
                except Exception:
                    pass
            server_thread.join()
    except KeyboardInterrupt:
        pass
    except Exception as exc:
        print(f"LocalShare desktop window failed: {exc}")
        if getattr(sys, "frozen", False):
            # A packaged desktop app must not silently break the embedded-window promise
            # by opening the user's external browser. Keep the failure in the log instead.
            if sys.platform == "win32":
                try:
                    import ctypes
                    ctypes.windll.user32.MessageBoxW(
                        None,
                        "LocalShare could not start its embedded window. Check the WebView2 Runtime and the LocalShare log file.",
                        "LocalShare startup error",
                        0x10,
                    )
                except Exception:
                    pass
        elif server_thread.is_alive() and _can_open_browser():
            # Source installs without a working pywebview can still be used during development.
            try:
                webbrowser.open(panel)
                server_thread.join()
            except Exception:
                pass
    finally:
        server.end_session("LocalShare quit")
        server.shutdown()
        server.server_close()
        server_thread.join(timeout=3)
    print("LocalShare stopped. All guest sessions are now invalid.")


def run_terminal(supplied_ip: Optional[str]) -> None:
    host_ip = choose_host_ip(supplied_ip)
    android_pydroid = "ru.iiec.pydroid3" in os.getcwd()
    default_start = Path("/sdcard") if android_pydroid and Path("/sdcard").is_dir() else Path.cwd()
    target_folder = navigate_and_select_folder(default_start).resolve()
    if not target_folder.is_dir():
        raise SystemExit(f"Selected shared path is not a directory: {target_folder}")

    print(f"\nDefault receiving directory: {RECEIVE_DIR}")
    receive_choice = input("Receiving folder path (Enter to use default): ").strip()
    receive_dir = Path(receive_choice).expanduser() if receive_choice else RECEIVE_DIR
    try:
        receive_dir = prepare_receive_directory(receive_dir)
    except OSError as exc:
        if receive_choice:
            raise SystemExit(f"Cannot use receiving directory '{receive_dir}': {exc}") from exc
        fallback = Path.cwd() / RECEIVE_FOLDER_NAME
        print(f"[Warning] Cannot use '{receive_dir}' ({exc}); trying '{fallback}' instead.")
        try:
            receive_dir = prepare_receive_directory(fallback)
        except OSError as fallback_exc:
            raise SystemExit(f"Cannot create a receiving directory: {fallback_exc}") from fallback_exc
    if target_folder == receive_dir or receive_dir in target_folder.parents:
        raise SystemExit("The shared folder must not be the receiving folder or inside it; choose different folders.")

    default_minutes = os.environ.get("LOCALSHARE_AUTO_STOP_MINUTES", "")
    typed = input(f"Auto-stop after how many minutes? (Enter = {default_minutes or 'never'}): ").strip() or default_minutes
    try:
        minutes = int(typed) if typed else 0
        if not 0 <= minutes <= MAX_AUTO_STOP_MINUTES:
            raise ValueError
    except ValueError:
        raise SystemExit("Auto-stop must be a whole number of minutes between 0 and 1440") from None

    try:
        server = LocalShareServer((SERVER_BIND, PORT), TwoWayShareHandler, target_folder, receive_dir,
                                  host_ip=host_ip, minutes=minutes or None)
    except OSError as exc:
        raise SystemExit(f"Could not start LocalShare on port {PORT}: {exc}") from exc
    server.on_expire = server.shutdown
    print(f"\nSharing folder : {target_folder}")
    print(f"Receiving into : {receive_dir}")
    print(f"Server address : {server.session_url}")
    print(f"Easy address   : {server.friendly_url()}  -> join code {format_join_code(server.join_code)} (IP-based; no custom DNS required)")
    print(f"Auto-stop      : {'after ' + str(minutes) + ' minutes' if minutes else 'never'}\n")
    print(f"SESSION PIN    : {server.pin} (keep this separate from the QR)\n")
    print_terminal_qr(server.session_url)
    print(f"Sharper QR: open http://127.0.0.1:{PORT}/host/qr in a browser on THIS device (the PIN is not shown there).")
    print("\nReady for local-network connections. Press Ctrl + C to stop.\n")
    try:
        with server:
            try:
                server.serve_forever(poll_interval=0.5)
            finally:
                server.end_session("Server stopped")
    except KeyboardInterrupt:
        pass
    print("\nServer stopped. All guest sessions are now invalid.")


if __name__ == "__main__":
    main()
