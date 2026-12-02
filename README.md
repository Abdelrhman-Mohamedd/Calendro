# Calendro

**Your time. Your way.**

A lightweight, offline-first desktop calendar and task manager for Windows and Linux built with Python, PySide6 (`QtWidgets`), and SQLite.

![Calendro Week View (Dark)](docs/screenshots/week-dark.png)

## Highlights

- **Month, Week, and Day Focus views (`Ctrl+1` / `2` / `3`)** — Full monthly grid with continuous multi-day ribbons, borderless daily-list Week view (no empty 24-hour ruler), and spacious 1-day Focus view for any day.
- **Permanent Left Rail** — Always-visible interactive Mini Month Calendar (with active week highlight and activity dots) above your unscheduled **Inbox**, plus a quiet 1-click **Overdue → Today** rollover banner.
- **Events & Tasks together** — Distinct dots vs. circular checkboxes, manual completion only (past tasks never auto-complete), completed tasks preserved in place, and inline notes previews.
- **Drag-and-drop & Quick Actions** — Drag tasks between Inbox and calendar days, right-click any item for quick actions, and press `Ctrl+Z` anytime for non-blocking Undo.
- **100% Offline & Private** — Local SQLite storage, instant `Ctrl+K` search across titles and notes, RFC 5545 `.ics` export, and online SQLite backup/restore.
- **Interactive User Manual (`F1` / `?`)** — Built-in searchable manual with live "Try It" buttons, sandbox widgets, and a 6-step spotlight guided tour.

---

## Download & Install

### Linux (Standalone — No Python Required)

Download `Calendro-0.1.0-linux-x86_64.tar.gz` from `releases/` (or GitHub Releases), extract, and run:

```bash
tar -xzf Calendro-0.1.0-linux-x86_64.tar.gz
cd Calendro-0.1.0-linux-x86_64
./calendro          # Run directly (portable)
./install.sh        # Optional: install into ~/.local + desktop app launcher
./install.sh --uninstall
```

### Windows & Linux (Python Wheel)

Requires Python 3.11+:

```bash
pip install releases/calendro-0.1.0-py3-none-any.whl
calendro
```

### Windows Standalone Bundle (`.zip`) & Installer (`-setup.exe`)

Push a release tag (e.g. `git tag v0.1.0 && git push --tags`) to trigger [.github/workflows/release.yml](.github/workflows/release.yml), which automatically tests and publishes:

- `Calendro-0.1.0-windows-x86_64-setup.exe` (per-user Inno Setup installer — no admin UAC required)
- `Calendro-0.1.0-windows-x86_64.zip` (portable bundle)
- `Calendro-0.1.0-linux-x86_64.tar.gz` (standalone Linux bundle)
- `SHA256SUMS.txt`

Or build locally on Windows 10/11 in one command:

```powershell
pip install -e ".[dev]" pyinstaller
.\packaging\windows\build_windows.ps1 -Version 0.1.0
```

### Verify Downloads

```bash
cd releases
sha256sum -c SHA256SUMS.txt
```

---

## Running from Source

```bash
uv venv
source .venv/bin/activate
uv pip install -e ".[dev]"
calendro
```

To add the local source checkout to your Linux app launcher:

```bash
./packaging/linux/install_local.sh
```

## Running Tests

```bash
pytest
```

## Keyboard Shortcuts

- `Ctrl+N` — New Event
- `Ctrl+Shift+N` — New Scheduled Task
- `Ctrl+U` — Focus Inbox Quick Capture
- `Ctrl+K` / `Ctrl+F` — Offline Quick Search across all events, tasks, and notes
- `Ctrl+1` / `Ctrl+2` / `Ctrl+3` — Switch between Month, Week, and Day Focus views
- `Alt+Left` / `Alt+Right` — Previous / Next Month, Week, or Day
- `Ctrl+T` — Jump to Today
- `Ctrl+B` — Show / Hide Left Rail
- `Ctrl+D` — Toggle Light / Dark Theme
- `Ctrl+Z` — Undo last edit, drag, move, completion, duplicate, rollover, or delete
- `F1` — Open Interactive User Manual

## License

MIT — see [LICENSE](LICENSE).
