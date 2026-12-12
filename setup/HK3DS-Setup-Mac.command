#!/bin/bash
# HK3DS Setup for macOS (it works on Linux too): the Mac counterpart of HK3DS-Setup.exe.
#
# Run it from Terminal:   bash ~/Downloads/HK3DS-Setup-Mac.command
#
# It needs Python 3.9 or newer (python.org) and ffmpeg with the Vorbis encoder (brew install ffmpeg-full, with
# Homebrew from brew.sh). It gets the
# newest HK3DS tools from GitHub into ~/Library/Application Support/HK3DS, then runs tools/hk3ds_setup.py, which finds
# Hollow Knight, exports it with AssetRipper, builds the game data, gets the .cia and copies everything to the 3DS SD
# card. Nothing is installed system-wide: the Python packages go into a venv in that same folder. Arguments are
# passed on to the setup (--help lists them).
REPO=silviognotti/HK3DS
if [ "$(uname)" = Darwin ]; then H="${HK3DS_HOME:-$HOME/Library/Application Support/HK3DS}"; else H="${HK3DS_HOME:-$HOME/.local/share/hk3ds}"; fi
export HK3DS_HOME="$H"
mkdir -p "$H"
finish() { echo; [ -t 0 ] && read -r -p "Press Enter to close this window. " _; exit "$1"; }
echo "HK3DS Setup"
echo "(its own files: $H)"
echo

PY=""
for p in python3.13 python3.12 python3.11 python3.10 python3 /usr/local/bin/python3 /opt/homebrew/bin/python3; do
    if command -v "$p" >/dev/null 2>&1 && "$p" -c 'import sys; sys.exit(sys.version_info < (3, 9))' 2>/dev/null; then PY=$(command -v "$p"); break; fi
done
if [ -z "$PY" ]; then
    echo "HK3DS needs Python 3.9 or newer. Get it from https://www.python.org/downloads/ and run this again."
    finish 1
fi

echo "Getting the newest HK3DS tools..."
URL="${HK3DS_SRC_URL:-https://github.com/$REPO/releases/latest/download/hk3ds-setup-src.zip}"
rm -rf "$H/src.new"; mkdir -p "$H/src.new"
if curl -fL --retry 3 --progress-bar -o "$H/src.zip" "$URL" && unzip -q -o "$H/src.zip" -d "$H/src.new"; then
    top="$H/src.new"
    if [ ! -f "$top/tools/hk3ds_setup.py" ]; then          # GitHub's own archives put everything in one folder
        for d in "$H/src.new"/*/; do [ -f "$d/tools/hk3ds_setup.py" ] && top="${d%/}" && break; done
    fi
    if [ -f "$top/tools/hk3ds_setup.py" ]; then rm -rf "$H/src"; mv "$top" "$H/src"; fi
    rm -rf "$H/src.new" "$H/src.zip"
elif [ -f "$H/src/tools/hk3ds_setup.py" ]; then
    echo "(couldn't reach GitHub: using the tools from last time)"
else
    echo "Couldn't download the HK3DS tools from github.com/$REPO/releases. Check the internet connection."
    finish 1
fi
echo
cd "$H/src" && "$PY" tools/hk3ds_setup.py "$@"
finish $?
