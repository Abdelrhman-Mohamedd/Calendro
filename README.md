# Calendro

**Your time. Your way.**

A lightweight, offline-first desktop calendar, task manager, and rich document workspace for Windows and Linux built with Python, PySide6 (`QtWidgets`), and SQLite — zero cloud accounts, zero telemetry, zero extra dependencies.

![Calendro Week View (Dark)](docs/screenshots/week-dark.png)

![Calendro Rich Docs Workspace (Dark)](docs/screenshots/docs-dark.png)

## Highlights

- **Month, Week, Day Focus & Rich Docs (`Ctrl+1` / `2` / `3` / `4` / `Ctrl+W`)** — Full monthly grid with continuous multi-day ribbons, borderless daily-list Week view (no empty 24-hour ruler), spacious 1-day Focus view, and a dedicated Word/Notion-style **Docs** workspace.
- **Word/Notion-Style Rich Documents (`Docs`)** — Headings (`H1`–`H3`), quotes, inline formatting, color & highlight pickers, clickable circular checklists, Left/Center/Right alignment, live & pasted Markdown auto-conversion, full-color emoji rendering, 6 theme-aware resizable Table Designs with mouse-drag column resizing, pasted/embedded images (`Ctrl+V`), collapsible **Find & Replace (`Ctrl+H`)**, **Heading Outline** jump panel, and a live checklist-progress & word-count footer.
- **Inbox-First Documents + Calendar References** — Documents live in your Left Rail **Inbox**, can be pinned/starred to the top, reordered by drag-and-drop (synced with Docs tabs), linked as clickable references onto one or many calendar days, tucked into a collapsible **Completed Docs (N)** view when finished, and exported 1-click to **PDF (`.pdf`)** or **Markdown (`.md`)** (or imported from `.md`).
- **Native Recurrence, Color Categories & Live Countdowns** — Create Daily, Weekly (custom weekday pills), Monthly, or Yearly recurring events & tasks with independent per-occurrence completion, subtle color categories (*Study*, *Work*, *Personal*, *Health*, *Deadline*) with a 1-click header filter, and optional live **Event Countdowns** pinned in the Left Rail and calendar views.
- **Quiet Focus / Pomodoro Timer** — Minimal countdown pill (`25m` / `50m` / `15m` / `5m` / custom) in the top bar that runs alongside Week, Day, or Docs with a gentle completion chime.
- **Permanent Left Rail & Reorderable Inbox** — Interactive Mini Month Calendar, drag-to-reorder Inbox Tasks & Documents, drag-to-schedule onto calendar days, quiet 1-click **Overdue → Today** rollover, and full `Ctrl+Z` non-blocking Undo.
- **100% Offline & Portable** — Local SQLite storage, instant `Ctrl+K` Quick Search across events, tasks, and documents, RFC 5545 `.ics` **Import & Export** (including recurring timetables), and safe online SQLite backup/restore.
- **Interactive User Manual (`F1` / `?`)** — Built-in searchable manual with live "Try It" buttons, sandbox widgets, and a 6-step spotlight guided tour.

---

## Download & Install

### Linux (Standalone — No Python Required)

Download `Calendro-0.2.0-linux-x86_64.tar.gz` from `releases/` (or GitHub Releases), extract, and run:

```bash
tar -xzf Calendro-0.2.0-linux-x86_64.tar.gz
cd Calendro-0.2.0-linux-x86_64
./calendro          # Run directly (portable)
./install.sh        # Optional: install into ~/.local + desktop app launcher
./install.sh --uninstall
```

### Windows & Linux (Python Wheel)

Requires Python 3.11+:

```bash
pip install releases/calendro-0.2.0-py3-none-any.whl
calendro
```

### Windows Standalone Bundle (`.zip`) & Installer (`-setup.exe`)

Push a release tag (e.g. `git tag v0.2.0 && git push --tags`) to trigger [.github/workflows/release.yml](.github/workflows/release.yml), which automatically tests and publishes:

- `Calendro-0.2.0-windows-x86_64-setup.exe` (per-user Inno Setup installer — no admin UAC required)
- `Calendro-0.2.0-windows-x86_64.zip` (portable bundle)
- `Calendro-0.2.0-linux-x86_64.tar.gz` (standalone Linux bundle)
- `SHA256SUMS.txt`

Or build locally on Windows 10/11 in one command:

```powershell
pip install -e ".[dev]" pyinstaller
.\packaging\windows\build_windows.ps1 -Version 0.2.0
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
- `Ctrl+Shift+D` — New Inbox Document
- `Ctrl+U` — Focus Inbox Quick Capture (or Underline inside Docs)
- `Ctrl+K` — Offline Quick Search across all events, tasks, and documents
- `Ctrl+F` / `Ctrl+H` — Find / Find & Replace inside Docs (or Quick Search outside Docs)
- `Ctrl+1` / `Ctrl+2` / `Ctrl+3` / `Ctrl+4` — Switch between Month, Week, Day Focus, and Docs
- `Ctrl+W` — Jump straight to Week View
- `Esc` — Close Find bar or close Document back to Calendar
- `Alt+Left` / `Alt+Right` — Previous / Next Month, Week, or Day
- `Ctrl+T` — Jump to Today
- `Ctrl+B` — Show / Hide Left Rail (or Bold inside Docs)
- `Ctrl+D` — Toggle Light / Dark Theme
- `Ctrl+Z` — Undo last edit, drag, move, completion, import, rollover, or delete
- `F1` — Open Interactive User Manual

## License

MIT — see [LICENSE](LICENSE).
