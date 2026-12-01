# app/highlight_colors.py
"""Ctrl+1..0 color shortcuts shared by the editor and the viewer (pure Python, no Qt)."""
from __future__ import annotations

RGB = tuple[float, float, float]

COLOR_SHORTCUTS: dict[int, tuple[str, RGB]] = {
    1: ("Green",  (0.06, 0.72, 0.50)),
    2: ("Red",    (0.94, 0.27, 0.27)),
    3: ("Yellow", (0.95, 0.77, 0.06)),
    4: ("Pink",   (0.95, 0.45, 0.71)),
    5: ("Blue",   (0.15, 0.45, 0.96)),
    6: ("Orange", (0.97, 0.45, 0.09)),
    7: ("Purple", (0.55, 0.36, 0.96)),
    8: ("Cyan",   (0.02, 0.71, 0.83)),
    9: ("Grey",   (0.42, 0.45, 0.50)),
    0: ("Black",  (0.00, 0.00, 0.00)),
}
