#!/usr/bin/env bash
# Make the bundled Electron player run on NixOS.
#
# The player payload is a generic Linux build: its ELF interpreter is
# /lib64/ld-linux-x86-64.so.2, which NixOS does not provide, and it needs the
# usual Chromium system libraries. This script:
#   1. builds a nixpkgs library environment (referenced by a GC root so it is
#      not garbage collected),
#   2. links every library in that closure into <player>/liball,
#   3. points the player's ELF interpreter and rpath at them.
#
# Re-run it after the plugin downloads a new player build.
#
# The player lives under /var/lib/decky-loader (owned by the decky service
# account), so run this with sudo.
set -euo pipefail

PLAYER_DIR="${DECKYAM_PLAYER_DIR:-/var/lib/decky-loader/data/apple-music-plugin/player}"
PLAYER="$PLAYER_DIR/deckyam-player"
LIBS="$PLAYER_DIR/liball"
LIBROOT="$PLAYER_DIR/.nix-libroot"

[ -x "$PLAYER" ] || { echo "player not found: $PLAYER" >&2; exit 1; }
[ "$(id -u)" -eq 0 ] || echo "note: $PLAYER_DIR is usually root/decky-owned; rerun with sudo if writes fail" >&2

nix_build() { nix-build --no-out-link -E "$1"; }
command -v patchelf >/dev/null 2>&1 || PATCHELF="$(nix_build 'with import <nixpkgs> {}; patchelf')/bin/patchelf"
PATCHELF="${PATCHELF:-$(command -v patchelf)}"
GLIBC="$(nix_build 'with import <nixpkgs> {}; glibc')"

cat > "${TMPDIR:-/tmp}/deckyam-pkgs.nix" <<'EOF'
with import <nixpkgs> {};
[ glib gtk3 gdk-pixbuf nss nspr alsa-lib cups libdrm libgbm libxkbcommon
  at-spi2-atk at-spi2-core atk pango cairo expat dbus dbus-glib fontconfig
  freetype harfbuzz libpng libjpeg_turbo libxcomposite libxdamage libxrandr
  libxfixes libxext libxi libxtst libxcb libx11 mesa vulkan-loader libGL
  libglvnd libuuid libsecret libnotify libxshmfence libxrender libsm libice
  systemd libpulseaudio pipewire ]
EOF

echo "==> building library environment"
nix-build -o "$LIBROOT" -E \
  "let p = import ${TMPDIR:-/tmp}/deckyam-pkgs.nix; in with import <nixpkgs> {}; buildEnv { name = \"deckyam-libs\"; paths = p; }" >/dev/null

echo "==> collecting library directories"
dirs_file="${TMPDIR:-/tmp}/deckyam-libdirs.txt"
: > "$dirs_file"
while read -r store_path; do
  for dir in "$store_path"/lib "$store_path"/lib64; do
    if compgen -G "$dir/*.so*" >/dev/null; then printf '%s\n' "$dir" >> "$dirs_file"; fi
  done
done < <(nix-store -qR "$(readlink -f "$LIBROOT")" | sort -u)

echo "==> linking into $LIBS"
rm -rf "$LIBS"
mkdir -p "$LIBS"
while read -r dir; do
  for so in "$dir"/*.so*; do
    [ -e "$so" ] || continue
    name="$(basename "$so")"
    [ -e "$LIBS/$name" ] || ln -s "$so" "$LIBS/$name"
  done
done < <(sort -u "$dirs_file")

echo "==> patching $PLAYER"
[ -e "$PLAYER.orig" ] || cp -a "$PLAYER" "$PLAYER.orig"
pkill -f 'player/deckyam-player' 2>/dev/null || true
sleep 1
"$PATCHELF" \
  --set-interpreter "$GLIBC/lib/ld-linux-x86-64.so.2" \
  --set-rpath "\$ORIGIN:$LIBS" \
  "$PLAYER"

echo "interpreter: $("$PATCHELF" --print-interpreter "$PLAYER")"
echo "rpath:       $("$PATCHELF" --print-rpath "$PLAYER")"
echo "done"
