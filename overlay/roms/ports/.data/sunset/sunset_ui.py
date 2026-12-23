#!/usr/bin/env python3
"""Sunset - Pygame add-ons app for Batocera.

The palette, fonts, pixel icons and background follow the Night Sky theme.
"""
from __future__ import annotations

import argparse
import os
import queue
import sys
import threading
import traceback
from pathlib import Path

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import pygame

import sunset_core as core

BASE_DIR = Path(__file__).resolve().parent
FONT_DIR = BASE_DIR / "fonts"
BACKGROUND_PATH = BASE_DIR / "background.png"
WIDTH, HEIGHT = 1280, 720

# Night Sky palette (same values as the theme's theme.xml)
NIGHT = (9, 11, 18)
PANEL = (18, 22, 36)
PANEL2 = (23, 28, 46)
INK = (247, 248, 252)
SOFT = (205, 213, 231)
MUTED = (142, 153, 178)
GOLD = (255, 212, 59)
ORANGE = (255, 138, 42)
PINK = (240, 51, 106)
CYAN = (111, 211, 245)
CYAN_DEEP = (54, 169, 216)
BORDER = (59, 68, 88)  # lineStrong over panel
LINE = (40, 47, 64)    # line over panel

CARD_X = 72
CARD_W = WIDTH - 2 * CARD_X
CARD_H = 152
ICON_SIZE = 96
VIEW_TOP = 180
VIEW_BOTTOM = 590
VIEW_HEIGHT = VIEW_BOTTOM - VIEW_TOP
HEADER_H = 28
HEADER_GAP = 4
CARD_GAP = 12
GROUP_GAP = 8

SKYDISC_PIXELS = (
    ((14, 34, 54), [(6, 1, 4, 1), (4, 2, 8, 1), (3, 3, 10, 1), (2, 4, 12, 1),
                    (2, 5, 12, 1), (1, 6, 14, 4), (2, 10, 12, 1), (2, 11, 12, 1),
                    (3, 12, 10, 1), (4, 13, 8, 1), (6, 14, 4, 1)]),
    ((124, 198, 238), [(5, 2, 6, 1), (4, 3, 8, 1), (3, 4, 10, 1), (3, 5, 10, 1),
                       (2, 6, 12, 4), (3, 10, 10, 1), (3, 11, 10, 1), (4, 12, 8, 1),
                       (5, 13, 6, 1)]),
    ((231, 241, 251), [(5, 3, 1, 1), (4, 4, 1, 1), (3, 5, 1, 2), (2, 8, 1, 1)]),
    ((75, 154, 203), [(11, 9, 1, 1), (10, 10, 1, 1), (9, 11, 1, 1)]),
    ((14, 34, 54), [(6, 5, 4, 1), (5, 6, 6, 4), (6, 10, 4, 1)]),
    ((255, 197, 61), [(6, 6, 4, 4)]),
    ((255, 255, 255), [(7, 7, 2, 2)]),
)

NIGHTSKY_PIXELS = (
    (GOLD, [(10, 3, 3, 1), (9, 4, 2, 1), (9, 5, 1, 1), (9, 6, 2, 1), (10, 7, 3, 1)]),
    (CYAN, [(3, 3, 1, 1), (6, 2, 1, 1), (7, 6, 1, 1), (2, 9, 1, 1),
            (5, 11, 1, 1), (12, 11, 1, 1)]),
    (PINK, [(4, 5, 1, 1), (4, 7, 1, 1)]),
    (ORANGE, [(3, 6, 1, 1), (5, 6, 1, 1)]),
    (GOLD, [(4, 6, 1, 1)]),
)

RGSX_PIXELS = (
    ((20, 32, 70), [(2, 1, 12, 1), (1, 2, 14, 12), (2, 14, 12, 1)]),
    ((31, 106, 179), [(3, 2, 10, 1), (2, 3, 12, 11), (3, 13, 10, 1)]),
    ((75, 154, 203), [(11, 3, 2, 2), (12, 5, 1, 6)]),
    (GOLD, [(4, 3, 6, 1), (4, 5, 6, 1)]),
    (ORANGE, [(4, 8, 3, 2), (4, 11, 2, 2)]),
    (GOLD, [(7, 8, 2, 2)]),
    (CYAN, [(9, 8, 3, 2)]),
    (PINK, [(6, 11, 4, 2)]),
)

