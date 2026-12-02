"""Application entry point for Calendro."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from core.clock import SystemClock
from storage.database import Database
from storage.repository import ItemRepository
from ui.main_window import MainWindow

APP_ID = "io.github.abdelrhman_mohamedd.Calendro"


def _resource_path(*parts: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base.joinpath(*parts)


def _has_installed_desktop_entry(app_id: str) -> bool:
    """Return True when a matching .desktop file is installed (or inside Flatpak)."""
    if sys.platform != "linux":
        return True
    if os.environ.get("FLATPAK_ID"):
        return True

    filename = f"{app_id}.desktop"
    xdg_data_home = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    search_dirs = [xdg_data_home / "applications"]
    for raw_dir in os.environ.get("XDG_DATA_DIRS", "/usr/local/share:/usr/share").split(":"):
        if raw_dir:
            search_dirs.append(Path(raw_dir) / "applications")
    return any((d / filename).is_file() for d in search_dirs)


def main(argv: list[str] | None = None) -> int:
    QApplication.setApplicationName("Calendro")
    QApplication.setApplicationDisplayName("Calendro")
    QApplication.setOrganizationName("Calendro")
    if _has_installed_desktop_entry(APP_ID):
        QApplication.setDesktopFileName(APP_ID)

    app = QApplication(argv if argv is not None else sys.argv)

    icon_candidates = (
        [_resource_path("resources", "icons", "calendro.ico"), _resource_path("resources", "icons", "calendro.svg")]
        if sys.platform == "win32"
        else [_resource_path("resources", "icons", "calendro.svg"), _resource_path("resources", "icons", "calendro.ico")]
    )
    icon_set = False
    for icon_path in icon_candidates:
        if icon_path.exists():
            app.setWindowIcon(QIcon(str(icon_path)))
            icon_set = True
            break
    if not icon_set:
        themed = QIcon.fromTheme(APP_ID)
        if not themed.isNull():
            app.setWindowIcon(themed)

    clock = SystemClock()
    with Database() as db:
        repo = ItemRepository(db, clock=clock)
        window = MainWindow(repository=repo, clock=clock)
        window.show()
        return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())

