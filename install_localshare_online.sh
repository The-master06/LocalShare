#!/usr/bin/env bash
set -euo pipefail

if [[ ! -r /etc/os-release ]]; then
  echo "Cannot identify the Linux distribution." >&2
  exit 1
fi

# shellcheck disable=SC1091
. /etc/os-release
if [[ "${ID:-}" != "ubuntu" || "${VERSION_ID:-}" != "24.04" ]]; then
  echo "This online installer targets Ubuntu 24.04." >&2
  exit 1
fi
if ! command -v dpkg >/dev/null 2>&1 || [[ "$(dpkg --print-architecture)" != "amd64" ]]; then
  echo "This online installer targets 64-bit x86 (amd64)." >&2
  exit 1
fi
if ! command -v apt-get >/dev/null 2>&1; then
  echo "apt-get is required to install LocalShare and its system dependencies." >&2
  exit 1
fi

asset_url="https://github.com/The-master06/LocalShare/releases/latest/download/LocalShare-Ubuntu-24.04-amd64.deb"
temp_dir="$(mktemp -d)"
trap 'rm -rf "$temp_dir"' EXIT
package_path="$temp_dir/LocalShare-Ubuntu-24.04-amd64.deb"

if command -v curl >/dev/null 2>&1; then
  curl --fail --location --retry 3 "$asset_url" --output "$package_path"
elif command -v wget >/dev/null 2>&1; then
  wget --tries=3 --output-document="$package_path" "$asset_url"
elif command -v python3 >/dev/null 2>&1; then
  python3 -c 'import shutil, sys, urllib.request; response = urllib.request.urlopen(sys.argv[1]); shutil.copyfileobj(response, open(sys.argv[2], "wb"))' "$asset_url" "$package_path"
else
  echo "Install curl, wget, or Python 3 to download the LocalShare package." >&2
  exit 1
fi

if [[ ! -s "$package_path" ]]; then
  echo "The LocalShare Debian package download was empty." >&2
  exit 1
fi

if [[ "$EUID" -eq 0 ]]; then
  apt=(apt-get)
else
  if ! command -v sudo >/dev/null 2>&1; then
    echo "sudo is required to install LocalShare and its system dependencies." >&2
    exit 1
  fi
  apt=(sudo apt-get)
fi

"${apt[@]}" update
"${apt[@]}" install -y "$package_path"
echo "LocalShare is installed. Launch it from your applications menu or run: localshare"