# Warm pixel spark for the Sunset name and GitHub repo add-ons.
SPARK_PIXELS = (
    (PINK, [(2, 7, 2, 2), (12, 7, 2, 2), (7, 2, 2, 1), (7, 13, 2, 1)]),
    (ORANGE, [(4, 7, 2, 2), (10, 7, 2, 2), (7, 3, 2, 2), (7, 11, 2, 2)]),
    (GOLD, [(6, 7, 4, 2), (7, 5, 2, 2), (7, 9, 2, 2)]),
)


def mix(a, b, t):
    t = max(0.0, min(1.0, t))
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))


def format_bytes(count):
    if count >= 1024 * 1024:
        return f"{count / (1024 * 1024):.1f} MB"
    if count >= 1024:
        return f"{count / 1024:.0f} KB"
    return f"{count} B"


class Fonts:
    FILES = {
        "title": "Outfit-ExtraBold.ttf",
        "heading": "Outfit-Bold.ttf",
        "body": "DMSans-Medium.ttf",
        "bold": "DMSans-Bold.ttf",
    }

    def __init__(self):
        self.cache = {}

    def get(self, role, size):
        key = (role, size)
        if key not in self.cache:
            path = FONT_DIR / self.FILES[role]
            if path.is_file():
                self.cache[key] = pygame.font.Font(str(path), size)
            else:
                self.cache[key] = pygame.font.SysFont(
                    "dejavusans", size, bold=role != "body"
                )
        return self.cache[key]


def draw_text(surface, text, font, color, x, y, align="left"):
    image = font.render(text, True, color)
    x = int(x)
    if align == "center":
        x -= image.get_width() // 2
    elif align == "right":
        x -= image.get_width()
    surface.blit(image, (x, int(y)))
    return image.get_width()


def fit_text(text, font, max_width):
    if font.size(text)[0] <= max_width:
        return text
    while text and font.size(text + "...")[0] > max_width:
        text = text[:-1]
    return text.rstrip() + "..."


def wrap_text(text, font, max_width):
    lines = []
    line = ""
    for word in text.split():
        test = (line + " " + word).strip()
        if font.size(test)[0] <= max_width or not line:
            line = test
        else:
            lines.append(line)
            line = word
    if line:
        lines.append(line)
    return lines


def draw_panel(surface, rect, border=BORDER, width=2, radius=20):
    """Night Sky glass panel: panel fill alpha F2 and lineStrong border."""
    layer = pygame.Surface(rect.size, pygame.SRCALPHA)
    pygame.draw.rect(layer, (*PANEL, 242), (0, 0, rect.w, rect.h), border_radius=radius)
    surface.blit(layer, rect.topleft)
    if width:
        pygame.draw.rect(surface, border, rect, width=width, border_radius=radius)


def draw_pixels(surface, pixels, x, y, scale):
    for color, cells in pixels:
        for cx, cy, cw, ch in cells:
            pygame.draw.rect(
                surface, color, (x + cx * scale, y + cy * scale, cw * scale, ch * scale)
            )


def draw_spark(surface, x, y, scale=2):
    draw_pixels(surface, SPARK_PIXELS, x, y, scale)


def draw_icon(surface, key, rect, scale=5):
    pygame.draw.rect(surface, NIGHT, rect, border_radius=16)
    pygame.draw.rect(surface, LINE, rect, width=2, border_radius=16)
    if key == "skydisc":
        pixels = SKYDISC_PIXELS
    elif key == "nightsky":
        pixels = NIGHTSKY_PIXELS
    elif key == "rgsx":
        pixels = RGSX_PIXELS
    else:
        pixels = SPARK_PIXELS
    ox = rect.x + (rect.w - 16 * scale) // 2
    oy = rect.y + (rect.h - 16 * scale) // 2
    draw_pixels(surface, pixels, ox, oy, scale)


_GRADIENTS = {}


def gradient_surface(width, height):
    """Warm selector gradient: gold -> orange -> pink (as in Night Sky menus)."""
    key = (width, height)
    surf = _GRADIENTS.get(key)
    if surf is None:
        surf = pygame.Surface((width, height), pygame.SRCALPHA)
        for x in range(width):
            t = x / max(1, width - 1)
            if t < 0.5:
                color = mix(GOLD, ORANGE, t / 0.5)
            else:
                color = mix(ORANGE, PINK, (t - 0.5) / 0.5)
            pygame.draw.line(surf, (*color, 255), (x, 0), (x, height - 1))
        _GRADIENTS[key] = surf
    return surf


