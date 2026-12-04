"""Refined neutral Light and Dark palettes and quiet borderless Qt stylesheets for Calendro."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QGuiApplication, QPalette


@dataclass(frozen=True, slots=True)
class ThemePalette:
    name: str
    window_bg: str
    surface_bg: str
    surface_alt_bg: str
    sidebar_bg: str
    border: str
    grid_hour_line: str
    grid_half_hour_line: str
    text_primary: str
    text_secondary: str
    text_muted: str
    accent: str
    accent_hover: str
    accent_text: str
    today_column_bg: str
    today_badge_bg: str
    today_badge_text: str
    now_line: str
    event_bg: str
    event_border: str
    event_stripe: str
    event_text: str
    task_bg: str
    task_border: str
    task_stripe: str
    task_text: str
    completed_bg: str
    completed_border: str
    completed_text: str
    hover_tint: str
    danger: str
    danger_hover: str
    input_bg: str


LIGHT_THEME = ThemePalette(
    name="light",
    window_bg="#FFFFFF",
    surface_bg="#FFFFFF",
    surface_alt_bg="#F2F3F5",
    sidebar_bg="#F7F7F8",
    border="#E4E5E9",
    grid_hour_line="#EFEFF2",
    grid_half_hour_line="#F5F6F8",
    text_primary="#16171A",
    text_secondary="#5B5E68",
    text_muted="#9296A2",
    accent="#16171A",
    accent_hover="#2D2F36",
    accent_text="#FFFFFF",
    today_column_bg="#FCFBFA",
    today_badge_bg="#12F3F3",
    today_badge_text="#0A1416",
    now_line="#0BB5B5",
    event_bg="#EEF0FC",
    event_border="#DCE0F9",
    event_stripe="#5B67D8",
    event_text="#252A54",
    task_bg="#EAF6F0",
    task_border="#D1ECDF",
    task_stripe="#2E9B70",
    task_text="#1A4B37",
    completed_bg="#F4F4F6",
    completed_border="#E5E6EA",
    completed_text="#9296A2",
    hover_tint="#F2F3F6",
    danger="#DC3B3B",
    danger_hover="#BD2D2D",
    input_bg="#FFFFFF",
)

DARK_THEME = ThemePalette(
    name="dark",
    window_bg="#0F1012",
    surface_bg="#0F1012",
    surface_alt_bg="#191B20",
    sidebar_bg="#151619",
    border="#23252C",
    grid_hour_line="#1C1E24",
    grid_half_hour_line="#17181D",
    text_primary="#F2F2F4",
    text_secondary="#9A9DA8",
    text_muted="#5E616C",
    accent="#F2F2F4",
    accent_hover="#DCDCE2",
    accent_text="#0F1012",
    today_column_bg="#131418",
    today_badge_bg="#12F3F3",
    today_badge_text="#0A1416",
    now_line="#12F3F3",
    event_bg="#1B1E2E",
    event_border="#282D44",
    event_stripe="#8B95F6",
    event_text="#E7E9FA",
    task_bg="#15231E",
    task_border="#203830",
    task_stripe="#6AD1A8",
    task_text="#D9F5E9",
    completed_bg="#16171B",
    completed_border="#22242A",
    completed_text="#5E616C",
    hover_tint="#1A1C22",
    danger="#E85A5A",
    danger_hover="#F27272",
    input_bg="#0F1012",
)


CATEGORY_COLORS_DARK: dict[str, str] = {
    "study": "#60A5FA",
    "work": "#8B95F6",
    "personal": "#34D399",
    "health": "#FBBF24",
    "deadline": "#F87171",
}

CATEGORY_COLORS_LIGHT: dict[str, str] = {
    "study": "#2563EB",
    "work": "#4F46E5",
    "personal": "#059669",
    "health": "#D97706",
    "deadline": "#DC2626",
}


def category_color(category: str, palette: ThemePalette) -> str | None:
    """Return theme-tuned accent hex color for a category, or None if uncategorized."""
    key = (category or "").strip().lower()
    if not key:
        return None
    table = CATEGORY_COLORS_DARK if palette.name == "dark" else CATEGORY_COLORS_LIGHT
    return table.get(key)


def detect_system_theme() -> str:
    """Detect whether the desktop environment is currently using dark mode."""
    app = QGuiApplication.instance()
    if app is not None:
        hints = app.styleHints()
        if hints is not None and hints.colorScheme() == Qt.ColorScheme.Dark:
            return "dark"
    return "light"


def resolve_theme_name(preference: str) -> str:
    """Resolve 'system', 'light', or 'dark' into a concrete theme name."""
    if preference == "dark":
        return "dark"
    if preference == "light":
        return "light"
    return detect_system_theme()


def get_theme(name: str) -> ThemePalette:
    return DARK_THEME if resolve_theme_name(name) == "dark" else LIGHT_THEME


def build_qt_palette(p: ThemePalette) -> QPalette:
    """Build a QPalette matching the theme so native dialogs and popups stay seamless."""
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor(p.window_bg))
    palette.setColor(QPalette.ColorRole.WindowText, QColor(p.text_primary))
    palette.setColor(QPalette.ColorRole.Base, QColor(p.input_bg))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor(p.surface_alt_bg))
    palette.setColor(QPalette.ColorRole.ToolTipBase, QColor(p.sidebar_bg))
    palette.setColor(QPalette.ColorRole.ToolTipText, QColor(p.text_primary))
    palette.setColor(QPalette.ColorRole.Text, QColor(p.text_primary))
    palette.setColor(QPalette.ColorRole.Button, QColor(p.surface_alt_bg))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor(p.text_primary))
    palette.setColor(QPalette.ColorRole.BrightText, QColor("#FFFFFF"))
    palette.setColor(QPalette.ColorRole.Highlight, QColor(p.event_stripe))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor("#FFFFFF"))
    palette.setColor(QPalette.ColorRole.PlaceholderText, QColor(p.text_muted))
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, QColor(p.text_muted))
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, QColor(p.text_muted))
    return palette


def build_stylesheet(p: ThemePalette) -> str:
    seg_active_bg = "#282A33" if p.name == "dark" else "#FFFFFF"
    seg_active_border = "transparent" if p.name == "dark" else p.border
    return f"""
    QMainWindow, QDialog {{
        background-color: {p.window_bg};
        color: {p.text_primary};
    }}
    QWidget {{
        color: {p.text_primary};
        font-family: "Inter", "Segoe UI", "Cantarell", "Noto Sans", sans-serif;
        font-size: 13px;
    }}
    QFrame#headerBar {{
        background-color: {p.window_bg};
        border-bottom: 1px solid {p.border};
    }}
    QFrame#leftRail {{
        background-color: {p.sidebar_bg};
        border-right: 1px solid {p.border};
    }}
    QFrame#railDivider {{
        background-color: {p.border};
        border: none;
    }}
    QLabel#brandTitle {{
        font-size: 15px;
        font-weight: 700;
        letter-spacing: -0.2px;
        color: {p.text_primary};
    }}
    QLabel#sectionLabel {{
        font-size: 11px;
        font-weight: 600;
        letter-spacing: 0.6px;
        color: {p.text_muted};
    }}
    QLabel#mutedLabel {{
        color: {p.text_muted};
        font-size: 12px;
    }}
    QLabel#errorBanner {{
        background-color: {p.danger};
        color: #FFFFFF;
        border-radius: 6px;
        padding: 6px 10px;
        font-weight: 500;
    }}
    QPushButton {{
        background-color: {p.surface_alt_bg};
        color: {p.text_primary};
        border: 1px solid {p.border};
        border-radius: 7px;
        padding: 5px 12px;
        font-weight: 500;
    }}
    QPushButton:hover {{
        background-color: {p.hover_tint};
    }}
    QPushButton:focus {{
        border: 1px solid {p.event_stripe};
    }}
    QPushButton#ghostButton {{
        background-color: transparent;
        color: {p.text_secondary};
        border: none;
        border-radius: 6px;
        padding: 4px 8px;
        font-weight: 500;
    }}
    QPushButton#ghostButton:hover {{
        background-color: {p.hover_tint};
        color: {p.text_primary};
    }}
    QPushButton#ghostIconButton {{
        background-color: transparent;
        color: {p.text_secondary};
        border: none;
        border-radius: 6px;
        padding: 0px;
    }}
    QPushButton#ghostIconButton:hover {{
        background-color: {p.hover_tint};
    }}
    QPushButton#weekRangeButton {{
        background-color: transparent;
        color: {p.text_primary};
        border: none;
        border-radius: 6px;
        padding: 4px 8px;
        font-size: 16px;
        font-weight: 600;
        letter-spacing: -0.2px;
    }}
    QPushButton#weekRangeButton:hover {{
        background-color: {p.hover_tint};
    }}
    QFrame#segmentTrack {{
        background-color: {p.surface_alt_bg};
        border-radius: 8px;
    }}
    QPushButton#segmentItem {{
        background-color: transparent;
        color: {p.text_muted};
        border: 1px solid transparent;
        border-radius: 6px;
        padding: 3px 12px;
        font-size: 12px;
        font-weight: 500;
    }}
    QPushButton#segmentItem:hover {{
        color: {p.text_primary};
    }}
    QPushButton#segmentItem:checked {{
        background-color: {seg_active_bg};
        color: {p.text_primary};
        border: 1px solid {seg_active_border};
        font-weight: 600;
    }}
    QPushButton#primaryButton {{
        background-color: {p.accent};
        color: {p.accent_text};
        border: none;
        border-radius: 7px;
        padding: 6px 14px;
        font-weight: 600;
    }}
    QPushButton#primaryButton:hover {{
        background-color: {p.accent_hover};
    }}
    QPushButton#railAddButton {{
        background-color: {p.accent};
        color: {p.accent_text};
        border: none;
        border-radius: 7px;
        padding: 0px;
    }}
    QPushButton#railAddButton:hover {{
        background-color: {p.accent_hover};
    }}
    QPushButton#dangerButton {{
        background-color: transparent;
        color: {p.danger};
        border: 1px solid {p.danger};
        border-radius: 7px;
    }}
    QPushButton#dangerButton:hover {{
        background-color: {p.danger};
        color: #FFFFFF;
    }}
    QPushButton#durationChip {{
        background-color: {p.surface_alt_bg};
        color: {p.text_secondary};
        border: 1px solid {p.border};
        border-radius: 6px;
        padding: 3px 10px;
        font-size: 12px;
        font-weight: 600;
    }}
    QPushButton#durationChip:hover {{
        background-color: {p.hover_tint};
        color: {p.text_primary};
        border-color: {p.event_stripe};
    }}
    QPushButton#overdueBanner {{
        background-color: {p.surface_alt_bg};
        color: {p.now_line};
        border: 1px solid {p.border};
        border-radius: 7px;
        padding: 6px 10px;
        font-size: 12px;
        font-weight: 600;
        text-align: left;
    }}
    QPushButton#overdueBanner:hover {{
        background-color: {p.hover_tint};
        border-color: {p.now_line};
    }}
    QWidget#sidebarListContainer {{
        background-color: {p.sidebar_bg};
    }}
    QScrollArea#sidebarScroll, QScrollArea#sidebarScroll > QWidget > QWidget {{
        background-color: {p.sidebar_bg};
        border: none;
    }}
    QFrame#weekContainer {{
        background-color: {p.window_bg};
    }}
    QLineEdit, QPlainTextEdit, QDateEdit, QTimeEdit, QComboBox {{
        background-color: {p.input_bg};
        color: {p.text_primary};
        border: 1px solid {p.border};
        border-radius: 7px;
        padding: 5px 9px;
        selection-background-color: {p.event_stripe};
        selection-color: #FFFFFF;
    }}
    QLineEdit:focus, QPlainTextEdit:focus, QDateEdit:focus, QTimeEdit:focus, QComboBox:focus {{
        border: 1px solid {p.event_stripe};
    }}
    QScrollArea {{
        border: none;
        background-color: transparent;
    }}
    QScrollBar:vertical {{
        background: transparent;
        width: 8px;
        margin: 2px 0px;
    }}
    QScrollBar::handle:vertical {{
        background: {p.border};
        border-radius: 4px;
        min-height: 28px;
    }}
    QScrollBar::handle:vertical:hover {{
        background: {p.text_muted};
    }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
        height: 0px;
    }}
    QSplitter::handle {{
        background-color: transparent;
        width: 1px;
    }}
    QMenu {{
        background-color: {p.sidebar_bg};
        color: {p.text_primary};
        border: 1px solid {p.border};
        border-radius: 8px;
        padding: 4px;
    }}
    QMenu::item {{
        padding: 6px 14px;
        border-radius: 5px;
    }}
    QMenu::item:selected {{
        background-color: {p.hover_tint};
    }}
    QMenu::separator {{
        height: 1px;
        background: {p.border};
        margin: 4px 8px;
    }}
    QToolTip {{
        background-color: {p.sidebar_bg};
        color: {p.text_primary};
        border: 1px solid {p.border};
        border-radius: 6px;
        padding: 5px 9px;
    }}
    QCalendarWidget QWidget {{
        background-color: {p.sidebar_bg};
        color: {p.text_primary};
    }}
    QCalendarWidget QAbstractItemView:enabled {{
        background-color: {p.sidebar_bg};
        color: {p.text_primary};
        selection-background-color: {p.today_badge_bg};
        selection-color: {p.today_badge_text};
    }}
    QCalendarWidget QAbstractItemView:disabled {{
        color: {p.text_muted};
    }}
    QListWidget#searchResultsList {{
        background-color: {p.window_bg};
        color: {p.text_primary};
        border: 1px solid {p.border};
        border-radius: 7px;
        padding: 4px;
        outline: 0;
    }}
    QListWidget#searchResultsList::item {{
        padding: 8px 10px;
        border-radius: 5px;
    }}
    QListWidget#searchResultsList::item:selected {{
        background-color: {p.hover_tint};
        color: {p.text_primary};
    }}
    QFrame#undoToast {{
        background-color: {p.sidebar_bg};
        border: 1px solid {p.border};
        border-radius: 9px;
    }}
    QLabel#toastMessage {{
        color: {p.text_primary};
        font-weight: 500;
    }}
    QPushButton#toastUndoButton {{
        background-color: {p.accent};
        color: {p.accent_text};
        border: none;
        border-radius: 5px;
        padding: 4px 10px;
        font-weight: 600;
    }}
    QPushButton#toastUndoButton:hover {{
        background-color: {p.accent_hover};
    }}
    QPushButton#toastCloseButton {{
        background-color: transparent;
        color: {p.text_muted};
        border: none;
        padding: 0px;
        font-size: 15px;
    }}
    QPushButton#toastCloseButton:hover {{
        color: {p.text_primary};
    }}
    QFrame#dayHeaderBar {{
        background-color: {p.surface_bg};
        border-bottom: 1px solid {p.grid_hour_line};
    }}
    QFrame#dayDocToolbar {{
        background-color: {p.surface_bg};
        border-bottom: 1px solid {p.grid_hour_line};
    }}
    QFrame#dayDocTableBar {{
        background-color: {p.sidebar_bg};
        border-bottom: 1px solid {p.border};
    }}
    QFrame#dayDocFindBar {{
        background-color: {p.sidebar_bg};
        border-bottom: 1px solid {p.border};
    }}
    QFrame#dayDocFooter {{
        background-color: {p.surface_bg};
        border-top: 1px solid {p.grid_hour_line};
    }}
    QFrame#dayDocOutline {{
        background-color: {p.sidebar_bg};
        border-left: 1px solid {p.border};
    }}
    QListWidget#docOutlineList {{
        background-color: transparent;
        color: {p.text_secondary};
        border: none;
        outline: 0;
        font-size: 12px;
    }}
    QListWidget#docOutlineList::item {{
        padding: 5px 8px;
        border-radius: 5px;
    }}
    QListWidget#docOutlineList::item:hover {{
        background-color: {p.hover_tint};
        color: {p.text_primary};
    }}
    QListWidget#docOutlineList::item:selected {{
        background-color: {p.hover_tint};
        color: {p.now_line};
        font-weight: 600;
    }}
    QFrame#dayDocTabBar {{
        background-color: {p.surface_bg};
        border-bottom: 1px solid {p.grid_hour_line};
    }}
    QPushButton#docTabButton {{
        background-color: transparent;
        color: {p.text_muted};
        border: 1px solid transparent;
        border-radius: 7px;
        padding: 5px 13px;
        font-size: 13px;
        font-weight: 500;
    }}
    QPushButton#docTabButton:hover {{
        background-color: {p.hover_tint};
        color: {p.text_primary};
    }}
    QPushButton#docTabButton:checked {{
        background-color: {p.surface_alt_bg};
        color: {p.text_primary};
        border: 1px solid {p.border};
        font-weight: 600;
    }}
    QPushButton#docActionPill {{
        background-color: transparent;
        color: {p.text_secondary};
        border: 1px solid {p.border};
        border-radius: 7px;
        padding: 4px 12px;
        font-size: 12px;
        font-weight: 600;
    }}
    QPushButton#docActionPill:hover {{
        background-color: {p.hover_tint};
        color: {p.text_primary};
        border-color: {p.now_line};
    }}
    QPushButton#docActionPill:checked {{
        background-color: {p.surface_alt_bg};
        color: {p.now_line};
        border-color: {p.now_line};
    }}
    QFrame#toolbarSeparator {{
        background-color: {p.border};
        border: none;
    }}
    QPushButton#docToolButton {{
        background-color: transparent;
        color: {p.text_secondary};
        border: 1px solid transparent;
        border-radius: 6px;
        padding: 0px;
        font-size: 13px;
        font-weight: 600;
    }}
    QPushButton#docToolButton:hover {{
        background-color: {p.hover_tint};
        color: {p.text_primary};
    }}
    QPushButton#docToolButton:checked {{
        background-color: {p.surface_alt_bg};
        color: {p.now_line};
        border: 1px solid {p.border};
    }}
    QComboBox#docStyleCombo {{
        background-color: {p.surface_alt_bg};
        color: {p.text_primary};
        border: 1px solid {p.border};
        border-radius: 6px;
        padding: 4px 10px;
        font-size: 13px;
        font-weight: 500;
    }}
    QComboBox#docStyleCombo:hover {{
        background-color: {p.hover_tint};
        border-color: {p.now_line};
    }}
    QComboBox#docStyleCombo::drop-down {{
        border: none;
        width: 18px;
    }}
    QComboBox#docStyleCombo QAbstractItemView {{
        background-color: {p.sidebar_bg};
        color: {p.text_primary};
        border: 1px solid {p.border};
        selection-background-color: {p.hover_tint};
        selection-color: {p.text_primary};
        outline: 0;
        padding: 4px;
    }}
    QTextEdit#dayDocEditor {{
        background-color: {p.surface_bg};
        color: {p.text_primary};
        border: none;
        padding: 0px;
        selection-background-color: {p.event_stripe};
        selection-color: #FFFFFF;
    }}
    QSplitter#dayFocusSplitter::handle {{
        background-color: {p.grid_hour_line};
        width: 1px;
    }}
    """
