from __future__ import annotations

from dataclasses import dataclass

from app.runtime import get_app_dir


_BUNDLED_FONTS_LOADED = False


def load_bundled_fonts() -> None:
    """Loads bundled SIL OFL display fonts from assets/fonts once per process."""
    global _BUNDLED_FONTS_LOADED
    if _BUNDLED_FONTS_LOADED:
        return
    try:
        from PySide6.QtGui import QFontDatabase
        from PySide6.QtWidgets import QApplication

        if QApplication.instance() is None:
            return
        app_dir = get_app_dir()
        for fonts_dir in (app_dir / "assets" / "fonts", app_dir / "_internal" / "assets" / "fonts"):
            if fonts_dir.is_dir():
                for font_file in sorted(fonts_dir.glob("*.ttf")):
                    QFontDatabase.addApplicationFont(str(font_file))
                for font_file in sorted(fonts_dir.glob("*.otf")):
                    QFontDatabase.addApplicationFont(str(font_file))
                break
        _BUNDLED_FONTS_LOADED = True
    except Exception:
        pass


@dataclass(frozen=True, slots=True)
class ThemeTokens:
    key: str
    label: str
    void: str            # Main window background
    surface: str         # Panel / card background
    surface_inner: str   # Input / list / recessed display background
    surface_hover: str   # Hover background
    surface_active: str  # Selected row / active tint
    border: str          # Hairline 1px border
    border_strong: str   # Focused / highlighted border
    accent: str          # Primary accent (play button, progress fill, active track)
    accent_hover: str    # Hover primary accent
    accent_soft: str     # Subtle tinted button background
    accent_alt: str      # Secondary accent (headings / cool glow / brass / gradient stop)
    text: str            # Primary text
    text_soft: str       # Secondary text
    text_muted: str      # Muted / monospace metadata
    danger: str          # Unavailable / semantic warning-red
    dot_color: str       # Background texture stroke/dot color
    accent_fg: str       # Text/icon color on solid accent button
    # Typography & distinct architectural personality (zero runtime bloat)
    ui_font: str = "Segoe UI"
    mono_font: str = "Consolas"
    display_font: str = ""         # Optional display serif/deco font for brand, headings, tabs
    ui_font_size: int = 13
    bg_pattern: str = "flat"       # "ascii_room" | "brushed_metal" | "cyber_gradient" | "noir_grain" | "flat"
    frame_style: str = "flat"      # "ascii_tui" | "hardware_bezel" | "cyber_chamfer" | "deco_brass" | "flat"
    meter_style: str = "ascii"     # "ascii" | "vu_led" | "cyber_bars" | "deco_bars"
    tactile_keys: bool = False     # Physical 3D beveled keycap styling (Retro-Future)
    oled_well: bool = False        # Recessed dark OLED/VFD readout well on deck
    show_ruler: bool = False       # Calibrated instrumentation ruler ticks under seek slider
    lamp_glow: bool = False        # Warm stippled lamp wash on deck
    radius: int = 4                # Corner radius (px)
    grad_mid: str = ""             # Optional gradient midpoint (Cyberpunk)
    grad_end: str = ""             # Optional gradient endpoint (Cyberpunk)
    header_brand: str = "LITE.YTM"
    header_meta: str = "Audio Core · No-Video · WASAPI"