def blit_gradient(surface, x, y, full_width, height, source_x, piece_width, radius):
    """Blit a rounded piece of the warm gradient."""
    grad = gradient_surface(full_width, height)
    piece = grad.subsurface(pygame.Rect(source_x, 0, piece_width, height)).copy()
    mask = pygame.Surface((piece_width, height), pygame.SRCALPHA)
    pygame.draw.rect(
        mask, (255, 255, 255, 255), (0, 0, piece_width, height),
        border_radius=min(radius, piece_width // 2),
    )
    piece.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    surface.blit(piece, (x + source_x, y))


def draw_gradient_button(surface, rect):
    blit_gradient(surface, rect.x, rect.y, rect.w, rect.h, 0, rect.w, 12)


def draw_progress(surface, rect, fraction, anim_time):
    x, y, w, h = rect
    radius = h // 2
    pygame.draw.rect(surface, PANEL2, rect, border_radius=radius)
    pygame.draw.rect(surface, BORDER, rect, width=2, border_radius=radius)
    if fraction is None:
        seg_w = int(w * 0.32)
        pos = int((anim_time * 0.55 % 1.0) * (w + seg_w)) - seg_w
        x0 = max(0, pos)
        x1 = min(w, pos + seg_w)
        if x1 <= x0:
            return
        piece_width = x1 - x0
    else:
        piece_width = int(max(0.0, min(1.0, fraction)) * w)
        x0 = 0
        if piece_width <= 0:
            return
    blit_gradient(surface, x, y, w, h, x0, piece_width, radius)


_BACKGROUND = None


def background():
    """The Night Sky pixel gradient (same image as the theme)."""
    global _BACKGROUND
    if _BACKGROUND is None:
        image = pygame.image.load(str(BACKGROUND_PATH))
        _BACKGROUND = pygame.transform.scale(image, (WIDTH, HEIGHT))
    return _BACKGROUND


class AddonsApp:
    def __init__(self, userdata, base_url, screen):
        if not pygame.font.get_init():
            pygame.font.init()
        self.userdata = Path(userdata)
        self.base_url = base_url
        self.screen = screen
        self.fonts = Fonts()
        catalog = core.load_catalog(self.userdata)
        self.groups = core.group_addons(catalog)
        self.addons = tuple(addon for _, items in self.groups for addon in items)
        self.selected = 0
        self.scroll = 0
        self.state = "main"
        self.quit = False
        self.busy_addon = None
        self.action = "install"
        self.confirm_addon = None
        self.stage = ""
        self.done_bytes = 0
        self.total_bytes = None
        self.anim_time = 0.0
        self.result_title = ""
        self.result_message = ""
        self.queue = queue.Queue()
        self.axis_y_armed = True
        self.installed = {}
        self.build_layout()
        self.refresh_installed()

    def build_layout(self):
        """Lay out category headers and cards in a vertical list."""
        self.addon_layout = []
        self.row_layout = []
        y = 0
        for category, addons in self.groups:
            self.row_layout.append(("header", y, category.upper()))
            y += HEADER_H + HEADER_GAP
            for addon in addons:
                rect = pygame.Rect(CARD_X, y, CARD_W, CARD_H)
                index = len(self.addon_layout)
                self.addon_layout.append((addon, rect))
                self.row_layout.append(("card", index, rect))
                y += CARD_H + CARD_GAP
            y += GROUP_GAP
        self.content_height = max(0, y - CARD_GAP - GROUP_GAP)
        self.max_scroll = max(0, self.content_height - VIEW_HEIGHT)
        self.scroll = max(0, min(self.max_scroll, self.scroll))

    def addon_rect(self, index):
        _, base = self.addon_layout[index]
        return base.move(0, VIEW_TOP - self.scroll)

    def button_rect(self, index):
        card = self.addon_rect(index)
        return pygame.Rect(card.right - 204, card.y + 80, 176, 48)

    def _top_rects(self, index, installed=None):
        card = self.addon_rect(index)
        if installed is None:
            installed = self.installed.get(self.addons[index].key, False)
        text = "INSTALLED" if installed else "NOT INSTALLED"
        badge_font = self.fonts.get("bold", 15)
        bw = badge_font.size(text)[0] + 24
        badge = pygame.Rect(card.right - 28 - bw, card.y + 24, bw, 30)
        remove_btn = None
        if installed and core.can_remove(self.addons[index]):
            remove_btn = pygame.Rect(badge.x - 12 - 112, badge.y - 1, 112, 32)
        return badge, remove_btn

    def remove_button_rect(self, index):
        return self._top_rects(index)[1]

    def ensure_visible(self):
        if not self.addon_layout:
            return
        rect = self.addon_rect(self.selected)
        if rect.top < VIEW_TOP + 2:
            self.scroll -= (VIEW_TOP + 2) - rect.top
        elif rect.bottom > VIEW_BOTTOM - 2:
            self.scroll += rect.bottom - (VIEW_BOTTOM - 2)
        self.scroll = max(0, min(self.max_scroll, self.scroll))

    def refresh_installed(self):
        self.installed = {
            addon.key: core.is_installed(addon, self.userdata) for addon in self.addons
        }

    def selected_addon(self):
        return self.addons[self.selected % len(self.addons)]

    def select(self, delta):
        if self.state == "main":
            self.selected = (self.selected + delta) % len(self.addons)
            self.ensure_visible()

    def activate(self):
        if self.state == "main":
            self.start_install(self.selected_addon())

    def request_remove(self, addon):
        if self.state != "main" or addon is None:
            return
        if not (self.installed.get(addon.key) and core.can_remove(addon)):
            return
        self.confirm_addon = addon
        self.state = "confirm"

    def cancel_remove(self):
        if self.state == "confirm":
            self.confirm_addon = None
            self.state = "main"

    def confirm_remove(self):
        if self.state != "confirm" or self.confirm_addon is None:
            return
        addon = self.confirm_addon
        self.confirm_addon = None
        self._start_job(addon, "remove")

    def start_install(self, addon):
        if self.state == "busy":
            return
        self._start_job(addon, "install")

    def _start_job(self, addon, action):
        self.busy_addon = addon
        self.action = action
        self.stage = "Starting..." if action == "install" else f"Removing {addon.name}..."
        self.done_bytes = 0
        self.total_bytes = None
        self.state = "busy"
        self.anim_time = 0.0

        def progress(stage, done, total):
            self.queue.put(("progress", stage, done, total))

        def job():
            try:
                if action == "remove":
                    core.remove_addon(addon, self.userdata)
                    message = (
                        f"{addon.name} and its loader service were removed. "
                        "Restart EmulationStation if the SkyDisc system still shows."
                    )
                    self.queue.put(("done", f"{addon.name} removed", message))
                else:
                    core.run_install(addon, self.userdata, self.base_url, progress)
                    self.queue.put(("done", addon.done_title, addon.done_message))
            except core.InstallError as exc:
                self.queue.put(("error", str(exc)))
            except Exception as exc:  # keep the UI alive on unexpected errors
                core.log_message(self.userdata, "Unexpected error:\n" + traceback.format_exc())
                self.queue.put(("error", f"Unexpected error: {type(exc).__name__}: {exc}"))

        threading.Thread(target=job, daemon=True).start()

    def close_dialog(self):
        if self.state in ("done", "error"):
            self.state = "main"
            self.busy_addon = None
            self.action = "install"

    def update(self, dt=1.0 / 60.0):
        self.anim_time += dt
        while True:
            try:
                item = self.queue.get_nowait()
            except queue.Empty:
                break
            if self.state != "busy":
                continue
            kind = item[0]
            if kind == "progress":
                _, self.stage, self.done_bytes, self.total_bytes = item
            elif kind == "done":
                _, self.result_title, self.result_message = item
                self.state = "done"
                self.refresh_installed()
            elif kind == "error":
                _, self.result_message = item
                self.result_title = "Remove failed" if self.action == "remove" else "Install failed"
                self.state = "error"
                core.log_message(self.userdata, "FAILED: " + self.result_message)

    def handle_event(self, event):
        if event.type == pygame.QUIT:
            self.quit = True
            return
        if self.state == "busy":
            return
        if self.state in ("done", "error"):
            if event.type == pygame.KEYDOWN and event.key in (
                pygame.K_ESCAPE, pygame.K_RETURN, pygame.K_KP_ENTER,
                pygame.K_SPACE, pygame.K_BACKSPACE,
            ):
                self.close_dialog()
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                self.close_dialog()
            elif event.type == pygame.JOYBUTTONDOWN and event.button in (0, 1, 6, 7):
                self.close_dialog()
            return
        if self.state == "confirm":
            if event.type == pygame.KEYDOWN:
                if event.key in (pygame.K_ESCAPE, pygame.K_BACKSPACE):
                    self.cancel_remove()
                elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE):
                    self.confirm_remove()
            elif event.type == pygame.JOYBUTTONDOWN:
                if event.button == 0:
                    self.confirm_remove()
                elif event.button in (1, 6, 7):
                    self.cancel_remove()
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                panel, _, remove_btn, cancel_btn = self.confirm_rects()
                if remove_btn.collidepoint(event.pos):
                    self.confirm_remove()
                elif cancel_btn.collidepoint(event.pos) or not panel.collidepoint(event.pos):
                    self.cancel_remove()
            return
        if event.type == pygame.KEYDOWN:
            if event.key in (pygame.K_UP, pygame.K_w):
                self.select(-1)
            elif event.key in (pygame.K_DOWN, pygame.K_s):
                self.select(1)
            elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE):
                self.activate()
            elif event.key == pygame.K_DELETE:
                self.request_remove(self.selected_addon())
            elif event.key in (pygame.K_ESCAPE, pygame.K_BACKSPACE):
                self.quit = True
        elif event.type == pygame.JOYHATMOTION:
            if event.hat == 0 and event.value[1] > 0:
                self.select(-1)
            elif event.hat == 0 and event.value[1] < 0:
                self.select(1)
        elif event.type == pygame.JOYAXISMOTION:
            if event.axis == 1:
                if abs(event.value) > 0.6 and self.axis_y_armed:
                    self.select(-1 if event.value < 0 else 1)
                    self.axis_y_armed = False
                elif abs(event.value) < 0.3:
                    self.axis_y_armed = True
        elif event.type == pygame.JOYBUTTONDOWN:
            if event.button == 0:
                self.activate()
            elif event.button == 2:
                self.request_remove(self.selected_addon())
            elif event.button in (1, 6, 7):
                self.quit = True
        elif event.type == pygame.MOUSEWHEEL:
            self.scroll = max(0, min(self.max_scroll, self.scroll - event.y * 72))
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if not (VIEW_TOP <= event.pos[1] <= VIEW_BOTTOM):
                return
            for index in range(len(self.addons)):
                if self.addon_rect(index).collidepoint(event.pos):
                    self.selected = index
                    if self.button_rect(index).collidepoint(event.pos):
                        self.start_install(self.addons[index])
                    else:
                        remove_btn = self.remove_button_rect(index)
                        if remove_btn is not None and remove_btn.collidepoint(event.pos):
                            self.request_remove(self.addons[index])
                    break

    def draw(self):
        self.screen.blit(background(), (0, 0))
        self.draw_main()
        if self.state == "busy":
            self.draw_busy()
        elif self.state == "confirm":
            self.draw_confirm()
        elif self.state in ("done", "error"):
            self.draw_result()

    def draw_main(self):
        screen = self.screen
        brand = self.fonts.get("bold", 16)
        draw_text(screen, "THE SKY SANCTUM", brand, CYAN, 72, 38)
        draw_text(screen, "BATOCERA 44  ·  PORTS", brand, MUTED, WIDTH - 72, 38, "right")
        draw_spark(screen, 72, 82, 2)
        draw_text(screen, "Sunset", self.fonts.get("title", 56), INK, 118, 62)
        draw_text(
            screen, "Download and install my add-ons for Batocera.",
            self.fonts.get("body", 24), SOFT, 72, 136,
        )
        screen.set_clip(pygame.Rect(0, VIEW_TOP, WIDTH, VIEW_HEIGHT))
        for kind, value, data in self.row_layout:
            if kind == "header":
                y = VIEW_TOP + value - self.scroll
                if VIEW_TOP - HEADER_H <= y <= VIEW_BOTTOM:
                    draw_text(
                        screen, data, self.fonts.get("bold", 15), MUTED,
                        CARD_X + 2, y + 2,
                    )
            else:
                index = value
                rect = data.move(0, VIEW_TOP - self.scroll)
                if rect.bottom >= VIEW_TOP and rect.top <= VIEW_BOTTOM:
                    addon = self.addons[index]
                    self.draw_card(index, addon, rect, self.installed.get(addon.key, False))
        screen.set_clip(None)
        self.draw_scroll_fade()
        addon = self.selected_addon()
        if self.installed.get(addon.key, False):
            controls = [("UP / DOWN", "CHOOSE"), ("ENTER / A", "UPDATE")]
            if core.can_remove(addon):
                controls.append(("DEL / X", "REMOVE"))
        else:
            controls = [("UP / DOWN", "CHOOSE"), ("ENTER / A", "INSTALL")]
        controls.append(("ESC / B", "QUIT"))
        self.draw_controls(controls, y=614)
        small = self.fonts.get("body", 16)
        draw_text(screen, "theskysanctum.com/batocera", small, MUTED, 72, 672)
        draw_text(screen, f"Sunset v{core.APP_VERSION}", small, MUTED, WIDTH - 72, 672, "right")

    def draw_scroll_fade(self):
        if self.max_scroll <= 0:
            return
        screen = self.screen
        fade_h = 22
        width = CARD_W + 12
        x = CARD_X - 6
        edges = []
        if self.scroll > 0:
            edges.append((VIEW_TOP, -1))
        if self.scroll < self.max_scroll:
            edges.append((VIEW_BOTTOM - fade_h, 1))
        for top, step in edges:
            for i in range(fade_h):
                t = i / (fade_h - 1)
                alpha = int(160 * (t if step > 0 else 1 - t))
                band = pygame.Surface((width, 1), pygame.SRCALPHA)
                band.fill((*NIGHT, alpha))
                screen.blit(band, (x, top + i))

    def draw_card(self, index, addon, card, installed):
        screen = self.screen
        selected = index == self.selected
        draw_panel(
            screen, card, GOLD if selected else BORDER, 3 if selected else 2, radius=20
        )
        icon_rect = pygame.Rect(card.x + 28, card.y + (CARD_H - ICON_SIZE) // 2, ICON_SIZE, ICON_SIZE)
        draw_icon(screen, "repo" if addon.kind == "github" else addon.key, icon_rect)
        x = card.x + 154
        badge_text = "INSTALLED" if installed else "NOT INSTALLED"
        badge_font = self.fonts.get("bold", 15)
        badge, remove_btn = self._top_rects(index, installed)
        top_left = remove_btn.x if remove_btn is not None else badge.x
        right_limit = top_left - 20 - x
        name_limit = min(card.w - 154 - 190, right_limit)
        tag_font = self.fonts.get("bold", 15)
        draw_text(
            screen, fit_text(addon.tag.upper(), tag_font, right_limit),
            tag_font, CYAN, x, card.y + 22,
        )
        name_font = self.fonts.get("heading", 34)
        draw_text(
            screen, fit_text(addon.name, name_font, name_limit),
            name_font, INK, x, card.y + 38,
        )
        desc_font = self.fonts.get("body", 20)
        lines = wrap_text(addon.description, desc_font, card.w - 154 - 250)
        if len(lines) > 2:
            lines = lines[:2]
            lines[1] = lines[1].rstrip(".") + "..."
        for line_index, line in enumerate(lines):
            draw_text(screen, line, desc_font, SOFT, x, card.y + 88 + line_index * 26)
        pygame.draw.rect(screen, PANEL2, badge, border_radius=15)
        pygame.draw.rect(
            screen, CYAN_DEEP if installed else BORDER, badge, width=2, border_radius=15
        )
        draw_text(
            screen, badge_text, badge_font, CYAN if installed else MUTED,
            badge.centerx, badge.y + 6, "center",
        )
        if remove_btn is not None:
            pygame.draw.rect(screen, PANEL2, remove_btn, border_radius=10)
            pygame.draw.rect(
                screen, PINK if selected else BORDER, remove_btn, width=2, border_radius=10
            )
            remove_font = self.fonts.get("bold", 16)
            draw_text(
                screen, "Remove", remove_font, PINK, remove_btn.centerx,
                remove_btn.centery - remove_font.get_height() // 2 - 1, "center",
            )
        btn = pygame.Rect(card.right - 204, card.y + 80, 176, 48)
        label = "Update" if installed else "Install"
        btn_font = self.fonts.get("bold", 21)
        if selected:
            draw_gradient_button(screen, btn)
            draw_text(
                screen, label, btn_font, NIGHT, btn.centerx,
                btn.centery - btn_font.get_height() // 2 - 1, "center",
            )
        else:
            pygame.draw.rect(screen, PANEL2, btn, border_radius=12)
            pygame.draw.rect(screen, BORDER, btn, width=2, border_radius=12)
            draw_text(
                screen, label, btn_font, SOFT, btn.centerx,
                btn.centery - btn_font.get_height() // 2 - 1, "center",
            )

    def draw_controls(self, items, y):
        chip_font = self.fonts.get("bold", 17)
        label_font = self.fonts.get("body", 18)
        gap_item, gap_chip, pad_x, chip_h = 34, 10, 10, 32
        widths = []
        total = 0
        for chip, label in items:
            cw = chip_font.size(chip)[0] + 2 * pad_x
            lw = label_font.size(label)[0]
            widths.append((cw, lw))
            total += cw + gap_chip + lw
        total += gap_item * (len(items) - 1)
        x = (WIDTH - total) // 2
        for (chip, label), (cw, lw) in zip(items, widths):
            chip_rect = pygame.Rect(x, y, cw, chip_h)
            pygame.draw.rect(self.screen, PANEL2, chip_rect, border_radius=7)
            pygame.draw.rect(self.screen, BORDER, chip_rect, width=2, border_radius=7)
            draw_text(self.screen, chip, chip_font, CYAN, chip_rect.centerx, chip_rect.y + 5, "center")
            draw_text(self.screen, label, label_font, SOFT, x + cw + gap_chip, y + 5)
            x += cw + gap_chip + lw + gap_item

    def dim(self):
        shade = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
        shade.fill((5, 7, 12, 184))
        self.screen.blit(shade, (0, 0))

    def draw_rule(self, panel, y):
        pygame.draw.line(self.screen, LINE, (panel.x + 40, y), (panel.right - 40, y), 1)

    def confirm_rects(self):
        addon = self.confirm_addon
        body_font = self.fonts.get("body", 22)
        message = (
            f"This removes {addon.name} from this Batocera: its loader service, "
            f"its EmulationStation system and its files. Your disc folders and "
            "builder output stay."
        )
        all_lines = wrap_text(message, body_font, 560)
        lines = all_lines[:4] or [""]
        panel_w = 640
        body_top = 104
        buttons_top = body_top + len(lines) * 30 + 14
        panel_h = buttons_top + 48 + 14 + 22 + 22
        panel = pygame.Rect(WIDTH // 2 - panel_w // 2, 0, panel_w, panel_h)
        panel.centery = HEIGHT // 2
        left = panel.centerx - (180 + 16 + 180) // 2
        remove_btn = pygame.Rect(left, panel.y + buttons_top, 180, 48)
        cancel_btn = pygame.Rect(left + 180 + 16, panel.y + buttons_top, 180, 48)
        return panel, lines, remove_btn, cancel_btn

    def draw_confirm(self):
        addon = self.confirm_addon
        if addon is None:
            return
        self.dim()
        panel, lines, remove_btn, cancel_btn = self.confirm_rects()
        draw_panel(self.screen, panel, radius=24)
        title_font = self.fonts.get("bold", 32)
        draw_text(
            self.screen,
            fit_text(f"Remove {addon.name}?".upper(), title_font, panel.w - 80),
            title_font, PINK, panel.x + 40, panel.y + 30,
        )
        self.draw_rule(panel, panel.y + 86)
        body_font = self.fonts.get("body", 22)
        y = panel.y + 104
        for line in lines:
            draw_text(self.screen, line, body_font, SOFT, panel.x + 40, y)
            y += 30
        btn_font = self.fonts.get("bold", 21)
        pygame.draw.rect(self.screen, PINK, remove_btn, border_radius=12)
        draw_text(
            self.screen, "Remove", btn_font, NIGHT, remove_btn.centerx,
            remove_btn.centery - btn_font.get_height() // 2 - 1, "center",
        )
        pygame.draw.rect(self.screen, PANEL2, cancel_btn, border_radius=12)
        pygame.draw.rect(self.screen, BORDER, cancel_btn, width=2, border_radius=12)
        draw_text(
            self.screen, "Cancel", btn_font, SOFT, cancel_btn.centerx,
            cancel_btn.centery - btn_font.get_height() // 2 - 1, "center",
        )
        draw_text(
            self.screen, "ENTER / A: REMOVE   ESC / B: CANCEL",
            self.fonts.get("bold", 16), CYAN, panel.centerx, cancel_btn.bottom + 14,
            "center",
        )

    def draw_busy(self):
        addon = self.busy_addon
        self.dim()
        panel = pygame.Rect(WIDTH // 2 - 320, 210, 640, 300)
        draw_panel(self.screen, panel, radius=24)
        title_font = self.fonts.get("bold", 32)
        verb = "Removing" if self.action == "remove" else "Installing"
        draw_text(
            self.screen, fit_text(f"{verb} {addon.name}".upper(), title_font, panel.w - 80),
            title_font, CYAN, panel.x + 40, panel.y + 30,
        )
        self.draw_rule(panel, panel.y + 86)
        stage_font = self.fonts.get("body", 22)
        draw_text(
            self.screen, fit_text(self.stage or "Starting...", stage_font, panel.w - 80),
            stage_font, SOFT, panel.x + 40, panel.y + 100,
        )
        bar = pygame.Rect(panel.x + 40, panel.y + 144, panel.w - 80, 22)
        fraction = None
        info = "Working..."
        if self.total_bytes:
            fraction = max(0.0, min(1.0, self.done_bytes / self.total_bytes))
            info = (
                f"{int(fraction * 100)}%  "
                f"({format_bytes(self.done_bytes)} of {format_bytes(self.total_bytes)})"
            )
        draw_progress(self.screen, bar, fraction, self.anim_time)
        draw_text(self.screen, info, self.fonts.get("bold", 18), CYAN, panel.x + 40, panel.y + 178)
        draw_text(
            self.screen, "Please wait. Do not close Batocera.",
            self.fonts.get("body", 17), MUTED, panel.x + 40, panel.y + 246,
        )

    def draw_result(self):
        self.dim()
        ok = self.state == "done"
        body_font = self.fonts.get("body", 22)
        all_lines = wrap_text(self.result_message, body_font, 600)
        lines = all_lines[:4]
        if len(all_lines) > 4:
            lines[-1] = lines[-1].rstrip(".") + "..."
        body_bottom = 132 + (len(lines) - 1) * 30
        rule_y = body_bottom + (34 if ok else 60)
        panel = pygame.Rect(WIDTH // 2 - 340, 0, 680, rule_y + 74)
        panel.centery = HEIGHT // 2
        draw_panel(self.screen, panel, radius=24)
        title_font = self.fonts.get("bold", 32)
        draw_text(
            self.screen, fit_text(self.result_title.upper(), title_font, panel.w - 80),
            title_font, CYAN if ok else PINK, panel.x + 40, panel.y + 30,
        )
        self.draw_rule(panel, panel.y + 86)
        y = panel.y + 104
        for line in lines:
            draw_text(self.screen, line, body_font, SOFT, panel.x + 40, y)
            y += 30
        if not ok:
            log_font = self.fonts.get("body", 16)
            draw_text(
                self.screen,
                fit_text(f"Log file: {core.log_path(self.userdata)}", log_font, panel.w - 80),
                log_font, MUTED, panel.x + 40, panel.y + body_bottom + 16,
            )
        self.draw_rule(panel, panel.y + rule_y)
        draw_text(
            self.screen, "ENTER / A OR ESC / B: CLOSE", self.fonts.get("bold", 17),
            CYAN, panel.centerx, panel.y + rule_y + 22, "center",
        )

    def run(self):
        clock = pygame.time.Clock()
        while not self.quit:
            for event in pygame.event.get():
                self.handle_event(event)
            self.update(clock.tick(60) / 1000.0)
            self.draw()
            pygame.display.flip()


def parse_args(argv):
    parser = argparse.ArgumentParser(description="Sunset - add-ons for Batocera")
    parser.add_argument(
        "--userdata", default=os.environ.get("SUNSET_USERDATA", core.DEFAULT_USERDATA)
    )
    parser.add_argument(
        "--base-url", default=os.environ.get("SUNSET_BASE_URL", core.SITE_URL)
    )
    parser.add_argument(
        "--windowed", action="store_true", help="start in a 1280x720 window"
    )
    parser.add_argument(
        "--add-repo", metavar="OWNER/REPO",
        help="add a GitHub repo to the catalog and exit",
    )
    parser.add_argument(
        "--category",
        help=f"category for --add-repo (default: {core.DEFAULT_CATEGORY})",
    )
    parser.add_argument(
        "--remove-repo", metavar="OWNER/REPO",
        help="remove a GitHub repo from the catalog and exit",
    )
    parser.add_argument(
        "--remove-addon", metavar="KEY",
        help="remove an installed add-on and exit (supported: skydisc)",
    )
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv if argv is not None else sys.argv[1:])
    if args.add_repo:
        try:
            addon = core.add_repo(args.userdata, args.add_repo, args.category)
        except core.InstallError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1
        print(f"Added {addon.target} to {addon.category}: {addon.name}")
        return 0
    if args.remove_repo:
        try:
            removed = core.remove_repo(args.userdata, args.remove_repo)
        except core.InstallError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1
        if not removed:
            print(f"{args.remove_repo} is not in the catalog.")
            return 1
        print(f"Removed {args.remove_repo} from the catalog.")
        return 0
    if args.remove_addon:
        try:
            addon = core.remove_addon(args.remove_addon, args.userdata)
        except core.InstallError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1
        print(f"Removed {addon.name}.")
        return 0
    pygame.init()
    pygame.display.set_caption(core.APP_NAME)
    try:
        if args.windowed:
            screen = pygame.display.set_mode((WIDTH, HEIGHT))
        else:
            try:
                screen = pygame.display.set_mode(
                    (WIDTH, HEIGHT), pygame.FULLSCREEN | pygame.SCALED
                )
            except pygame.error:
                screen = pygame.display.set_mode((WIDTH, HEIGHT), pygame.FULLSCREEN)
        core.log_message(
            args.userdata,
            f"{core.APP_NAME} {core.APP_VERSION} started (userdata={args.userdata})",
        )
        AddonsApp(args.userdata, args.base_url, screen).run()
    finally:
        pygame.quit()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
