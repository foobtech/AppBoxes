# AppBoxes

A minimal, iOS-style app sandbox for Linux, built on [bubblewrap](https://github.com/containers/bubblewrap).

Every app gets its own private, persistent "home" directory. It can't see your
real files, can't touch the network, and can't see other processes — unless
you explicitly let it. File sharing works like iOS's file picker: you grant
access to exactly **one file at a time** through a real system dialog, not
a whole folder.

## Why

Tools like Flatpak solve *packaging + distribution* sandboxing, but their
permissions are coarse, static, and opt-in by the app packager — plenty of
Flatpak apps ship with full home-folder access because it's the easy path.

AppBoxes flips that: **default-deny**, **per-session**, and **broker-mediated**
file access, closer to how iOS handles app sandboxing than how traditional
Linux packaging does.

This is a learning project and a first sandboxing layer — not a hardened
security boundary (yet). See [Limitations](#limitations).

## Features

- 🏠 **Private home directories** — each app gets `~/.appboxes/<appname>/`,
  persisted between runs, isolated from your real `$HOME`.
- 🌐 **Network off by default** — opt in per launch with `--net`.
- 🖥️ **GUI app support** — X11 display passthrough for graphical apps.
- 📄 **File broker** — grant one real file to a sandboxed app via a native
  file picker (`--pick`), or directly (`--grant-file`). The app only ever
  sees that single file, never the folder it lives in.
- 🔒 **Process isolation** — separate PID/UTS/IPC namespaces; sandboxed apps
  can't see or signal your other processes.

## Requirements

- Linux with user namespaces enabled (most modern distros)
- [`bubblewrap`](https://github.com/containers/bubblewrap) (`bwrap`)
- Python 3.10+
- [`zenity`](https://gitlab.gnome.org/GNOME/zenity) (optional, for `--pick`)

### Install dependencies

```bash
# Arch
sudo pacman -S bubblewrap zenity

# Debian/Ubuntu
sudo apt install bubblewrap zenity

# Fedora
sudo dnf install bubblewrap zenity
```

## Usage

```bash
# Run a GUI app sandboxed, no network
python3 appboxes.py gedit

# Run with network access
python3 appboxes.py --net firefox

# CLI-only app, no display passthrough
python3 appboxes.py --no-gui bash

# Custom sandbox profile name
python3 appboxes.py --name mynotes gedit

# Grant one real file via a native file picker
python3 appboxes.py --pick gedit

# Grant a specific file directly (no dialog)
python3 appboxes.py --grant-file ~/report.pdf evince
```

### Options

| Flag | Description |
|---|---|
| `--name NAME` | Sandbox profile name (defaults to the app's binary name) |
| `--net` | Allow network access (blocked by default) |
| `--no-gui` | Don't pass through the X11 display (for CLI-only apps) |
| `--pick` | Open a native file picker outside the sandbox; the chosen file is shared in |
| `--grant-file PATH` | Directly grant one file to the sandbox (repeatable) |

## How it works

```
┌─────────────────────────────────────────────┐
│  Your real system                            │
│                                               │
│   ~/Documents, ~/.ssh, everything else       │
│                                               │
│   ┌───────────────────────────────────────┐ │
│   │  bubblewrap sandbox                    │ │
│   │                                         │ │
│   │  /home/sandboxuser  ← fake $HOME       │ │
│   │    ├── Documents/                      │ │
│   │    ├── Downloads/                      │ │
│   │    ├── .config/                        │ │
│   │    └── Shared/    ← broker-granted     │ │
│   │                      files land here   │ │
│   │                                         │ │
│   │  [ your sandboxed app runs here ]      │ │
│   └───────────────────────────────────────┘ │
└─────────────────────────────────────────────┘
```

Each app is launched inside a `bwrap` sandbox with:
- A fresh, empty-feeling private home directory bind-mounted over `$HOME`
- Its own PID, UTS, and IPC namespaces
- Network namespace unshared (blocked) unless `--net` is passed
- Optional X11 passthrough for GUI apps
- Zero access to the rest of your real filesystem, except explicitly
  broker-granted files under `Shared/`

The file broker (`--pick` / `--grant-file`) works by running the file
picker **outside** the sandbox, on your real system. Only the single path
you choose gets bind-mounted into the sandbox — the app never sees the
picker dialog or the folder the file came from.

## Limitations

This is an early, honest v1 — not a hardened security boundary. Known gaps:

- **No seccomp filtering.** Syscalls aren't restricted, only filesystem and
  network access are.
- **X11, not Wayland, isolation.** X11 wasn't designed with app isolation in
  mind — any app with display access can technically screenshot or
  input-snoop other apps on the same X server. Wayland is meaningfully
  better here if your apps support it.
- **No GPU/DRI hardening.** Apps needing hardware acceleration currently
  need more host access than is ideal.
- **Single-file broker only.** No revocation, no time-limited grants, no
  audit log yet.

Contributions and issues welcome if you want to help close these gaps.

## License

MIT
