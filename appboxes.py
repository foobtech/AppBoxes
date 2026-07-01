#!/usr/bin/env python3
"""
AppBoxes
========

A minimal "iOS-style" app sandbox launcher for Linux, built on bubblewrap (bwrap).

What it does:
- Gives the app its own private, empty-feeling home directory
  (~/.appboxes/<appname>/) instead of your real $HOME.
- Blocks access to the rest of your filesystem by default.
- Blocks network access by default (opt-in with --net).
- Runs the app in its own process namespace (can't see/kill your other processes).
- Lets you grant access to ONE real file at a time via a system file picker
  (--pick), broker-style, like iOS's "Files" picker -- the app only ever
  sees that single file, dropped into its sandbox at Shared/<filename>,
  never the folder it came from.

This is NOT a full security boundary on its own (no seccomp filtering yet,
no GPU/X11 hardening) -- think of it as a solid first sandbox layer to build on.

Usage:
    python3 appboxes.py <app_command> [args...]
    python3 appboxes.py --net firefox
    python3 appboxes.py --name mynotes gedit
    python3 appboxes.py --pick gedit                 # pick one file via dialog, app opens it
    python3 appboxes.py --grant-file ~/report.pdf evince

Examples:
    python3 appboxes.py xterm
    python3 appboxes.py --net firefox https://example.com
    python3 appboxes.py gimp
"""

import argparse
import os
import subprocess
import sys
from pathlib import Path


def pick_file_via_dialog() -> str | None:
    """
    Broker step: pop up a REAL system file picker outside the sandbox.
    The app never sees this dialog or the folder it's browsing --
    it only ever receives the single path the user picks.
    """
    try:
        result = subprocess.run(
            ["zenity", "--file-selection", "--title=AppBoxes: choose a file to share with the sandboxed app"],
            capture_output=True, text=True,
        )
    except FileNotFoundError:
        print("[appboxes] ERROR: 'zenity' is not installed. Install it with: sudo pacman -S zenity")
        sys.exit(1)

    if result.returncode != 0:
        return None  # user cancelled
    return result.stdout.strip()


def build_sandbox_home(app_name: str) -> Path:
    """Create (if needed) a private fake-home directory for this app."""
    base = Path.home() / ".appboxes" / app_name
    (base / "Documents").mkdir(parents=True, exist_ok=True)
    (base / "Downloads").mkdir(parents=True, exist_ok=True)
    (base / ".config").mkdir(parents=True, exist_ok=True)
    (base / "Shared").mkdir(parents=True, exist_ok=True)
    return base


def build_bwrap_command(app_cmd: list[str], sandbox_home: Path, allow_net: bool, allow_x11: bool,
                         granted_files: list[Path]) -> list[str]:
    cmd = [
        "bwrap",
        # --- Filesystem: start from nothing, add back only what's needed ---
        "--ro-bind", "/usr", "/usr",
        "--ro-bind", "/lib", "/lib",
        "--ro-bind-try", "/lib64", "/lib64",
        "--ro-bind", "/bin", "/bin",
        "--ro-bind", "/etc/resolv.conf", "/etc/resolv.conf",  # needed if net allowed
        "--ro-bind-try", "/etc/fonts", "/etc/fonts",
        "--ro-bind-try", "/usr/share/fonts", "/usr/share/fonts",
        "--ro-bind-try", "/usr/share/fontconfig", "/usr/share/fontconfig",
        "--proc", "/proc",
        "--dev", "/dev",
        "--tmpfs", "/tmp",

        # --- The app's private "home" ---
        "--bind", str(sandbox_home), "/home/sandboxuser",
        "--setenv", "HOME", "/home/sandboxuser",

        # --- Isolation ---
        "--unshare-pid",
        "--unshare-uts",
        "--unshare-ipc",
        "--die-with-parent",
        "--new-session",
    ]

    if not allow_net:
        cmd.append("--unshare-net")

    if allow_x11:
        # Let GUI apps talk to your real display server (X11).
        # This does poke a hole in isolation -- only enable for apps you need to *see*.
        xauth = os.environ.get("XAUTHORITY", str(Path.home() / ".Xauthority"))
        cmd += [
            "--ro-bind-try", xauth, xauth,
            "--setenv", "XAUTHORITY", xauth,
            "--setenv", "DISPLAY", os.environ.get("DISPLAY", ":0"),
            "--ro-bind", "/tmp/.X11-unix", "/tmp/.X11-unix",
        ]

    # --- Broker-granted files: bind ONLY the exact file, not its parent folder ---
    # Each one lands at /home/sandboxuser/Shared/<filename> -- the app has no way
    # to see anything else that lives next to it on your real filesystem.
    for real_path in granted_files:
        sandbox_path = f"/home/sandboxuser/Shared/{real_path.name}"
        cmd += ["--bind", str(real_path), sandbox_path]

    cmd += app_cmd
    return cmd


def main():
    parser = argparse.ArgumentParser(prog="appboxes", description="AppBoxes -- launch an app in an isolated bubblewrap sandbox.")
    parser.add_argument("app", nargs=argparse.REMAINDER, help="Command to run, e.g. firefox or gedit file.txt")
    parser.add_argument("--name", default=None, help="Sandbox profile name (defaults to app binary name)")
    parser.add_argument("--net", action="store_true", help="Allow network access")
    parser.add_argument("--no-gui", action="store_true", help="Don't pass through X11 display (for CLI apps)")
    parser.add_argument("--pick", action="store_true",
                         help="Open a real file picker outside the sandbox; the chosen file is shared into Shared/")
    parser.add_argument("--grant-file", action="append", default=[], metavar="PATH",
                         help="Directly grant one real file to the sandbox (repeatable). Skips the dialog.")
    args = parser.parse_args()

    if not args.app:
        parser.print_help()
        sys.exit(1)

    app_name = args.name or Path(args.app[0]).name
    sandbox_home = build_sandbox_home(app_name)

    granted_files: list[Path] = []

    if args.pick:
        chosen = pick_file_via_dialog()
        if chosen:
            granted_files.append(Path(chosen).resolve())
            print(f"[appboxes] Granted (via picker): {chosen}")
        else:
            print("[appboxes] No file selected -- continuing without a shared file.")

    for f in args.grant_file:
        p = Path(f).expanduser().resolve()
        if not p.is_file():
            print(f"[appboxes] WARNING: '{p}' is not a file, skipping.")
            continue
        granted_files.append(p)
        print(f"[appboxes] Granted (via --grant-file): {p}")

    # If we granted any files, tell the app to actually open them by appending
    # their in-sandbox path to argv (e.g. `gedit` becomes `gedit Shared/foo.txt`).
    app_cmd = list(args.app)
    for gf in granted_files:
        app_cmd.append(f"/home/sandboxuser/Shared/{gf.name}")

    bwrap_cmd = build_bwrap_command(
        app_cmd=app_cmd,
        sandbox_home=sandbox_home,
        allow_net=args.net,
        allow_x11=not args.no_gui,
        granted_files=granted_files,
    )

    print(f"[appboxes] Launching '{args.app[0]}' with private home: {sandbox_home}")
    print(f"[appboxes] Network: {'allowed' if args.net else 'blocked'}")
    if granted_files:
        print(f"[appboxes] Shared files visible at Shared/: {[f.name for f in granted_files]}")
    print(f"[appboxes] Command: {' '.join(bwrap_cmd)}\n")

    subprocess.run(bwrap_cmd)


if __name__ == "__main__":
    main()
