#!/usr/bin/env python3
"""Launch the Decky Apple Music player as the logged-in desktop user.

On NixOS, Decky plugin backends run as an unprivileged service account
(`decky`) that cannot reach the session owner's X display, D-Bus session bus or
PipeWire: those are all keyed to the desktop user's uid. This helper is
socket-activated by that user's own systemd instance, so the plugin can hand off
the launch request and the player ends up running with the right uid.

Protocol: one JSON line in, one JSON line out, on the AF_UNIX socket named by
$DECKYAM_LAUNCH_SOCKET (default /tmp/deckyam-launch.sock).

    {"config": {...}, "flags": "", "display": ":0"}     start/replace player
    {"action": "ducker", "script": "...", "config_path": "..."}  start ducker
    {"action": "stop-ducker"}                           stop ducker

The player is started as a transient user unit so it survives this oneshot
helper's cgroup being torn down.
"""

import json
import os
import pwd
import subprocess
import sys

PLAYER_DIR = os.environ.get(
    "DECKYAM_PLAYER_DIR", "/var/lib/decky-loader/data/apple-music-plugin/player"
)
PLAYER = os.path.join(PLAYER_DIR, "deckyam-player")
LIB_ROOT = os.path.join(PLAYER_DIR, "liball")

PW = pwd.getpwuid(os.getuid())
USER = PW.pw_name
HOME = PW.pw_dir
RUNTIME = os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
CONFIG = os.path.join(RUNTIME, "deckyam-player-config.json")
LOG = os.path.join(HOME, ".cache", "deckyam-player.log")

PATH = ":".join(
    p
    for p in (
        "/run/wrappers/bin",
        "/usr/local/sbin",
        "/usr/local/bin",
        "/usr/bin",
        "/bin",
        "/run/current-system/sw/bin",
        os.path.join(HOME, ".nix-profile/bin"),
    )
    if os.path.isdir(p)
)
BASE_ENV = dict(os.environ, PATH=PATH, XDG_RUNTIME_DIR=RUNTIME)


def reply(payload):
    print(json.dumps(payload), flush=True)
    return 0


def run_unit(unit, args, description):
    subprocess.run(
        ["systemctl", "--user", "stop", f"{unit}.service"],
        env=BASE_ENV,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    cmd = [
        "systemd-run", "--user", "--collect", "--quiet",
        f"--unit={unit}", f"--description={description}",
        f"--setenv=DBUS_SESSION_BUS_ADDRESS=unix:path={RUNTIME}/bus",
        f"--setenv=PATH={PATH}",
        f"--property=StandardOutput=append:{LOG}",
        f"--property=StandardError=append:{LOG}",
        *args,
    ]
    return subprocess.run(cmd, env=BASE_ENV, capture_output=True, text=True, timeout=25)


def main():
    try:
        request = json.loads(sys.stdin.readline() or "{}")
    except Exception:
        request = {}

    action = request.get("action") or "player"

    if action == "stop-ducker":
        subprocess.run(
            ["systemctl", "--user", "stop", "deckyam-ducker.service"],
            env=BASE_ENV, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        return reply({"ok": True})

    if action == "ducker":
        script = str(request.get("script") or "")
        if not script or not os.path.exists(script):
            return reply({"ok": False, "error": f"ducker script missing: {script}"})
        try:
            result = run_unit(
                "deckyam-ducker",
                [sys.executable, script, str(request.get("config_path") or "")],
                "Decky Apple Music auto-ducker",
            )
        except Exception as exc:
            return reply({"ok": False, "error": f"ducker launch failed: {exc}"})
        if result.returncode != 0:
            return reply({"ok": False, "error": (result.stderr or result.stdout or "systemd-run failed").strip()})
        return reply({"ok": True})

    if not os.path.exists(PLAYER):
        return reply({"ok": False, "error": f"player missing: {PLAYER}"})

    config = request.get("config")
    flags = str(request.get("flags") or "").split()
    display = request.get("display") or ":0"

    if config is not None:
        try:
            fd = os.open(CONFIG, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w") as fh:
                json.dump(config, fh)
        except Exception as exc:
            return reply({"ok": False, "error": f"config write failed: {exc}"})

    env_flags = [f"--setenv=DISPLAY={display}"]
    if os.path.isdir(LIB_ROOT):
        # Player payload patched by nixos/patch-player.sh.
        env_flags.append(f"--setenv=LD_LIBRARY_PATH={LIB_ROOT}:/run/opengl-driver/lib")

    try:
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        result = run_unit(
            "deckyam-player",
            [*env_flags, f"--working-directory={PLAYER_DIR}",
             PLAYER, f"--config={CONFIG}", "--no-sandbox", "--no-zygote", *flags],
            "Decky Apple Music player",
        )
    except Exception as exc:
        return reply({"ok": False, "error": f"launch failed: {exc}"})

    if result.returncode != 0:
        return reply({"ok": False, "error": (result.stderr or result.stdout or "systemd-run failed").strip()})
    return reply({"ok": True})


if __name__ == "__main__":
    sys.exit(main())