THEMES: dict[str, ThemeTokens] = {
    "ascii_night": ThemeTokens(
        key="ascii_night",
        label="ASCII Night",
        void="#0A0C0F",
        surface="#0E1217",
        surface_inner="#12171E",
        surface_hover="#19202A",
        surface_active="#202834",
        border="#222B36",
        border_strong="#536B87",
        accent="#F2B863",        # Warm desk lamp & fairy-lights amber from wallpaper
        accent_hover="#FFCB7D",
        accent_soft="#261D12",
        accent_alt="#8DB2D9",    # Moonlit window & monitor slate-blue
        text="#E7ECF2",
        text_soft="#B9C4D2",
        text_muted="#738396",
        danger="#CC666D",
        dot_color="#1C242E",
        accent_fg="#0A0C0F",
        ui_font="Segoe UI",
        mono_font="Consolas",
        ui_font_size=13,
        bg_pattern="ascii_room",
        frame_style="ascii_tui",
        meter_style="ascii",
        tactile_keys=False,
        oled_well=False,
        show_ruler=True,
        lamp_glow=False,
        radius=0,
        header_brand="┌─ LITE.YTM",
        header_meta=":: TUI AUDIO · NO-VIDEO · WASAPI",
    ),
    "retro_amber": ThemeTokens(
        key="retro_amber",
        label="Retro-Future Amber",
        void="#131315",          # Brushed dark gunmetal chassis
        surface="#1C1C20",       # Machined aluminum faceplate
        surface_inner="#0D0E10", # Recessed smoked-glass OLED well
        surface_hover="#26262C",
        surface_active="#2D261E",
        border="#35363D",
        border_strong="#6E6356",
        accent="#F09B3E",        # Braun / Cassette-Futurism hardware orange-amber
        accent_hover="#FFB25C",
        accent_soft="#2F2112",
        accent_alt="#9EB89A",    # Vintage olive-sage readout tint
        text="#EFEBE4",
        text_soft="#C9C2B8",
        text_muted="#868077",
        danger="#D6625A",
        dot_color="#24252A",
        accent_fg="#12100E",
        ui_font="Bahnschrift",
        mono_font="Lucida Console",
        ui_font_size=13,
        bg_pattern="brushed_metal",
        frame_style="hardware_bezel",
        meter_style="vu_led",
        tactile_keys=True,
        oled_well=True,
        show_ruler=True,
        lamp_glow=False,
        radius=2,
        header_brand="LITE.YTM // MK-II",
        header_meta="HI-FI AUDIO DECK · WASAPI",
    ),
    "retro_phosphor": ThemeTokens(
        key="retro_phosphor",
        label="Retro-Future CRT",
        void="#0C1110",          # Deep dark studio hardware casing
        surface="#141B19",       # Matte anodized faceplate
        surface_inner="#080D0B", # Recessed CRT phosphor display well
        surface_hover="#1D2724",
        surface_active="#152B24",
        border="#263832",
        border_strong="#407566",
        accent="#44E0A8",        # Classic phosphor mint-teal CRT glow
        accent_hover="#6CF2C2",
        accent_soft="#102C23",
        accent_alt="#F0944D",    # Warm tungsten indicator accent
        text="#E5F2EE",
        text_soft="#B4CCC4",
        text_muted="#6B8A80",
        danger="#DE6464",
        dot_color="#1A2622",
        accent_fg="#08120F",
        ui_font="Bahnschrift",
        mono_font="Lucida Console",
        ui_font_size=13,
        bg_pattern="brushed_metal",
        frame_style="hardware_bezel",
        meter_style="vu_led",
        tactile_keys=True,
        oled_well=True,
        show_ruler=True,
        lamp_glow=False,
        radius=2,
        header_brand="LITE.YTM // CRT-04",
        header_meta="PHOSPHOR CONSOLE · WASAPI",
    ),
    "cyberpunk_pulse": ThemeTokens(
        key="cyberpunk_pulse",
        label="Cyberpunk Pulse",
        void="#070814",          # Deep synthwave indigo-void
        surface="#0E1024",       # Midnight blue-violet HUD panel
        surface_inner="#090B1A", # Recessed cyber viewport
        surface_hover="#171938",
        surface_active="#201C48",
        border="#2A2B58",
        border_strong="#7C4DFF", # Electric violet HUD edge
        accent="#2EE8FF",        # Electric cyber cyan
        accent_hover="#6BF0FF",
        accent_soft="#171B3D",
        accent_alt="#C084FC",    # Neon lavender-violet
        text="#EEF6FF",
        text_soft="#BDC9E6",
        text_muted="#7582A8",
        danger="#FF4D79",
        dot_color="#1C224A",
        accent_fg="#070814",
        ui_font="Bahnschrift SemiCondensed",
        mono_font="Consolas",
        ui_font_size=13,
        bg_pattern="cyber_gradient",
        frame_style="cyber_chamfer",
        meter_style="cyber_bars",
        tactile_keys=False,
        oled_well=False,
        show_ruler=False,
        lamp_glow=False,
        radius=0,
        grad_mid="#8B5CF6",      # Vivid electric purple
        grad_end="#F43F8E",      # Hot neon magenta
        header_brand="LITE.YTM // PULSE",
        header_meta="CYBER HUD · NO-VIDEO · WASAPI",
    ),
    "deadlocked": ThemeTokens(
        key="deadlocked",
        label="Deadlocked",
        void="#13100D",          # Deep warm espresso-charcoal noir
        surface="#1C1814",       # Elevated warm umber card surface
        surface_inner="#16130F", # Soft recessed espresso surface
        surface_hover="#262019", # Aged warm leather hover
        surface_active="#251E30",# Subtle Spirit-amethyst + espresso selection
        border="#2B241C",        # Whisper-soft translucent brass hairline (~12%)
        border_strong="#6E5B3E", # Gentle burnished brass focus/hover edge
        accent="#9D7BE0",        # Occult Spirit Violet (Play medallion, Search, active track)
        accent_hover="#B495F0",
        accent_soft="#251C36",
        accent_alt="#E6BC65",    # Burnished Antique Brass Gold (wordmark, headings, Deco rules)
        text="#EFE8DB",          # Aged cream parchment
        text_soft="#CBBFA9",
        text_muted="#8A8070",
        danger="#D96B5C",        # Warm noir crimson
        dot_color="#262019",
        accent_fg="#120E1A",
        ui_font="Segoe UI",
        mono_font="Consolas",
        display_font="Yeseva One",
        ui_font_size=13,
        bg_pattern="noir_grain",
        frame_style="deco_brass",
        meter_style="deco_bars",
        tactile_keys=False,
        oled_well=False,
        show_ruler=False,
        lamp_glow=False,
        radius=8,
        header_brand="LITE.YTM +",
        header_meta="OCCULT NOIR · NO-VIDEO · WASAPI",
    ),
    "minimal_flat": ThemeTokens(
        key="minimal_flat",
        label="Minimal (Flat)",
        void="#111316",
        surface="#16191E",
        surface_inner="#1A1E24",
        surface_hover="#222730",
        surface_active="#282F3A",
        border="#282E38",
        border_strong="#4A5568",
        accent="#D9DEE7",
        accent_hover="#FFFFFF",
        accent_soft="#262C36",
        accent_alt="#9AA4B2",
        text="#E8ECF2",
        text_soft="#BCC4D0",
        text_muted="#7A8494",
        danger="#CC666D",
        dot_color="#111316",
        accent_fg="#111316",
        ui_font="Segoe UI",
        mono_font="Consolas",
        ui_font_size=13,
        bg_pattern="flat",
        frame_style="flat",
        meter_style="ascii",
        tactile_keys=False,
        oled_well=False,
        show_ruler=False,
        lamp_glow=False,
        radius=4,
        header_brand="LITE.YTM",
        header_meta="Audio Core · No-Video · WASAPI",
    ),
}

