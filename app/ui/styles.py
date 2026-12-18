from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ThemeTokens:
    key: str
    label: str
    void: str            # Main background
    surface: str         # Panel / card background
    surface_inner: str   # Input / list background
    surface_hover: str   # Hover background
    surface_active: str  # Selected row / active tint
    border: str          # Hairline 1px border
    border_strong: str   # Focused / highlighted border
    accent: str          # Primary accent (play button, progress fill, active track)
    accent_hover: str    # Hover primary accent
    accent_soft: str     # Subtle tinted button background
    accent_alt: str      # Secondary accent (headings / cool glow)
    text: str            # Primary text
    text_soft: str       # Secondary text
    text_muted: str      # Muted / monospace metadata
    danger: str          # Unavailable / semantic warning-red
    dot_color: str       # Subtle ASCII wallpaper dot-matrix pixel color
    accent_fg: str       # Text/icon color on solid accent button


THEMES: dict[str, ThemeTokens] = {
    "ascii_night": ThemeTokens(
        key="ascii_night",
        label="ASCII Night",
        void="#0B0D10",
        surface="#101318",
        surface_inner="#14181F",
        surface_hover="#1A2029",
        surface_active="#202731",
        border="#222933",
        border_strong="#4A5E74",
        accent="#F0B866",        # Warm lamp & fairy-lights amber from wallpaper
        accent_hover="#FFC97A",
        accent_soft="#251D13",
        accent_alt="#8BB0D4",    # Moonlit window & monitor slate-blue
        text="#E6EBF2",
        text_soft="#B8C3D0",
        text_muted="#738294",
        danger="#C9646B",
        dot_color="#232B36",
        accent_fg="#0B0D10",
    ),
    "flowcore_neon": ThemeTokens(
        key="flowcore_neon",
        label="FlowCore Neon",
        void="#030704",
        surface="#09110B",
        surface_inner="#0D1810",
        surface_hover="#142719",
        surface_active="#1A3320",
        border="#1D3C25",
        border_strong="#38EB6B",
        accent="#2CE666",
        accent_hover="#52F282",
        accent_soft="#112918",
        accent_alt="#68F796",
        text="#F2F7F3",
        text_soft="#C9D6CD",
        text_muted="#7B9382",
        danger="#D9656B",
        dot_color="#14291A",
        accent_fg="#030704",
    ),
    "flowcore_cyber": ThemeTokens(
        key="flowcore_cyber",
        label="FlowCore Cyber",
        void="#020609",
        surface="#060E12",
        surface_inner="#0A161B",
        surface_hover="#10242D",
        surface_active="#15303C",
        border="#183A47",
        border_strong="#3CD2F0",
        accent="#2CC5E6",
        accent_hover="#5AD6F0",
        accent_soft="#0D222A",
        accent_alt="#68E8F7",
        text="#EEF9FC",
        text_soft="#C0D8DF",
        text_muted="#6E929E",
        danger="#D9656B",
        dot_color="#0F2630",
        accent_fg="#020609",
    ),
    "flowcore_amber": ThemeTokens(
        key="flowcore_amber",
        label="FlowCore Amber",
        void="#0A0703",
        surface="#130E07",
        surface_inner="#1B140A",
        surface_hover="#281E0F",
        surface_active="#322512",
        border="#423017",
        border_strong="#FFC457",
        accent="#FFB04A",
        accent_hover="#FFC470",
        accent_soft="#2B1F0D",
        accent_alt="#FFE09E",
        text="#FAF5EC",
        text_soft="#DBD0BE",
        text_muted="#9B8A71",
        danger="#D9656B",
        dot_color="#291E0F",
        accent_fg="#0A0703",
    ),
}

DEFAULT_THEME_KEY = "ascii_night"


def get_theme(key: str | None) -> ThemeTokens:
    if key and key in THEMES:
        return THEMES[key]
    return THEMES[DEFAULT_THEME_KEY]


