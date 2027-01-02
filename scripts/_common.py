# -*- coding: utf-8 -*-
"""
Shared helpers for image-diagram-to-editable-pptx.

Provides:
  * HSV-inspired colour metrics so block/icon detection works on ANY theme
    colour (blue, orange, green, red, purple, cyan, teal, dark neutral).
  * Cross-platform font auto-detection (Windows / macOS / Linux + env override).
  * Cross-platform LibreOffice (soffice) auto-detection.
"""
import os
import shutil
import sys

import numpy as np


VERSION = '1.1.0'


def ensure_utf8_stdio():
    """Avoid UnicodeEncodeError on non-UTF-8 Windows consoles (e.g. cp1252)."""
    for stream in (sys.stdout, sys.stderr):
        reconf = getattr(stream, 'reconfigure', None)
        if reconf is not None:
            try:
                reconf(encoding='utf-8', errors='replace')
            except Exception:
                pass


def rgb_to_hsv_metrics(arr):
    """Compute vectorised (lum, sat, chroma) arrays from an RGB uint8 image.

    Returns:
        lum    : float32 array in [0, 255] — perceived luminance (Rec. 601).
        sat    : float32 array in [0, 1]   — HSV saturation (chroma / max).
        chroma : float32 array in [0, 255] — max(R,G,B) - min(R,G,B).
    """
    a = np.asarray(arr, dtype=np.float32)
    r, g, b = a[:, :, 0], a[:, :, 1], a[:, :, 2]
    mx = np.maximum(np.maximum(r, g), b)
    mn = np.minimum(np.minimum(r, g), b)
    chroma = mx - mn
    sat = np.divide(chroma, mx, out=np.zeros_like(chroma), where=mx > 1e-6)
    lum = 0.299 * r + 0.587 * g + 0.114 * b
    return lum, sat, chroma


def is_accent_pixel(lum, sat, chroma,
                    min_chroma=55.0, min_sat=0.28, max_lum=225.0):
    """True for saturated foreground colours of ANY hue (not grey/white/black)."""
    return (chroma >= min_chroma) & (sat >= min_sat) & (lum <= max_lum)


def detect_canvas_polarity(arr, border_px=6):
    """Sample border pixels to detect dark vs light canvas polarity.

    Returns (is_dark_canvas, bg_rgb_tuple, bg_lum_float).
    """
    a = np.asarray(arr, dtype=np.float32)
    h, w = a.shape[:2]
    b = max(1, min(int(border_px), h // 4, w // 4))
    strips = [
        a[:b, :, :].reshape(-1, 3),
        a[-b:, :, :].reshape(-1, 3),
        a[:, :b, :].reshape(-1, 3),
        a[:, -b:, :].reshape(-1, 3),
    ]
    border = np.concatenate(strips, axis=0)
    med = np.median(border, axis=0)
    bg_rgb = (int(round(med[0])), int(round(med[1])), int(round(med[2])))
    bg_lum = 0.299 * float(med[0]) + 0.587 * float(med[1]) + 0.114 * float(med[2])
    return (bg_lum < 110.0), bg_rgb, float(bg_lum)


def rgb_hex_luminance(hexstr, default=0.0):
    """Perceived luminance [0, 255] of a '#RRGGBB' hex colour string."""
    s = str(hexstr or '').strip().lstrip('#')
    if len(s) != 6:
        return float(default)
    try:
        r = int(s[0:2], 16)
        g = int(s[2:4], 16)
        b = int(s[4:6], 16)
    except ValueError:
        return float(default)
    return 0.299 * r + 0.587 * g + 0.114 * b


def _first_existing(paths):
    for p in paths:
        if p and os.path.isfile(p):
            return p
    return None


def find_default_fonts():
    """Auto-detect (bold_font_path, regular_font_path, font_family_name).

    Priority:
      1. Environment variables DIAGRAM_FONT_BOLD / DIAGRAM_FONT_REG (+ DIAGRAM_FONT_NAME)
      2. Windows: Microsoft YaHei (msyhbd.ttc / msyh.ttc)
      3. macOS:   PingFang SC / STHeiti
      4. Linux:   Noto Sans CJK SC / WenQuanYi Zen Hei / DejaVu Sans
    """
    env_bold = os.environ.get('DIAGRAM_FONT_BOLD')
    env_reg = os.environ.get('DIAGRAM_FONT_REG')
    env_name = os.environ.get('DIAGRAM_FONT_NAME')
    if env_bold and env_reg and os.path.isfile(env_bold) and os.path.isfile(env_reg):
        return env_bold, env_reg, (env_name or 'Microsoft YaHei')

    candidates = [
        # Windows
        (r'C:\Windows\Fonts\msyhbd.ttc',
         r'C:\Windows\Fonts\msyh.ttc',
         'Microsoft YaHei'),
        # macOS
        ('/System/Library/Fonts/STHeiti Medium.ttc',
         '/System/Library/Fonts/STHeiti Light.ttc',
         'STHeiti'),
        ('/System/Library/Fonts/PingFang.ttc',
         '/System/Library/Fonts/PingFang.ttc',
         'PingFang SC'),
        # Linux — Noto Sans CJK (Debian/Ubuntu fonts-noto-cjk)
        ('/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc',
         '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc',
         'Noto Sans CJK SC'),
        ('/usr/share/fonts/noto-cjk/NotoSansCJK-Bold.ttc',
         '/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc',
         'Noto Sans CJK SC'),
        ('/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc',
         '/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc',
         'Noto Sans CJK SC'),
        # Linux — WenQuanYi Zen Hei
        ('/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc',
         '/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc',
         'WenQuanYi Zen Hei'),
        # Linux — fallback Latin
        ('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf',
         '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',
         'DejaVu Sans'),
    ]
    for bold_p, reg_p, family in candidates:
        if os.path.isfile(bold_p) and os.path.isfile(reg_p):
            return bold_p, reg_p, (env_name or family)

    return (env_bold or '', env_reg or '', env_name or 'Microsoft YaHei')


def find_soffice(explicit=None):
    """Locate the LibreOffice `soffice` executable across platforms."""
    if explicit:
        if os.path.isfile(explicit):
            return explicit
        raise FileNotFoundError(f'Specified LibreOffice executable not found: {explicit}')

    env_path = os.environ.get('SOFFICE_PATH')
    if env_path and os.path.isfile(env_path):
        return env_path

    for name in ('soffice', 'libreoffice'):
        found = shutil.which(name)
        if found:
            return found

    fallbacks = [
        r'C:\Program Files\LibreOffice\program\soffice.exe',
        r'C:\Program Files (x86)\LibreOffice\program\soffice.exe',
        '/Applications/LibreOffice.app/Contents/MacOS/soffice',
        '/usr/bin/soffice',
        '/usr/bin/libreoffice',
    ]
    found = _first_existing(fallbacks)
    if found:
        return found

    raise FileNotFoundError(
        'LibreOffice (soffice) not found. Install LibreOffice or pass '
        '--soffice /path/to/soffice (or set SOFFICE_PATH).'
    )
