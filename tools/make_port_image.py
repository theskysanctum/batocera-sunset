#!/usr/bin/env python3
"""Make the 640x480 Ports list image for Sunset.

Uses the app's own background, icons, fonts and palette (no extra packages),
so the image matches the app and the Night Sky theme.

Run from the project folder:
    python3 tools/make_port_image.py
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

ROOT = Path(__file__).resolve().parent.parent
APP_DIR = ROOT / "overlay" / "roms" / "ports" / ".data" / "sunset"
OUT = ROOT / "overlay" / "roms" / "ports" / "images" / "sunset.png"
sys.path.insert(0, str(APP_DIR))

import pygame  # noqa: E402
import sunset_ui as ui  # noqa: E402

W, H = 640, 480


def main():
    pygame.init()
    surface = pygame.Surface((W, H))
    # Crop the 16:9 app background to 4:3 and keep the centre.
    scaled_w = round(ui.WIDTH * H / ui.HEIGHT)
    scaled = pygame.transform.scale(ui.background(), (scaled_w, H))
    surface.blit(scaled, (0, 0), pygame.Rect((scaled_w - W) // 2, 0, W, H))

    fonts = ui.Fonts()
    title_font = fonts.get("title", 52)
    sub_font = fonts.get("body", 21)
    tag_font = fonts.get("bold", 15)

    def center_text(text, font, color, center_y):
        ui.draw_text(
            surface, text, font, color, W // 2,
            center_y - font.get_height() // 2, "center",
        )

    # Warm spark and name, like the app header.
    title = "SUNSET"
    scale = 3
    spark_w = 16 * scale
    gap = 12
    title_w = title_font.size(title)[0]
    left = (W - spark_w - gap - title_w) // 2
    ui.draw_spark(surface, left, 60 - spark_w // 2, scale)
    ui.draw_text(
        surface, title, title_font, ui.INK, left + spark_w + gap,
        60 - title_font.get_height() // 2, "left",
    )
    center_text("ADD-ONS FOR BATOCERA", tag_font, ui.CYAN, 106)

    tile = 112
    y = 136
    for key, x in (("skydisc", W // 2 - tile - 22), ("nightsky", W // 2 + 22)):
        ui.draw_icon(surface, key, pygame.Rect(x, y, tile, tile), scale=6)

    center_text("SkyDisc and the Night Sky theme", sub_font, ui.SOFT, 286)
    ui.blit_gradient(surface, W // 2 - 120, 314, 240, 10, 0, 240, 5)
    center_text("DOWNLOAD AND INSTALL", tag_font, ui.CYAN, 348)
    center_text("theskysanctum.com/batocera", tag_font, ui.MUTED, 414)

    OUT.parent.mkdir(parents=True, exist_ok=True)
    pygame.image.save(surface, str(OUT))
    pygame.quit()
    print(f"Wrote {OUT} ({OUT.stat().st_size} bytes)")


if __name__ == "__main__":
    raise SystemExit(main())