def build_stylesheet(t: ThemeTokens) -> str:
    return f"""
QMainWindow {{
    background-color: {t.void};
}}

QWidget {{
    background-color: transparent;
    color: {t.text};
    font-family: "Segoe UI", "Inter", Arial, sans-serif;
    font-size: 13px;
}}

QDialog, QInputDialog, QMessageBox {{
    background-color: {t.surface};
    color: {t.text};
}}

QFrame#headerStrip {{
    background-color: {t.surface};
    border: 1px solid {t.border};
    border-radius: 4px;
}}

QLabel#brandTitle {{
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 12px;
    font-weight: 700;
    color: {t.accent};
    letter-spacing: 1.2px;
}}

QLabel#brandSub {{
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 11px;
    color: {t.text_muted};
}}

QLineEdit, QComboBox {{
    background-color: {t.surface_inner};
    border: 1px solid {t.border};
    border-radius: 4px;
    padding: 6px 10px;
    color: {t.text};
    selection-background-color: {t.accent};
    selection-color: {t.accent_fg};
}}

QLineEdit:focus, QComboBox:focus {{
    border: 1px solid {t.accent};
}}

QComboBox#themeCombo {{
    font-family: "Segoe UI", Arial, sans-serif;
    font-size: 12px;
    padding: 3px 8px;
    background-color: {t.void};
    border: 1px solid {t.border};
    color: {t.text_soft};
}}

QComboBox#themeCombo:hover {{
    border-color: {t.border_strong};
    color: {t.text};
}}

QComboBox::drop-down {{
    border: none;
    width: 22px;
}}

QComboBox QAbstractItemView {{
    background-color: {t.surface};
    border: 1px solid {t.border_strong};
    selection-background-color: {t.surface_active};
    selection-color: {t.text};
    color: {t.text};
    outline: none;
    padding: 2px;
}}

/* Standard tonal button */
QPushButton {{
    background-color: {t.surface_inner};
    border: 1px solid {t.border};
    border-radius: 4px;
    padding: 5px 12px;
    color: {t.text_soft};
    font-size: 12px;
    font-weight: 500;
}}

QPushButton:hover {{
    background-color: {t.surface_hover};
    border-color: {t.border_strong};
    color: {t.text};
}}

QPushButton:pressed {{
    background-color: {t.void};
}}

QPushButton:disabled {{
    color: {t.text_muted};
    background-color: transparent;
    border-color: transparent;
}}

/* Ghost button for secondary toolbar & sidebar actions (Apple HIG / M3 restraint) */
QPushButton#ghostButton {{
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 4px;
    padding: 5px 9px;
    color: {t.text_soft};
    font-size: 12px;
    font-weight: 500;
}}

QPushButton#ghostButton:hover {{
    background-color: {t.surface_hover};
    border-color: {t.border};
    color: {t.text};
}}

QPushButton#ghostButton:pressed {{
    background-color: {t.surface_active};
}}

QPushButton#ghostButton:disabled {{
    color: {t.text_muted};
    background-color: transparent;
    border-color: transparent;
}}

/* Icon-only transport & toolbar buttons */
QPushButton#iconButton {{
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 4px;
    min-width: 32px;
    min-height: 32px;
    max-width: 32px;
    max-height: 32px;
    padding: 0px;
}}

QPushButton#iconButton:hover {{
    background-color: {t.surface_hover};
    border-color: {t.border};
}}

QPushButton#iconButton:pressed {{
    background-color: {t.surface_active};
}}

QPushButton#iconButton[active="true"] {{
    background-color: {t.accent_soft};
    border-color: {t.accent};
}}

QPushButton#iconButton:disabled {{
    background-color: transparent;
    border-color: transparent;
}}

/* Primary accent tonal / filled button */
QPushButton#accentButton {{
    background-color: {t.accent_soft};
    border: 1px solid {t.accent};
    border-radius: 4px;
    padding: 6px 14px;
    color: {t.accent};
    font-size: 12px;
    font-weight: 600;
}}

QPushButton#accentButton:hover {{
    background-color: {t.accent};
    border-color: {t.accent_hover};
    color: {t.accent_fg};
}}

QPushButton#accentButton:disabled {{
    background-color: transparent;
    border-color: {t.border};
    color: {t.text_muted};
}}

/* Hero Play / Pause transport button */
QPushButton#playButton {{
    background-color: {t.accent};
    border: 1px solid {t.accent_hover};
    border-radius: 4px;
    min-width: 40px;
    min-height: 36px;
    max-width: 40px;
    max-height: 36px;
    padding: 0px;
}}

QPushButton#playButton:hover {{
    background-color: {t.accent_hover};
}}

QPushButton#warnButton {{
    background-color: transparent;
    border: 1px solid {t.danger};
    border-radius: 4px;
    padding: 4px 10px;
    color: {t.danger};
    font-size: 12px;
    font-weight: 500;
}}

QPushButton#warnButton:hover {{
    background-color: {t.danger};
    color: {t.void};
}}

QTabWidget::pane {{
    border: 1px solid {t.border};
    border-radius: 4px;
    background-color: {t.surface};
    top: -1px;
}}

QTabBar::tab {{
    background-color: transparent;
    border: 1px solid transparent;
    border-bottom: none;
    border-top-left-radius: 4px;
    border-top-right-radius: 4px;
    padding: 7px 16px;
    margin-right: 4px;
    color: {t.text_muted};
    font-size: 12px;
    font-weight: 500;
}}

QTabBar::tab:selected {{
    background-color: {t.surface};
    border-color: {t.border};
    border-top: 2px solid {t.accent};
    color: {t.text};
    font-weight: 600;
}}

QTabBar::tab:hover:!selected {{
    color: {t.text_soft};
    background-color: {t.surface_inner};
}}

QListWidget, QTreeWidget {{
    background-color: {t.surface_inner};
    border: 1px solid {t.border};
    border-radius: 4px;
    outline: none;
    padding: 4px;
}}

QListWidget::item {{
    padding: 6px 8px;
    border-radius: 3px;
    border-left: 2px solid transparent;
}}

QListWidget::item:selected {{
    background-color: {t.surface_active};
    color: {t.text};
    border-left: 2px solid {t.accent};
}}

QListWidget::item:hover:!selected {{
    background-color: {t.surface_hover};
}}

QTreeWidget::item {{
    padding: 6px 8px;
}}

QTreeWidget::item:selected {{
    background-color: {t.surface_active};
    color: {t.text};
}}

QTreeWidget::item:hover:!selected {{
    background-color: {t.surface_hover};
}}

QHeaderView::section {{
    background-color: {t.surface};
    color: {t.text_muted};
    border: none;
    border-bottom: 1px solid {t.border};
    padding: 6px 8px;
    font-size: 11px;
    font-weight: 600;
}}

QFrame#sidePanel {{
    background-color: {t.surface};
    border: 1px solid {t.border};
    border-radius: 4px;
}}

QFrame#playerBar {{
    background-color: {t.surface};
    border: 1px solid {t.border};
    border-top: 2px solid {t.accent};
    border-radius: 4px;
}}

QLabel#sectionTitle {{
    font-size: 12px;
    font-weight: 600;
    color: {t.text_soft};
    letter-spacing: 0.4px;
}}

QLabel#trackTitle {{
    font-size: 14px;
    font-weight: 600;
    color: {t.text};
}}

QLabel#mutedLabel {{
    color: {t.text_muted};
    font-size: 12px;
}}

QLabel#emptyState {{
    color: {t.text_muted};
    font-size: 12px;
    padding: 24px 16px;
}}

QLabel#monoTime {{
    font-family: "Cascadia Mono", "Consolas", monospace;
    color: {t.text_muted};
    font-size: 11px;
}}

QLabel#asciiEq {{
    font-family: "Cascadia Mono", "Consolas", monospace;
    color: {t.accent};
    font-size: 12px;
    letter-spacing: 1px;
}}

QLabel#statusBadge {{
    background-color: {t.void};
    border: 1px solid {t.border};
    border-radius: 3px;
    padding: 2px 8px;
    color: {t.accent_alt};
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 11px;
}}

QSlider::groove:horizontal {{
    height: 3px;
    background: {t.border};
    border-radius: 1px;
}}

QSlider::sub-page:horizontal {{
    background: {t.accent};
    border-radius: 1px;
}}

QSlider::handle:horizontal {{
    background: {t.accent};
    border: 1px solid {t.void};
    width: 10px;
    height: 12px;
    margin: -5px 0;
    border-radius: 2px;
}}

QSlider::handle:horizontal:hover {{
    background: {t.accent_hover};
}}

QScrollBar:vertical {{
    background: {t.void};
    width: 8px;
    margin: 2px;
    border-radius: 2px;
}}

QScrollBar::handle:vertical {{
    background: {t.border_strong};
    min-height: 24px;
    border-radius: 2px;
}}

QScrollBar::handle:vertical:hover {{
    background: {t.accent};
}}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
}}

QSplitter::handle {{
    background-color: transparent;
    width: 8px;
}}

QMenu {{
    background-color: {t.surface};
    border: 1px solid {t.border_strong};
    padding: 4px;
}}

QMenu::item {{
    padding: 6px 18px;
    border-radius: 3px;
    color: {t.text};
}}

QMenu::item:selected {{
    background-color: {t.surface_active};
    color: {t.accent};
}}

QToolTip {{
    background-color: {t.surface};
    color: {t.text};
    border: 1px solid {t.border_strong};
    padding: 4px 8px;
    font-size: 11px;
}}
"""


DARK_STYLESHEET = build_stylesheet(THEMES[DEFAULT_THEME_KEY])
