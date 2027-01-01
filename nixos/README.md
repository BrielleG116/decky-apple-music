# NixOS support

These files make the plugin work on NixOS, where two SteamOS assumptions do
not hold:

1. **No FHS paths.** There is no `/usr/bin/setsid`, and the bundled Electron
   player is a generic Linux build (`/lib64/ld-linux-x86-64.so.2`), which NixOS
   cannot execute. `main.py` now resolves `setsid` and builds a PATH from the
   directories that exist; this directory contains the script that patches the
   player binary itself.
2. **The plugin backend is not the session user.** On SteamOS the Decky plugin
   process runs as `deck` (uid 1000), the same user as the Steam session. Here
   plugin backends run as the `decky` service account, which cannot open the
   session Xwayland display, D-Bus session bus or PipeWire socket (all keyed to
   the desktop user's uid). `main.py` therefore tries to hand the launch to a
   small socket-activated helper running as the desktop user, and falls back to
   the normal direct launch when that helper is not present — so SteamOS
   behaviour is unchanged.

## Install

Run as the desktop user whose Steam session loads Decky (no root):

```sh
nixos/install-launcher.sh
```

Then patch the player payload (it lives under `/var/lib/decky-loader`, so this
needs root). Do this once, and again after the plugin downloads a new player
build/update:

```sh
sudo nixos/patch-player.sh
```

Restart Decky (or reboot) and reload the Quick Access Menu plugin.

## What each piece does

| File | Purpose |
|---|---|
| `deckyam-launchd.py` | One-shot helper: writes the token config to `$XDG_RUNTIME_DIR` and starts the player/ducker as transient user units. |
| `deckyam-launch.socket` | User socket-activation unit, mode 0666 on `/tmp/deckyam-launch.sock` (the plugin's default `BRIDGE_SOCKET`, override with `DECKYAM_LAUNCH_SOCKET`). |
| `deckyam-launch@.service` | Per-connection service that runs the helper. |
| `patch-player.sh` | Builds a nixpkgs library environment, links it into `<player>/liball`, and re-points the player's ELF interpreter/rpath. Keeps a GC root so the store paths survive `nix-collect-garbage`. |

The player log moves to `~/.cache/deckyam-player.log` when launched through the
helper (the plugin's own `player-stdout.log` remains for the direct path).

## Notes

- The library environment is pinned to whatever `<nixpkgs>` resolves to at run
  time and is kept alive by the `.nix-libroot` GC root in the player directory.
- `main.py` only sets `LD_LIBRARY_PATH` when `<player>/liball` exists, so a
  stock SteamOS install is unaffected.