DEFAULT_THEME_KEY = "ascii_night"

# Map removed legacy keys gracefully to Cyberpunk Pulse for existing user databases
_LEGACY_THEME_ALIASES: dict[str, str] = {
    "flowcore_neon": "cyberpunk_pulse",
    "flowcore_cyber": "cyberpunk_pulse",
}


def get_theme(key: str | None) -> ThemeTokens:
    if key:
        resolved = _LEGACY_THEME_ALIASES.get(key, key)
        if resolved in THEMES:
            return THEMES[resolved]
    return THEMES[DEFAULT_THEME_KEY]


def build_stylesheet(t: ThemeTokens) -> str:
    load_bundled_fonts()
    r = t.radius
    ui_f = f'"{t.ui_font}", "Segoe UI", Arial, sans-serif'
    mono_f = f'"{t.mono_font}", "Consolas", monospace'
    disp_f = f'"{t.display_font}", "Rockwell", "Georgia", serif' if t.display_font else ui_f
    is_ascii = t.frame_style == "ascii_tui"
    is_cyber = t.frame_style == "cyber_chamfer"
    is_hw = t.frame_style == "hardware_bezel"
    is_deco = t.frame_style == "deco_brass"

    # ── Frame CSS: custom-painted frames let ImmersiveFrame draw their own borders ──
    if is_ascii or is_cyber or is_deco:
        frame_css = """
QFrame#headerStrip, QFrame#sidePanel, QFrame#playerBar {
    background-color: transparent;
    border: none;
}
"""
    elif is_hw:
        frame_css = f"""
QFrame#headerStrip, QFrame#sidePanel {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {t.surface_hover}, stop:0.08 {t.surface}, stop:1 {t.surface});
    border-top: 1px solid {t.border_strong};
    border-left: 1px solid {t.border};
    border-right: 1px solid {t.border};
    border-bottom: 2px solid {t.void};
    border-radius: {r}px;
}}
QFrame#playerBar {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {t.surface_hover}, stop:0.12 {t.surface}, stop:1 {t.void});
    border-top: 2px solid {t.accent};
    border-left: 1px solid {t.border};
    border-right: 1px solid {t.border};
    border-bottom: 2px solid {t.void};
    border-radius: {r}px;
}}
"""
    else:
        frame_css = f"""
QFrame#headerStrip, QFrame#sidePanel {{
    background-color: {t.surface};
    border: 1px solid {t.border};
    border-radius: {r}px;
}}
QFrame#playerBar {{
    background-color: {t.surface};
    border: 1px solid {t.border};
    border-top: 2px solid {t.accent};
    border-radius: {r}px;
}}
"""

    # ── Recessed OLED Display Well (Retro-Future) vs transparent Left Info ──
    if t.oled_well:
        oled_css = f"""
QFrame#oledWell {{
    background-color: {t.surface_inner};
    border-top: 1px solid #060708;
    border-left: 1px solid #060708;
    border-right: 1px solid {t.border};
    border-bottom: 1px solid {t.border_strong};
    border-radius: 2px;
}}
QFrame#oledWell QLabel#trackTitle {{
    color: {t.accent};
    font-family: {mono_f};
    font-size: 12px;
    font-weight: 700;
}}
QFrame#oledWell QLabel#mutedLabel {{
    color: {t.accent_alt};
    font-family: {mono_f};
    font-size: 11px;
}}
"""
    else:
        oled_css = """
QFrame#oledWell {
    background-color: transparent;
    border: none;
}
"""

    # ── Buttons, Play Button & Sliders tailored to each theme's physical/visual identity ──
    if t.tactile_keys:
        icon_btn_css = f"""
QPushButton#iconButton {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {t.surface_hover}, stop:1 {t.surface});
    border-top: 1px solid {t.border_strong};
    border-left: 1px solid {t.border};
    border-right: 1px solid {t.border};
    border-bottom: 3px solid {t.void};
    border-radius: {r}px;
    min-width: 32px;
    min-height: 32px;
    max-width: 32px;
    max-height: 32px;
    padding: 0px;
}}
QPushButton#iconButton:hover {{
    border-top-color: {t.accent};
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {t.surface_active}, stop:1 {t.surface_hover});
}}
QPushButton#iconButton:pressed {{
    border-top: 2px solid {t.void};
    border-bottom: 1px solid {t.border};
    background-color: {t.surface_inner};
}}
QPushButton#iconButton[active="true"] {{
    background-color: {t.accent_soft};
    border-top: 2px solid {t.void};
    border-left: 1px solid {t.accent};
    border-right: 1px solid {t.accent};
    border-bottom: 1px solid {t.accent};
}}
QPushButton#iconButton:disabled {{
    background: transparent;
    border: 1px solid transparent;
}}
QPushButton#playButton {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {t.accent_hover}, stop:1 {t.accent});
    border-top: 1px solid {t.text};
    border-left: 1px solid {t.accent};
    border-right: 1px solid {t.accent};
    border-bottom: 3px solid {t.void};
    border-radius: {r}px;
    min-width: 44px;
    min-height: 36px;
    max-width: 44px;
    max-height: 36px;
    padding: 0px;
}}
QPushButton#playButton:hover {{
    background-color: {t.accent_hover};
}}
QPushButton#playButton:pressed {{
    border-top: 2px solid {t.void};
    border-bottom: 1px solid {t.accent};
    background-color: {t.accent};
}}
QPushButton#accentButton {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {t.accent_soft}, stop:1 {t.surface});
    border-top: 1px solid {t.accent};
    border-left: 1px solid {t.accent};
    border-right: 1px solid {t.accent};
    border-bottom: 3px solid {t.void};
    border-radius: {r}px;
    padding: 5px 14px;
    color: {t.accent};
    font-size: 12px;
    font-weight: 700;
    letter-spacing: 0.5px;
}}
QPushButton#accentButton:hover {{
    background: {t.accent};
    color: {t.accent_fg};
}}
"""
        slider_css = f"""
QSlider::groove:horizontal {{
    height: 5px;
    background: {t.surface_inner};
    border: 1px solid {t.border};
    border-radius: 1px;
}}
QSlider::sub-page:horizontal {{
    background: {t.accent};
    border-radius: 1px;
}}
QSlider::handle:horizontal {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {t.border_strong}, stop:0.42 {t.text_soft}, stop:0.5 {t.accent}, stop:0.58 {t.text_soft}, stop:1 {t.border_strong});
    border: 1px solid {t.void};
    width: 12px;
    height: 16px;
    margin: -6px 0;
    border-radius: 2px;
}}
QSlider::handle:horizontal:hover {{
    background: {t.accent_hover};
}}
"""
    elif is_cyber:
        gm = t.grad_mid or t.border_strong
        ge = t.grad_end or t.accent_alt
        icon_btn_css = f"""
QPushButton#iconButton {{
    background-color: rgba(18, 22, 54, 150);
    border: 1px solid {t.border};
    border-radius: 0px;
    min-width: 32px;
    min-height: 32px;
    max-width: 32px;
    max-height: 32px;
    padding: 0px;
}}
QPushButton#iconButton:hover {{
    background-color: {t.surface_hover};
    border-color: {t.accent};
}}
QPushButton#iconButton:pressed {{
    background-color: {t.surface_active};
}}
QPushButton#iconButton[active="true"] {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #142B47, stop:1 #2E1547);
    border: 1px solid {t.accent};
}}
QPushButton#iconButton:disabled {{
    background-color: transparent;
    border-color: transparent;
}}
QPushButton#playButton {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {t.accent}, stop:0.55 {gm}, stop:1 {ge});
    border: 1px solid {t.accent_hover};
    border-radius: 0px;
    min-width: 44px;
    min-height: 36px;
    max-width: 44px;
    max-height: 36px;
    padding: 0px;
}}
QPushButton#playButton:hover {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {t.accent_hover}, stop:0.6 {t.accent_alt}, stop:1 {ge});
}}
QPushButton#accentButton {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #102642, stop:1 #2A1648);
    border: 1px solid {t.accent};
    border-radius: 0px;
    padding: 6px 14px;
    color: {t.accent};
    font-size: 12px;
    font-weight: 700;
    letter-spacing: 0.8px;
}}
QPushButton#accentButton:hover {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {t.accent}, stop:1 {gm});
    border-color: {t.accent_hover};
    color: {t.accent_fg};
}}
"""
        slider_css = f"""
QSlider::groove:horizontal {{
    height: 4px;
    background: {t.border};
    border-radius: 0px;
}}
QSlider::sub-page:horizontal {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {t.accent}, stop:0.55 {gm}, stop:1 {ge});
    border-radius: 0px;
}}
QSlider::handle:horizontal {{
    background: {t.accent_hover};
    border: 1px solid {gm};
    width: 10px;
    height: 14px;
    margin: -5px 0;
    border-radius: 0px;
}}
QSlider::handle:horizontal:hover {{
    background: #FFFFFF;
    border-color: {t.accent};
}}
"""
    elif is_ascii:
        icon_btn_css = f"""
QPushButton#iconButton {{
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 0px;
    min-width: 32px;
    min-height: 32px;
    max-width: 32px;
    max-height: 32px;
    padding: 0px;
}}
QPushButton#iconButton:hover {{
    background-color: {t.surface_hover};
    border: 1px solid {t.border_strong};
}}
QPushButton#iconButton:pressed {{
    background-color: {t.surface_active};
}}
QPushButton#iconButton[active="true"] {{
    background-color: {t.accent_soft};
    border: 1px solid {t.accent};
}}
QPushButton#iconButton:disabled {{
    background-color: transparent;
    border-color: transparent;
}}
QPushButton#playButton {{
    background-color: {t.accent};
    border: 1px solid {t.accent_hover};
    border-radius: 0px;
    min-width: 40px;
    min-height: 34px;
    max-width: 40px;
    max-height: 34px;
    padding: 0px;
}}
QPushButton#playButton:hover {{
    background-color: {t.accent_hover};
}}
QPushButton#accentButton {{
    background-color: {t.accent_soft};
    border: 1px solid {t.accent};
    border-radius: 0px;
    padding: 6px 14px;
    color: {t.accent};
    font-family: {mono_f};
    font-size: 12px;
    font-weight: 700;
}}
QPushButton#accentButton:hover {{
    background-color: {t.accent};
    border: 1px solid {t.accent_hover};
    color: {t.accent_fg};
}}
"""
        slider_css = f"""
QSlider::groove:horizontal {{
    height: 2px;
    background: {t.border};
}}
QSlider::sub-page:horizontal {{
    background: {t.accent};
}}
QSlider::handle:horizontal {{
    background: {t.accent};
    border: 1px solid {t.void};
    width: 8px;
    height: 12px;
    margin: -5px 0;
    border-radius: 0px;
}}
QSlider::handle:horizontal:hover {{
    background: {t.accent_hover};
}}
"""
    elif is_deco:
        icon_btn_css = f"""
QPushButton#iconButton {{
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: {r}px;
    min-width: 32px;
    min-height: 32px;
    max-width: 32px;
    max-height: 32px;
    padding: 0px;
}}
QPushButton#iconButton:hover {{
    background-color: {t.surface_hover};
    border: 1px solid {t.border_strong};
}}
QPushButton#iconButton:pressed {{
    background-color: {t.surface_inner};
}}
QPushButton#iconButton[active="true"] {{
    background-color: {t.accent_soft};
    border: 1px solid {t.accent};
}}
QPushButton#iconButton:disabled {{
    background-color: transparent;
    border-color: transparent;
}}
QPushButton#playButton {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {t.accent_hover}, stop:1 {t.accent});
    border: 1px solid {t.accent_hover};
    border-radius: 20px;
    min-width: 38px;
    min-height: 38px;
    max-width: 38px;
    max-height: 38px;
    padding: 0px;
}}
QPushButton#playButton:hover {{
    background: {t.accent_hover};
    border-color: {t.text};
}}
QPushButton#playButton:pressed {{
    background: {t.accent};
    border-color: {t.accent};
}}
QPushButton#accentButton {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {t.accent_hover}, stop:1 {t.accent});
    border: 1px solid {t.accent_hover};
    border-radius: {r}px;
    padding: 6px 14px;
    color: {t.accent_fg};
    font-size: 12px;
    font-weight: 700;
}}
QPushButton#accentButton:hover {{
    background: {t.accent_hover};
    border-color: {t.text};
    color: {t.accent_fg};
}}
"""
        slider_css = f"""
QSlider::groove:horizontal {{
    height: 4px;
    background: {t.border};
    border-radius: 2px;
}}
QSlider::sub-page:horizontal {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {t.accent}, stop:1 {t.accent_alt});
    border-radius: 2px;
}}
QSlider::handle:horizontal {{
    background: {t.accent_alt};
    border: 1px solid {t.void};
    width: 12px;
    height: 12px;
    margin: -4px 0;
    border-radius: 6px;
}}
QSlider::handle:horizontal:hover {{
    background: {t.text};
}}
"""
    else:
        icon_btn_css = f"""
QPushButton#iconButton {{
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: {r}px;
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
QPushButton#playButton {{
    background-color: {t.accent};
    border: 1px solid {t.accent_hover};
    border-radius: {r}px;
    min-width: 40px;
    min-height: 36px;
    max-width: 40px;
    max-height: 36px;
    padding: 0px;
}}
QPushButton#playButton:hover {{
    background-color: {t.accent_hover};
}}
QPushButton#accentButton {{
    background-color: {t.accent_soft};
    border: 1px solid {t.accent};
    border-radius: {r}px;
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
"""
        slider_css = f"""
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
"""

    border_style = "solid"
    tab_top_border = (
        f"2px solid {t.grad_mid}"
        if (is_cyber and t.grad_mid)
        else (f"2px solid {t.accent_alt}" if is_deco else f"2px solid {t.accent}")
    )
    tab_font_css = f"font-family: {mono_f};" if is_ascii else (f"font-family: {disp_f};" if is_deco else "")
    brand_font_css = disp_f if is_deco else mono_f
    brand_color = t.accent_alt if is_deco else t.accent
    brand_size = "15px" if is_deco else "12px"
    track_title_font = f"font-family: {disp_f};" if is_deco else ""

    return f"""
QMainWindow {{
    background-color: {t.void};
}}

QWidget {{
    background-color: transparent;
    color: {t.text};
    font-family: {ui_f};
    font-size: {t.ui_font_size}px;
}}

QDialog, QInputDialog, QMessageBox {{
    background-color: {t.surface};
    color: {t.text};
}}

QCheckBox {{
    spacing: 8px;
    color: {t.text};
    font-size: {t.ui_font_size}px;
}}

QCheckBox::indicator {{
    width: 15px;
    height: 15px;
    border: 1px {border_style} {t.border_strong};
    border-radius: {r}px;
    background-color: {t.surface_inner};
}}

QCheckBox::indicator:checked {{
    background-color: {t.accent};
    border-color: {t.accent};
}}

QCheckBox::indicator:hover {{
    border-color: {t.accent};
}}

QFrame#settingsCard {{
    background-color: {t.surface_inner};
    border: 1px {border_style} {t.border};
    border-radius: {r}px;
}}

QPushButton#hotkeyButton {{
    background-color: {t.void};
    border: 1px {border_style} {t.border};
    border-radius: {r}px;
    padding: 4px 10px;
    font-family: {mono_f};
    font-size: 11px;
    color: {t.text_soft};
    min-width: 145px;
}}

QPushButton#hotkeyButton:hover {{
    border-color: {t.border_strong};
    color: {t.text};
}}

QPushButton#hotkeyButton[capturing="true"] {{
    background-color: {t.accent_soft};
    border-color: {t.accent};
    color: {t.accent};
}}

QPushButton#hotkeyButton[conflict="true"] {{
    border-color: {t.danger};
    color: {t.danger};
}}

{frame_css}
{oled_css}

QLabel#brandTitle {{
    font-family: {brand_font_css};
    font-size: {brand_size};
    font-weight: 700;
    color: {brand_color};
    letter-spacing: 1.4px;
}}

QLabel#brandSub {{
    font-family: {mono_f};
    font-size: 10px;
    color: {t.text_muted};
    letter-spacing: 0.6px;
}}

QLineEdit, QComboBox {{
    background-color: {t.surface_inner};
    border: 1px {border_style} {t.border};
    border-radius: {r}px;
    padding: 6px 10px;
    color: {t.text};
    selection-background-color: {t.accent};
    selection-color: {t.accent_fg};
}}

QLineEdit:focus, QComboBox:focus {{
    border: 1px solid {t.accent};
}}

QComboBox#themeCombo {{
    font-family: {ui_f};
    font-size: 12px;
    padding: 3px 8px;
    background-color: {t.void};
    border: 1px {border_style} {t.border};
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

QPushButton {{
    background-color: {t.surface_inner};
    border: 1px {border_style} {t.border};
    border-radius: {r}px;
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

QPushButton#ghostButton {{
    background-color: transparent;
    border: 1px {border_style} transparent;
    border-radius: {r}px;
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

{icon_btn_css}

QPushButton#accentButton:disabled {{
    background-color: transparent;
    border-color: {t.border};
    color: {t.text_muted};
}}

QPushButton#warnButton {{
    background-color: transparent;
    border: 1px {border_style} {t.danger};
    border-radius: {r}px;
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
    border: 1px {border_style} {t.border_strong if is_cyber else t.border};
    border-radius: {r}px;
    background-color: {t.surface};
    top: -1px;
}}

QTabBar::tab {{
    background-color: transparent;
    border: 1px {border_style} transparent;
    border-bottom: none;
    border-top-left-radius: {r}px;
    border-top-right-radius: {r}px;
    padding: 7px 16px;
    margin-right: 4px;
    color: {t.text_muted};
    {tab_font_css}
    font-size: 12px;
    font-weight: 500;
    letter-spacing: {"0.8px" if is_cyber else "0.2px"};
}}

QTabBar::tab:selected {{
    background-color: {t.surface};
    border-color: {t.border_strong if is_cyber else t.border};
    border-top: {tab_top_border};
    color: {t.accent_alt if is_deco else (t.accent if is_cyber else t.text)};
    font-weight: 600;
}}

QTabBar::tab:hover:!selected {{
    color: {t.text_soft};
    background-color: {t.surface_inner};
}}

QListWidget, QTreeWidget {{
    background-color: {t.surface_inner};
    border: {"none" if is_deco else f"1px {border_style} {t.border}"};
    border-radius: {max(4, r - 2) if is_deco else r}px;
    outline: none;
    padding: 4px;
}}

QListWidget::item {{
    padding: 6px 8px;
    border-radius: {min(r, 2)}px;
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
    border-bottom: 1px {border_style} {t.border};
    padding: 6px 8px;
    font-size: 11px;
    font-weight: 600;
}}

QLabel#sectionTitle {{
    {f"font-family: {mono_f};" if is_ascii else (f"font-family: {disp_f};" if is_deco else "")}
    font-size: {"13px" if is_deco else "12px"};
    font-weight: 700;
    color: {t.accent_alt if (is_cyber or is_ascii or is_deco) else t.text_soft};
    letter-spacing: {"1.0px" if (is_cyber or is_hw) else "0.5px"};
}}

QLabel#trackTitle {{
    {track_title_font}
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
    padding: 18px 16px;
}}

QLabel#emptyAsciiArt {{
    font-family: {mono_f};
    color: {t.border_strong};
    font-size: 11px;
}}

QLabel#monoTime {{
    font-family: {mono_f};
    color: {t.text_muted};
    font-size: 11px;
}}

QLabel#statusBadge {{
    background-color: {t.void};
    border: 1px {border_style} {t.border_strong if is_cyber else t.border};
    border-radius: {r}px;
    padding: 2px 8px;
    color: {t.accent_alt};
    font-family: {mono_f};
    font-size: 10px;
}}

{slider_css}

QScrollBar:vertical {{
    background: {t.void};
    width: 8px;
    margin: 2px;
    border-radius: {min(r, 2)}px;
}}

QScrollBar::handle:vertical {{
    background: {t.border_strong};
    min-height: 24px;
    border-radius: {min(r, 2)}px;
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
    font-family: {ui_f};
}}

QMenu::item {{
    padding: 6px 20px 6px 10px;
    border-radius: {min(r, 3)}px;
    color: {t.text};
}}

QMenu::item:selected {{
    background-color: {t.surface_active};
    color: {t.accent};
}}

QMenu::separator {{
    height: 1px;
    background: {t.border};
    margin: 4px 8px;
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
