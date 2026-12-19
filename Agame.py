"""
SILHOUETTE WAR: AIR & AA  —  2.5D Sharp Cel-Shaded Edition
A high-FPS, razor-sharp Pygame arcade combat game with 2.5D extruded buildings,
animated supply trains, warships, cityscapes, color-coded units, projected
aircraft shadows, level navigation map, Hangar/Shop, bombs, homing missiles,
and selectable display resolutions.

Controls
--------
Menu:           ENTER start, L level map, H hangar/shop, S settings, ESC quit
Mission select: 1 pilot campaign, 2 anti-air defense, 3 dogfight & strike, H shop, ESC back
Level map:      1-5 or LEFT/RIGHT select sector (or click), ENTER launch, H shop, ESC back
Hangar / Shop:  1-6 select plane (or click), ENTER buy/equip plane
                Q armor+, E cannon+, R bombs+, T missiles+ (or click), ESC back
Pilot / Strike: W/UP thrust, A/D or LEFT/RIGHT pitch, S/DOWN dive
                SPACE cannon (hold), B drop bomb, M fire homing missile, ESC menu
Anti-air:       Mouse aim, Left-click fire (hold), F call friendly air support, ESC menu
Level complete: ENTER next level, L level map, H hangar/shop, ESC menu
Game over:      ENTER retry, L level map, H hangar/shop, ESC menu
Settings:       [ / ] or LEFT / RIGHT resolution, G graphics, F fullscreen, +/- difficulty, ESC back
"""

from __future__ import annotations

import array
import json
import math
import os
import random
import time
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import pygame
try:
    from pygame import gfxdraw as _gfx
    HAS_GFXDRAW = True
except Exception:
    _gfx = None
    HAS_GFXDRAW = False

WIDTH, HEIGHT = 1280, 720
FPS = 60
SAVE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "save")
SAVE_FILE = os.path.join(SAVE_DIR, "savegame.json")
GROUND_BASE = HEIGHT - 150
GRAVITY = 0.12

# Selectable output resolutions (16:9 / widescreen presets)
RESOLUTIONS: List[Tuple[int, int]] = [
    (854, 480),    # 480p Fast
    (960, 540),    # 540p
    (1280, 720),   # 720p HD (Native 1:1 Sharp)
    (1366, 768),   # 768p Laptop
    (1600, 900),   # 900p HD+
    (1920, 1080),  # 1080p Full HD
    (2560, 1440),  # 1440p QHD
]
DEFAULT_RESOLUTION_IDX = 2  # 1280x720

# Anti-aliasing / Supersampling levels (controls BOTH sprite SSAA & world edge AA)
AA_LEVELS: List[int] = [1, 2, 4, 8]
AA_LABELS: Dict[int, str] = {1: "OFF", 2: "2X", 4: "4X", 8: "8X"}
AA_DESCS: Dict[int, str] = {
    1: "OFF (RAW)",
    2: "2X (AA EDGES)",
    4: "4X (SSAA)",
    8: "8X (ULTRA SSAA)",
}
DEFAULT_AA_IDX = 2  # 4X by default
CURRENT_AA_LEVEL = 4  # Synced dynamically whenever user changes AA setting

# Shared tactical palette (tuned for high contrast & crisp separation)
INK = (16, 20, 26)
OUTLINE = (12, 16, 22)
STEEL = (72, 84, 100)
STEEL_LIGHT = (162, 178, 198)
WHITE = (252, 253, 255)
OFF_WHITE = (224, 232, 240)
RED = (232, 62, 56)
RED_DARK = (146, 32, 34)
ORANGE = (255, 148, 38)
YELLOW = (255, 224, 96)
GREEN = (68, 214, 126)
GREEN_DARK = (32, 118, 68)
CYAN = (76, 216, 248)
OLIVE = (78, 96, 62)
OLIVE_LIGHT = (116, 138, 92)
BRICK = (152, 92, 76)
BRICK_DARK = (96, 54, 46)
CONCRETE = (132, 136, 142)
CONCRETE_DARK = (82, 86, 92)
GLASS_BLUE = (72, 108, 142)
GLASS_DARK = (42, 64, 88)
MUTED = (104, 120, 138)
PANEL_BG = (12, 16, 22, 226)
PANEL_BORDER = (88, 114, 142)


# ---------------------------------------------------------------------------
# Rotation Cache Helper (crisp edges, zero per-frame rotozoom stutter)
# ---------------------------------------------------------------------------

_ROT_CACHE: Dict[Tuple[int, int, bool, int], pygame.Surface] = {}
_ROT_CACHE_MAX = 3200
_HI_RES_SOURCES: Dict[int, pygame.Surface] = {}


def register_hires_source(sprite_1x: pygame.Surface, sprite_hi: pygame.Surface):
    """Link a 2x/4x crisp source sprite so rotation at 4X/8X AA is razor-sharp."""
    _HI_RES_SOURCES[id(sprite_1x)] = sprite_hi


def get_rotated_sprite(
    sprite: pygame.Surface,
    angle_rad: float,
    flip_y: bool = False,
    step_deg: int = 1,
) -> pygame.Surface:
    """Return a cached rotated sprite using the active AA level.
    - OFF (1x): raw unfiltered pygame.transform.rotate (crisp stair-steps)
    - 2X  (2x): filtered pygame.transform.rotozoom
    - 4X/8X   : rotate 2x high-res source then mip-chain downscale to 1x
    """
    aa_lvl = CURRENT_AA_LEVEL
    eff_step = 4 if aa_lvl == 1 else (2 if aa_lvl == 2 else step_deg)
    deg = -math.degrees(angle_rad)
    qdeg = int(round(deg / eff_step) * eff_step) % 360
    key = (id(sprite), qdeg, flip_y, aa_lvl)
    cached = _ROT_CACHE.get(key)
    if cached is not None:
        return cached
    if len(_ROT_CACHE) > _ROT_CACHE_MAX:
        _ROT_CACHE.clear()

    if qdeg == 0:
        res = pygame.transform.flip(sprite, False, True) if flip_y else sprite
    elif aa_lvl == 1:
        # OFF: pure nearest-neighbor rotate so user can clearly see raw aliasing
        src = pygame.transform.flip(sprite, False, True) if flip_y else sprite
        res = pygame.transform.rotate(src, qdeg)
    elif aa_lvl == 2:
        src = pygame.transform.flip(sprite, False, True) if flip_y else sprite
        res = pygame.transform.rotozoom(src, qdeg, 1.0)
    else:
        hi = _HI_RES_SOURCES.get(id(sprite))
        if hi is not None:
            src_hi = pygame.transform.flip(hi, False, True) if flip_y else hi
            ratio = sprite.get_width() / max(1, hi.get_width())
            rot_hi = pygame.transform.rotozoom(src_hi, qdeg, 1.0)
            tw = max(1, int(round(rot_hi.get_width() * ratio)))
            th = max(1, int(round(rot_hi.get_height() * ratio)))
            res = progressive_downscale(rot_hi, (tw, th))
        else:
            src = pygame.transform.flip(sprite, False, True) if flip_y else sprite
            up = pygame.transform.smoothscale(src, (src.get_width() * 2, src.get_height() * 2))
            rot_hi = pygame.transform.rotozoom(up, qdeg, 1.0)
            res = progressive_downscale(rot_hi, (max(1, rot_hi.get_width() // 2), max(1, rot_hi.get_height() // 2)))
    if pygame.display.get_surface() is not None:
        res = res.convert_alpha()
    _ROT_CACHE[key] = res
    return res


def make_alpha_surface(w: int, h: int) -> pygame.Surface:
    """Create a fast SRCALPHA surface, converted if display is active."""
    s = pygame.Surface((max(1, int(w)), max(1, int(h))), pygame.SRCALPHA)
    if pygame.display.get_surface() is not None:
        return s.convert_alpha()
    return s


def progressive_downscale(surf: pygame.Surface, target_size: Tuple[int, int]) -> pygame.Surface:
    """Multi-step mip-chain smoothscale for ultra-clean 4X / 8X anti-aliased edges."""
    tw, th = max(1, int(target_size[0])), max(1, int(target_size[1]))
    cur = surf
    while cur.get_width() > tw * 2 or cur.get_height() > th * 2:
        nw = max(tw, cur.get_width() // 2)
        nh = max(th, cur.get_height() // 2)
        cur = pygame.transform.smoothscale(cur, (nw, nh))
    if cur.get_size() != (tw, th):
        cur = pygame.transform.smoothscale(cur, (tw, th))
    if pygame.display.get_surface() is not None:
        return cur.convert_alpha()
    return cur


def _use_aa(aa: Optional[bool] = None) -> bool:
    return (CURRENT_AA_LEVEL >= 2) if aa is None else (aa and CURRENT_AA_LEVEL >= 2)


def aa_polygon(surf: pygame.Surface, color, pts, aa: Optional[bool] = None):
    """Draw a filled polygon with smooth anti-aliased edges when AA is ON."""
    if len(pts) < 3:
        return
    ipts = [(int(p[0]), int(p[1])) for p in pts]
    if _use_aa(aa) and HAS_GFXDRAW:
        try:
            _gfx.filled_polygon(surf, ipts, color)
            _gfx.aapolygon(surf, ipts, color)
            return
        except Exception:
            pass
    pygame.draw.polygon(surf, color, ipts)


def draw_sharp_poly(surf: pygame.Surface, fill, pts, outline=OUTLINE, width: int = 2, aa: Optional[bool] = None):
    """Crisp cel-shaded polygon with bold inked outline (respects active AA level)."""
    if len(pts) < 3:
        return
    ipts = [(int(p[0]), int(p[1])) for p in pts]
    if _use_aa(aa) and HAS_GFXDRAW:
        try:
            _gfx.filled_polygon(surf, ipts, fill)
            if outline is not None:
                if width >= 2:
                    pygame.draw.polygon(surf, outline, ipts, width)
                _gfx.aapolygon(surf, ipts, outline)
            else:
                _gfx.aapolygon(surf, ipts, fill)
            return
        except Exception:
            pass
    pygame.draw.polygon(surf, fill, ipts)
    if outline is not None:
        pygame.draw.polygon(surf, outline, ipts, max(1, width))


def aa_circle(surf: pygame.Surface, color, center: Tuple[int, int], radius: int, aa: Optional[bool] = None):
    """Draw a smooth anti-aliased filled circle when AA is ON."""
    r = max(1, int(radius))
    cx, cy = int(center[0]), int(center[1])
    if _use_aa(aa) and HAS_GFXDRAW:
        try:
            _gfx.filled_circle(surf, cx, cy, r, color)
            _gfx.aacircle(surf, cx, cy, r, color)
            return
        except Exception:
            pass
    pygame.draw.circle(surf, color, (cx, cy), r)


def draw_sharp_circle(surf: pygame.Surface, fill, center: Tuple[int, int], radius: int, outline=OUTLINE, width: int = 2, aa: Optional[bool] = None):
    """Crisp cel-shaded circle with sharp ink outline."""
    r = max(1, int(radius))
    cx, cy = int(center[0]), int(center[1])
    aa_circle(surf, fill, (cx, cy), r, aa)
    if outline is not None:
        if _use_aa(aa) and HAS_GFXDRAW:
            try:
                if width >= 2:
                    pygame.draw.circle(surf, outline, (cx, cy), r, width)
                _gfx.aacircle(surf, cx, cy, r, outline)
                return
            except Exception:
                pass
        pygame.draw.circle(surf, outline, (cx, cy), r, max(1, width))


def aa_ellipse(surf: pygame.Surface, color, rect, aa: Optional[bool] = None):
    """Draw a smooth anti-aliased filled ellipse when AA is ON."""
    rx = max(1, int(rect[2] // 2))
    ry = max(1, int(rect[3] // 2))
    cx = int(rect[0] + rx)
    cy = int(rect[1] + ry)
    if _use_aa(aa) and HAS_GFXDRAW:
        try:
            _gfx.filled_ellipse(surf, cx, cy, rx, ry, color)
            _gfx.aaellipse(surf, cx, cy, rx, ry, color)
            return
        except Exception:
            pass
    pygame.draw.ellipse(surf, color, rect)


def aa_lines(surf: pygame.Surface, color, pts, width: int = 2, aa: Optional[bool] = None):
    """Draw crisp anti-aliased polyline when AA is ON."""
    if len(pts) < 2:
        return
    if _use_aa(aa):
        pygame.draw.aalines(surf, color, False, pts)
        if width >= 2:
            pygame.draw.lines(surf, color, False, pts, max(1, width - 1))
    else:
        pygame.draw.lines(surf, color, False, pts, max(1, width))


def aa_line(surf: pygame.Surface, color, p1, p2, width: int = 1, aa: Optional[bool] = None):
    """Draw a crisp line respecting active AA level."""
    if _use_aa(aa):
        pygame.draw.aaline(surf, color, p1, p2)
        if width >= 2:
            pygame.draw.line(surf, color, p1, p2, max(1, width - 1))
    else:
        pygame.draw.line(surf, color, p1, p2, max(1, width))


# ---------------------------------------------------------------------------
# Game Definitions: Playable Aircraft & 50 Procedural Sectors
# ---------------------------------------------------------------------------

PLANE_SPECS: List[Dict] = [
    {
        "id": "sparrow",
        "name": "F-47 SPARROW",
        "role": "Balanced Fighter",
        "cost": 0,
        "hp": 100,
        "speed": 5.1,
        "turn": 0.052,
        "fire_cd": 10,
        "cannon_dmg": 25,
        "bombs": 4,
        "missiles": 2,
        "body": (54, 78, 106),
        "wing": (92, 128, 162),
        "accent": (244, 184, 64),
    },
    {
        "id": "ironclad",
        "name": "A-10 IRONCLAD",
        "role": "Ground Attacker",
        "cost": 450,
        "hp": 160,
        "speed": 4.5,
        "turn": 0.046,
        "fire_cd": 8,
        "cannon_dmg": 30,
        "bombs": 9,
        "missiles": 3,
        "body": (76, 98, 66),
        "wing": (112, 136, 94),
        "accent": (248, 136, 48),
    },
    {
        "id": "raptor",
        "name": "XF-22 RAPTOR",
        "role": "Stealth Interceptor",
        "cost": 900,
        "hp": 135,
        "speed": 6.3,
        "turn": 0.064,
        "fire_cd": 7,
        "cannon_dmg": 32,
        "bombs": 5,
        "missiles": 6,
        "body": (48, 58, 74),
        "wing": (88, 106, 130),
        "accent": (76, 216, 248),
    },
    {
        "id": "valkyrie",
        "name": "B-29 VALKYRIE",
        "role": "Heavy Bomber",
        "cost": 1400,
        "hp": 220,
        "speed": 4.8,
        "turn": 0.042,
        "fire_cd": 9,
        "cannon_dmg": 28,
        "bombs": 14,
        "missiles": 5,
        "body": (92, 90, 86),
        "wing": (138, 136, 128),
        "accent": (236, 72, 62),
    },
    {
        "id": "mustang",
        "name": "P-51 MUSTANG",
        "role": "Agile Dogfighter",
        "cost": 650,
        "hp": 115,
        "speed": 5.6,
        "turn": 0.072,
        "fire_cd": 6,
        "cannon_dmg": 27,
        "bombs": 3,
        "missiles": 2,
        "body": (152, 162, 172),
        "wing": (184, 194, 204),
        "accent": (224, 52, 48),
    },
    {
        "id": "phantom",
        "name": "SR-71 PHANTOM",
        "role": "Hypersonic Strike",
        "cost": 2100,
        "hp": 175,
        "speed": 7.6,
        "turn": 0.060,
        "fire_cd": 6,
        "cannon_dmg": 38,
        "bombs": 8,
        "missiles": 9,
        "body": (34, 40, 50),
        "wing": (60, 70, 84),
        "accent": (255, 172, 48),
    },
]

TOTAL_LEVELS = 50
LEVELS_PER_PAGE = 5

BIOME_PALETTES: List[Dict] = [
    {
        "biome": "Coastal Town",
        "biome_type": "town",
        "sky_top": (118, 162, 206),
        "sky_bottom": (228, 240, 250),
        "far_ridge": (140, 166, 192),
        "mid_ridge": (94, 118, 142),
        "ground_top": (62, 102, 58),
        "ground_body": (34, 44, 40),
        "tree_color": (38, 82, 50),
        "tree_hi": (66, 120, 74),
        "cloud": (248, 251, 255),
        "window_col": (255, 224, 140),
        "hud_title_color": INK,
        "rain": False,
        "night": False,
    },
    {
        "biome": "Ocean Fleet",
        "biome_type": "sea",
        "sky_top": (68, 140, 202),
        "sky_bottom": (198, 232, 250),
        "far_ridge": (108, 162, 202),
        "mid_ridge": (56, 112, 154),
        "ground_top": (36, 132, 186),
        "ground_body": (14, 58, 102),
        "tree_color": (215, 242, 252),
        "tree_hi": (250, 252, 255),
        "cloud": (248, 252, 255),
        "window_col": (255, 230, 145),
        "hud_title_color": INK,
        "rain": False,
        "night": False,
    },
    {
        "biome": "Sahara Dunes",
        "biome_type": "desert",
        "sky_top": (194, 128, 76),
        "sky_bottom": (252, 214, 150),
        "far_ridge": (212, 162, 108),
        "mid_ridge": (170, 118, 70),
        "ground_top": (218, 166, 94),
        "ground_body": (138, 90, 46),
        "tree_color": (64, 108, 54),
        "tree_hi": (102, 148, 78),
        "cloud": (254, 238, 204),
        "window_col": (255, 238, 168),
        "hud_title_color": INK,
        "rain": False,
        "night": False,
    },
    {
        "biome": "Alpine Peaks",
        "biome_type": "mountain",
        "sky_top": (78, 124, 178),
        "sky_bottom": (218, 234, 248),
        "far_ridge": (182, 202, 224),
        "mid_ridge": (108, 132, 156),
        "ground_top": (222, 234, 244),
        "ground_body": (52, 64, 78),
        "tree_color": (28, 62, 50),
        "tree_hi": (218, 232, 244),
        "cloud": (250, 253, 255),
        "window_col": (255, 220, 142),
        "hud_title_color": INK,
        "rain": False,
        "night": False,
    },
    {
        "biome": "Industrial Valley",
        "biome_type": "town",
        "sky_top": (118, 146, 174),
        "sky_bottom": (210, 224, 234),
        "far_ridge": (126, 146, 166),
        "mid_ridge": (84, 102, 120),
        "ground_top": (74, 84, 60),
        "ground_body": (40, 42, 46),
        "tree_color": (44, 70, 50),
        "tree_hi": (74, 104, 70),
        "cloud": (236, 242, 248),
        "window_col": (255, 204, 118),
        "hud_title_color": INK,
        "rain": False,
        "night": False,
    },
    {
        "biome": "Sunset Canyon",
        "biome_type": "desert",
        "sky_top": (124, 68, 72),
        "sky_bottom": (244, 180, 112),
        "far_ridge": (142, 92, 80),
        "mid_ridge": (92, 56, 54),
        "ground_top": (142, 88, 54),
        "ground_body": (62, 38, 30),
        "tree_color": (68, 66, 40),
        "tree_hi": (108, 94, 56),
        "cloud": (254, 214, 168),
        "window_col": (255, 234, 152),
        "hud_title_color": WHITE,
        "rain": False,
        "night": False,
    },
    {
        "biome": "Stormy Highlands",
        "biome_type": "mountain",
        "sky_top": (44, 58, 78),
        "sky_bottom": (128, 144, 164),
        "far_ridge": (68, 84, 102),
        "mid_ridge": (40, 50, 64),
        "ground_top": (46, 62, 66),
        "ground_body": (24, 28, 36),
        "tree_color": (26, 48, 46),
        "tree_hi": (46, 78, 70),
        "cloud": (136, 150, 166),
        "window_col": (132, 224, 250),
        "hud_title_color": WHITE,
        "rain": True,
        "night": False,
    },
    {
        "biome": "Night Outpost",
        "biome_type": "town",
        "sky_top": (12, 20, 38),
        "sky_bottom": (48, 66, 96),
        "far_ridge": (28, 38, 60),
        "mid_ridge": (18, 24, 40),
        "ground_top": (30, 42, 56),
        "ground_body": (14, 18, 26),
        "tree_color": (18, 36, 34),
        "tree_hi": (34, 64, 58),
        "cloud": (58, 74, 98),
        "window_col": (255, 216, 102),
        "hud_title_color": WHITE,
        "rain": True,
        "night": True,
    },
    {
        "biome": "Deep Timberland",
        "biome_type": "forest",
        "sky_top": (80, 128, 118),
        "sky_bottom": (190, 222, 202),
        "far_ridge": (68, 104, 88),
        "mid_ridge": (40, 68, 52),
        "ground_top": (48, 88, 44),
        "ground_body": (26, 40, 24),
        "tree_color": (24, 62, 34),
        "tree_hi": (54, 110, 58),
        "cloud": (232, 244, 236),
        "window_col": (255, 222, 132),
        "hud_title_color": INK,
        "rain": False,
        "night": False,
    },
    {
        "biome": "Volcanic Caldera",
        "biome_type": "volcano",
        "sky_top": (46, 18, 22),
        "sky_bottom": (188, 74, 34),
        "far_ridge": (74, 34, 32),
        "mid_ridge": (42, 22, 24),
        "ground_top": (64, 36, 32),
        "ground_body": (28, 16, 18),
        "tree_color": (48, 32, 28),
        "tree_hi": (255, 116, 36),
        "cloud": (118, 62, 56),
        "window_col": (255, 140, 48),
        "hud_title_color": WHITE,
        "rain": False,
        "night": False,
    },
    {
        "biome": "Arctic Ocean",
        "biome_type": "arctic",
        "sky_top": (20, 56, 104),
        "sky_bottom": (166, 224, 248),
        "far_ridge": (152, 206, 236),
        "mid_ridge": (96, 152, 192),
        "ground_top": (56, 162, 212),
        "ground_body": (14, 58, 104),
        "tree_color": (212, 244, 255),
        "tree_hi": (252, 255, 255),
        "cloud": (240, 250, 255),
        "window_col": (136, 242, 255),
        "hud_title_color": WHITE,
        "rain": False,
        "night": False,
    },
    {
        "biome": "Toxic Wasteland",
        "biome_type": "wasteland",
        "sky_top": (64, 78, 42),
        "sky_bottom": (176, 196, 108),
        "far_ridge": (92, 106, 62),
        "mid_ridge": (58, 68, 42),
        "ground_top": (114, 132, 58),
        "ground_body": (44, 48, 32),
        "tree_color": (54, 62, 34),
        "tree_hi": (148, 212, 68),
        "cloud": (152, 168, 114),
        "window_col": (172, 255, 76),
        "hud_title_color": INK,
        "rain": True,
        "night": False,
    },
    {
        "biome": "Neon Metropolis",
        "biome_type": "cyber",
        "sky_top": (16, 12, 42),
        "sky_bottom": (88, 36, 118),
        "far_ridge": (44, 24, 78),
        "mid_ridge": (24, 18, 48),
        "ground_top": (48, 36, 86),
        "ground_body": (14, 12, 26),
        "tree_color": (36, 196, 224),
        "tree_hi": (255, 72, 198),
        "cloud": (86, 48, 124),
        "window_col": (76, 248, 255),
        "hud_title_color": WHITE,
        "rain": True,
        "night": True,
    },
    {
        "biome": "Jade Jungle",
        "biome_type": "jungle",
        "sky_top": (32, 98, 92),
        "sky_bottom": (156, 224, 186),
        "far_ridge": (44, 112, 86),
        "mid_ridge": (24, 74, 52),
        "ground_top": (38, 112, 54),
        "ground_body": (18, 44, 26),
        "tree_color": (18, 84, 42),
        "tree_hi": (72, 168, 86),
        "cloud": (218, 246, 228),
        "window_col": (255, 228, 124),
        "hud_title_color": INK,
        "rain": True,
        "night": False,
    },
    {
        "biome": "Red Mesa Badlands",
        "biome_type": "badlands",
        "sky_top": (164, 74, 52),
        "sky_bottom": (246, 182, 124),
        "far_ridge": (168, 88, 62),
        "mid_ridge": (122, 56, 42),
        "ground_top": (196, 98, 64),
        "ground_body": (92, 42, 32),
        "tree_color": (72, 96, 52),
        "tree_hi": (232, 152, 96),
        "cloud": (252, 218, 184),
        "window_col": (255, 232, 146),
        "hud_title_color": WHITE,
        "rain": False,
        "night": False,
    },
]

SECTOR_PREFIXES = [
    "DAWN", "IRON", "AMBER", "STORM", "SHADOW", "FROST", "CRIMSON", "VALKYRIE",
    "THUNDER", "STEEL", "ASH", "COBALT", "NOVA", "EAGLE", "HORIZON", "OMEGA",
]
SECTOR_SUFFIXES = [
    "PATROL", "RIDGE", "VALLEY", "CROSSING", "CORRIDOR", "FRONT", "BASIN",
    "HIGHLANDS", "FRONTIER", "OUTPOST", "HARBOR", "PASS", "COMMAND", "BASTION",
]


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def generate_level_spec(level_num: int) -> Dict:
    """Deterministically auto-generate a balanced sector spec for levels 1..50."""
    rng = random.Random(level_num * 9173 + 42)
    if level_num == TOTAL_LEVELS:
        palette = dict(BIOME_PALETTES[7])
        palette.update({
            "name": "CITADEL ZERO",
            "biome": "Fortified Stronghold",
            "length": 24000,
            "turrets": 26,
            "patrols": 6,
            "fuel_depots": 9,
            "radars": 6,
            "trains": 3,
            "city_density": 1.0,
            "roughness": 11,
            "reward": 3500,
            "seed": level_num * 1009,
        })
        return palette

    palette = dict(BIOME_PALETTES[(level_num - 1) % len(BIOME_PALETTES)])
    tier = (level_num - 1) // 10
    prefix = SECTOR_PREFIXES[(level_num - 1) % len(SECTOR_PREFIXES)]
    suffix = SECTOR_SUFFIXES[(level_num * 3 + tier) % len(SECTOR_SUFFIXES)]
    length = int(clamp(10400 + (level_num - 1) * 240 + rng.randint(-200, 400), 10000, 22500))
    turrets = min(24, 5 + (level_num - 1) // 2 + (1 if tier >= 2 else 0))
    patrols = min(7, 1 + (level_num - 1) // 5)
    fuel_depots = min(8, 2 + (level_num - 1) // 6)
    radars = min(6, 1 + (level_num - 1) // 9)
    trains = 1 if level_num < 12 else (2 if level_num < 32 else 3)
    city_density = round(clamp(0.38 + (level_num / TOTAL_LEVELS) * 0.62, 0.35, 1.0), 2)
    roughness = int(clamp(5 + tier * 2 + rng.randint(0, 2), 5, 13))
    reward = 320 + (level_num - 1) * 55

    palette.update({
        "name": f"{prefix} {suffix}",
        "length": length,
        "turrets": turrets,
        "patrols": patrols,
        "fuel_depots": fuel_depots,
        "radars": radars,
        "trains": trains,
        "city_density": city_density,
        "roughness": roughness,
        "reward": reward,
        "seed": level_num * 1009,
    })
    return palette


AA_BIOMES: List[Dict] = [
    {
        "id": "snow",
        "name": "SNOWY MOUNTAIN",
        "platform": "ICY TRUCK",
        "desc": "White AA on an icy truck in the snowy peaks",
        "palette_idx": 3,
        "hud_label": "BASE",
    },
    {
        "id": "desert",
        "name": "DESERT TRAIN",
        "platform": "ARMORED TRAIN",
        "desc": "Survive while your moving supply train lasts",
        "palette_idx": 2,
        "hud_label": "TRAIN",
    },
    {
        "id": "sea",
        "name": "SEA WARSHIP",
        "platform": "NAVAL WARSHIP",
        "desc": "Defend the fleet until your warship sinks",
        "palette_idx": 1,
        "hud_label": "SHIP",
    },
    {
        "id": "city",
        "name": "CITY CONVOY",
        "platform": "AA GUN-TRUCK",
        "desc": "Mounted on a city truck until it lasts",
        "palette_idx": 0,
        "hud_label": "TRUCK",
    },
    {
        "id": "volcano",
        "name": "VOLCANIC RIDGE",
        "platform": "LAVA CRAWLER",
        "desc": "Hold the caldera ridge under ashfall",
        "palette_idx": 9,
        "hud_label": "CRAWLER",
    },
    {
        "id": "arctic",
        "name": "ARCTIC SEA",
        "platform": "ICEBREAKER SHIP",
        "desc": "Defend the polar icebreaker fleet",
        "palette_idx": 10,
        "hud_label": "SHIP",
    },
    {
        "id": "wasteland",
        "name": "TOXIC OUTPOST",
        "platform": "HEAVY TRUCK",
        "desc": "Guard the toxic flats in acid rain",
        "palette_idx": 11,
        "hud_label": "OUTPOST",
    },
    {
        "id": "cyber",
        "name": "NEON SKYPORT",
        "platform": "LASER TRUCK",
        "desc": "Protect the neon city skyline at night",
        "palette_idx": 12,
        "hud_label": "TRUCK",
    },
]

LEVEL_SPECS: List[Dict] = [generate_level_spec(i) for i in range(1, TOTAL_LEVELS + 1)]


def angle_delta(current: float, target: float) -> float:
    return (target - current + math.pi) % (2.0 * math.pi) - math.pi


def normalize_angle(angle: float) -> float:
    return (angle + math.pi) % (2.0 * math.pi) - math.pi


def predict_lead_angle(px: float, py: float, target, proj_speed: float, accuracy: float = 0.85) -> float:
    dx = target.x - px
    dy = (target.y if not hasattr(target, "center_y") else target.center_y) - py
    vx = getattr(target, "vx", 0.0) * accuracy
    vy = getattr(target, "vy", 0.0) * accuracy
    dist = math.hypot(dx, dy)
    t = clamp(dist / max(1.0, proj_speed), 0.0, 95.0)
    for _ in range(2):
        lx = dx + vx * t
        ly = dy + vy * t - 0.5 * (GRAVITY * 0.18) * (t * t)
        t = clamp(math.hypot(lx, ly) / max(1.0, proj_speed), 0.0, 95.0)
    aim_x = dx + vx * t
    aim_y = dy + vy * t - 0.5 * (GRAVITY * 0.18) * (t * t)
    return math.atan2(aim_y, aim_x)


def darken(color: Tuple[int, int, int], factor: float = 0.72) -> Tuple[int, int, int]:
    return (int(color[0] * factor), int(color[1] * factor), int(color[2] * factor))


def lighten(color: Tuple[int, int, int], factor: float = 1.24) -> Tuple[int, int, int]:
    return (
        min(255, int(color[0] * factor)),
        min(255, int(color[1] * factor)),
        min(255, int(color[2] * factor)),
    )


# ---------------------------------------------------------------------------
# Procedural Sound Effects Engine (zero external audio files needed)
# ---------------------------------------------------------------------------

class SoundBank:
    SAMPLE_RATE = 44100
    SOUNDS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sounds")
    NAMES = (
        "cannon", "aa_fire", "bomb_drop", "missile",
        "explosion", "splash", "flare", "hit",
        "click", "win", "alarm",
    )
    COOLDOWNS = {
        "cannon": 0.055,
        "aa_fire": 0.075,
        "bomb_drop": 0.14,
        "missile": 0.18,
        "explosion": 0.09,
        "splash": 0.10,
        "flare": 0.18,
        "hit": 0.045,
        "click": 0.04,
        "win": 0.40,
        "alarm": 0.45,
    }
    VOLUMES = {
        "cannon": 0.28,
        "aa_fire": 0.36,
        "bomb_drop": 0.32,
        "missile": 0.34,
        "explosion": 0.48,
        "splash": 0.40,
        "flare": 0.26,
        "hit": 0.22,
        "click": 0.20,
        "win": 0.36,
        "alarm": 0.28,
    }

    def __init__(self):
        self.sounds: Dict[str, List[pygame.mixer.Sound]] = {}
        self.custom_loaded: List[str] = []
        self._last_played: Dict[str, float] = {}
        self._rr_idx: Dict[str, int] = {}
        self.available = False
        try:
            if pygame.mixer.get_init():
                pygame.mixer.quit()
            pygame.mixer.init(frequency=self.SAMPLE_RATE, size=-16, channels=1, buffer=512)
            pygame.mixer.set_num_channels(20)
            self.available = True
            self._build_all()
            self._load_custom_files()
        except Exception:
            self.available = False

    def _load_custom_files(self):
        if not os.path.isdir(self.SOUNDS_DIR):
            return
        for name in self.NAMES:
            loaded = []
            for ext in (".wav", ".ogg", ".mp3"):
                p = os.path.join(self.SOUNDS_DIR, name + ext)
                if os.path.isfile(p):
                    try:
                        snd = pygame.mixer.Sound(p)
                        snd.set_volume(self.VOLUMES.get(name, 0.35))
                        loaded.append(snd)
                        break
                    except Exception:
                        pass
            if loaded:
                self.sounds[name] = loaded
                self.custom_loaded.append(name)

    def _to_sound(self, samples: List[float], vol: float = 0.5) -> pygame.mixer.Sound:
        peak = max((abs(s) for s in samples), default=1.0) or 1.0
        scale = min(1.0, 0.92 / peak) * vol * 32767.0
        pcm = array.array("h", (max(-32767, min(32767, int(s * scale))) for s in samples))
        return pygame.mixer.Sound(buffer=pcm.tobytes())

    def _highpass(self, samples: List[float], cutoff_hz: float) -> List[float]:
        rc = 1.0 / (2.0 * math.pi * max(40.0, cutoff_hz))
        dt = 1.0 / self.SAMPLE_RATE
        alpha = rc / (rc + dt)
        out = [0.0] * len(samples)
        prev_x = 0.0
        prev_y = 0.0
        for i, x in enumerate(samples):
            y = alpha * (prev_y + x - prev_x)
            out[i] = y
            prev_x = x
            prev_y = y
        return out

    def _lowpass(self, samples: List[float], cutoff_hz: float) -> List[float]:
        rc = 1.0 / (2.0 * math.pi * max(40.0, cutoff_hz))
        dt = 1.0 / self.SAMPLE_RATE
        alpha = dt / (rc + dt)
        y = 0.0
        out = [0.0] * len(samples)
        for i, x in enumerate(samples):
            y += alpha * (x - y)
            out[i] = y
        return out

    def _make_cannon(self, pitch_mult: float = 1.0) -> pygame.mixer.Sound:
        dur = 0.068
        n = int(self.SAMPLE_RATE * dur)
        raw_n = [random.uniform(-1.0, 1.0) for _ in range(n)]
        crack = self._highpass(raw_n, 1600.0 * pitch_mult)
        body_n = self._lowpass(raw_n, 680.0 * pitch_mult)
        out = []
        phase = 0.0
        for i in range(n):
            t = i / n
            env_crack = math.exp(-t * 28.0)
            env_body = math.exp(-t * 14.0)
            freq = (240.0 * pitch_mult) * math.exp(-t * 11.0) + 65.0
            phase += 2.0 * math.pi * freq / self.SAMPLE_RATE
            out.append(crack[i] * env_crack * 0.85 + body_n[i] * env_body * 0.55 + math.sin(phase) * env_body * 0.35)
        return self._to_sound(out, vol=self.VOLUMES["cannon"])

    def _make_aa_fire(self, pitch_mult: float = 1.0) -> pygame.mixer.Sound:
        dur = 0.14
        n = int(self.SAMPLE_RATE * dur)
        raw_n = [random.uniform(-1.0, 1.0) for _ in range(n)]
        bark = self._highpass(self._lowpass(raw_n, 2400.0), 420.0)
        out = []
        phase = 0.0
        for i in range(n):
            t = i / n
            env_b = math.exp(-t * 16.0)
            env_t = math.exp(-t * 9.5)
            freq = (160.0 * pitch_mult) * math.exp(-t * 8.0) + 42.0
            phase += 2.0 * math.pi * freq / self.SAMPLE_RATE
            out.append(bark[i] * env_b * 0.90 + math.sin(phase) * env_t * 0.55)
        return self._to_sound(out, vol=self.VOLUMES["aa_fire"])

    def _make_explosion(self, pitch_mult: float = 1.0) -> pygame.mixer.Sound:
        dur = 0.58
        n = int(self.SAMPLE_RATE * dur)
        raw_n = [random.uniform(-1.0, 1.0) for _ in range(n)]
        snap = self._highpass(raw_n, 1400.0)
        mid = self._lowpass(raw_n, 920.0 * pitch_mult)
        out = []
        phase = 0.0
        crackle = 0.0
        for i in range(n):
            t = i / n
            env_snap = math.exp(-t * 24.0)
            env_body = math.exp(-t * 4.8)
            env_sub = math.exp(-t * 6.0)
            if random.random() < 0.012 * (1.0 - t):
                crackle = random.uniform(-1.0, 1.0) * 0.9
            crackle *= 0.86
            freq = (115.0 * pitch_mult) * math.exp(-t * 9.0) + 34.0
            phase += 2.0 * math.pi * freq / self.SAMPLE_RATE
            out.append(
                snap[i] * env_snap * 0.75
                + mid[i] * env_body * 0.75
                + math.sin(phase) * env_sub * 0.55
                + crackle * env_body * 0.45
            )
        return self._to_sound(out, vol=self.VOLUMES["explosion"])

    def _make_splash(self) -> pygame.mixer.Sound:
        dur = 0.42
        n = int(self.SAMPLE_RATE * dur)
        raw_n = [random.uniform(-1.0, 1.0) for _ in range(n)]
        spray = self._highpass(self._lowpass(raw_n, 3400.0), 750.0)
        plunge = self._lowpass(raw_n, 480.0)
        out = []
        for i in range(n):
            t = i / n
            env_s = math.sin(min(1.0, t * 7.0) * math.pi * 0.5) * math.exp(-t * 4.0)
            env_p = math.exp(-t * 7.5)
            out.append(spray[i] * env_s * 0.85 + plunge[i] * env_p * 0.55)
        return self._to_sound(out, vol=self.VOLUMES["splash"])

    def _make_missile(self) -> pygame.mixer.Sound:
        dur = 0.34
        n = int(self.SAMPLE_RATE * dur)
        raw_n = [random.uniform(-1.0, 1.0) for _ in range(n)]
        hiss = self._highpass(self._lowpass(raw_n, 3600.0), 900.0)
        out = []
        for i in range(n):
            t = i / n
            env = math.sin(min(1.0, t * 9.0) * math.pi * 0.5) * math.exp(-t * 3.2)
            out.append(hiss[i] * env)
        return self._to_sound(out, vol=self.VOLUMES["missile"])

    def _make_bomb_drop(self) -> pygame.mixer.Sound:
        dur = 0.28
        n = int(self.SAMPLE_RATE * dur)
        raw_n = [random.uniform(-1.0, 1.0) for _ in range(n)]
        air = self._highpass(self._lowpass(raw_n, 1600.0), 400.0)
        out = []
        phase = 0.0
        for i in range(n):
            t = i / n
            clunk = math.sin(2.0 * math.pi * 145.0 * (i / self.SAMPLE_RATE)) * math.exp(-t * 32.0) * 0.7
            freq = 360.0 * (0.52 ** t)
            phase += 2.0 * math.pi * freq / self.SAMPLE_RATE
            whistle = math.sin(phase) * math.sin(math.pi * t) * 0.16
            out.append(clunk + whistle + air[i] * math.sin(math.pi * t) * 0.28)
        return self._to_sound(out, vol=self.VOLUMES["bomb_drop"])

    def _make_hit(self, pitch_mult: float = 1.0) -> pygame.mixer.Sound:
        dur = 0.042
        n = int(self.SAMPLE_RATE * dur)
        out = []
        for i in range(n):
            t = i / n
            env = math.exp(-t * 28.0)
            s = math.sin(2.0 * math.pi * (820.0 * pitch_mult) * (i / self.SAMPLE_RATE)) * 0.45
            s += math.sin(2.0 * math.pi * (1410.0 * pitch_mult) * (i / self.SAMPLE_RATE)) * 0.25
            s += random.uniform(-1.0, 1.0) * 0.35
            out.append(s * env)
        return self._to_sound(out, vol=self.VOLUMES["hit"])

    def _make_flare(self) -> pygame.mixer.Sound:
        dur = 0.14
        n = int(self.SAMPLE_RATE * dur)
        raw_n = [random.uniform(-1.0, 1.0) for _ in range(n)]
        pop = self._highpass(raw_n, 1800.0)
        return self._to_sound([pop[i] * math.exp(-(i / n) * 11.0) for i in range(n)], vol=self.VOLUMES["flare"])

    def _make_click(self) -> pygame.mixer.Sound:
        dur = 0.022
        n = int(self.SAMPLE_RATE * dur)
        out = [math.sin(2.0 * math.pi * 640.0 * (i / self.SAMPLE_RATE)) * math.exp(-(i / n) * 26.0) for i in range(n)]
        return self._to_sound(out, vol=self.VOLUMES["click"])

    def _make_win(self) -> pygame.mixer.Sound:
        dur = 0.42
        n = int(self.SAMPLE_RATE * dur)
        out = [0.0] * n
        for idx, f in enumerate((523.25, 659.25, 783.99)):
            start = int(idx * self.SAMPLE_RATE * 0.055)
            for i in range(start, n):
                t = (i - start) / max(1, n - start)
                env = min(1.0, (i - start) / 180.0) * math.exp(-t * 5.2)
                out[i] += math.sin(2.0 * math.pi * f * (i / self.SAMPLE_RATE)) * env * 0.45
        return self._to_sound(out, vol=self.VOLUMES["win"])

    def _make_alarm(self) -> pygame.mixer.Sound:
        dur = 0.24
        n = int(self.SAMPLE_RATE * dur)
        out = []
        for i in range(n):
            t = i / n
            gate = 1.0 if (t < 0.36 or (0.52 < t < 0.88)) else 0.0
            out.append(math.sin(2.0 * math.pi * 880.0 * (i / self.SAMPLE_RATE)) * gate * 0.45)
        return self._to_sound(out, vol=self.VOLUMES["alarm"])

    def _build_all(self):
        self.sounds["cannon"] = [self._make_cannon(p) for p in (0.94, 1.0, 1.07)]
        self.sounds["aa_fire"] = [self._make_aa_fire(p) for p in (0.93, 1.0, 1.08)]
        self.sounds["explosion"] = [self._make_explosion(p) for p in (0.88, 1.0, 1.12)]
        self.sounds["hit"] = [self._make_hit(p) for p in (0.92, 1.0, 1.10)]
        self.sounds["bomb_drop"] = [self._make_bomb_drop()]
        self.sounds["missile"] = [self._make_missile()]
        self.sounds["splash"] = [self._make_splash()]
        self.sounds["flare"] = [self._make_flare()]
        self.sounds["click"] = [self._make_click()]
        self.sounds["win"] = [self._make_win()]
        self.sounds["alarm"] = [self._make_alarm()]

    def play(self, name: str, enabled: bool = True):
        if not self.available or not enabled:
            return
        pool = self.sounds.get(name)
        if not pool:
            return
        now = time.perf_counter()
        cd = self.COOLDOWNS.get(name, 0.05)
        if now - self._last_played.get(name, 0.0) < cd:
            return
        self._last_played[name] = now
        idx = self._rr_idx.get(name, 0) % len(pool)
        self._rr_idx[name] = idx + 1
        try:
            pool[idx].play()
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Sharp Tactical 2.5D Sprites (crisp ink outlines, panel lines, glass glints)
# ---------------------------------------------------------------------------

class Art:
    """Multi-level (OFF/2X/4X/8X) razor-sharp cel-shaded graphic-novel procedural sprites."""
    aa_level: int = 4

    @classmethod
    def _supersample(cls, size: Tuple[int, int], draw_fn, register_rot: bool = False) -> pygame.Surface:
        SS = max(1, int(cls.aa_level))
        hi = pygame.Surface((size[0] * SS, size[1] * SS), pygame.SRCALPHA)
        draw_fn(hi, SS)
        if SS == 1:
            out = hi.convert_alpha() if pygame.display.get_surface() is not None else hi
            return out
        out = progressive_downscale(hi, size)
        if register_rot:
            # Keep a crisp 2x master for jag-free high-AA rotation
            rot_src = progressive_downscale(hi, (size[0] * 2, size[1] * 2)) if SS > 2 else hi
            register_hires_source(out, rot_src)
        return out

    @staticmethod
    def _poly(surf, fill, pts, ss, outline=None, width=2):
        spts = [(int(x * ss), int(y * ss)) for x, y in pts]
        pygame.draw.polygon(surf, fill, spts)
        edge_col = outline if outline is not None else OUTLINE
        if edge_col:
            stroke = max(1, int(round(width * ss * 0.72)))
            pygame.draw.polygon(surf, edge_col, spts, stroke)

    @classmethod
    def make_cloud(cls, width: int, color: Tuple[int, int, int]) -> pygame.Surface:
        h = max(24, int(width * 0.42))
        w = max(48, int(width))
        shadow = darken(color, 0.84)
        hi = lighten(color, 1.07)

        def draw_it(surf, ss):
            W, H = w * ss, h * ss
            base_y = int(H * 0.62)
            # Sharp stylized cel-shaded comic/graphic-novel cloud silhouette
            pts = [
                (0.05 * W, 0.80 * H), (0.08 * W, 0.56 * H), (0.20 * W, 0.48 * H),
                (0.28 * W, 0.22 * H), (0.48 * W, 0.18 * H), (0.56 * W, 0.10 * H),
                (0.72 * W, 0.16 * H), (0.78 * W, 0.38 * H), (0.91 * W, 0.48 * H),
                (0.95 * W, 0.80 * H),
            ]
            ipts = [(int(px), int(py)) for px, py in pts]
            pygame.draw.polygon(surf, (*color, 250), ipts)
            # Crisp underside hard shadow band
            shad_pts = [(int(0.05 * W), int(0.80 * H)), (int(0.07 * W), int(0.66 * H)), (int(0.93 * W), int(0.66 * H)), (int(0.95 * W), int(0.80 * H))]
            pygame.draw.polygon(surf, (*shadow, 235), shad_pts)
            # Crisp top highlight bevel
            hi_pts = [(int(0.28 * W), int(0.24 * H)), (int(0.48 * W), int(0.20 * H)), (int(0.56 * W), int(0.12 * H)), (int(0.70 * W), int(0.18 * H)), (int(0.68 * W), int(0.28 * H)), (int(0.32 * W), int(0.32 * H))]
            pygame.draw.polygon(surf, (*hi, 255), hi_pts)
            # Razor-sharp ink outline
            edge = darken(color, 0.48)
            pygame.draw.polygon(surf, (*edge, 220), ipts, max(1, int(ss * 1.1)))

        return cls._supersample((w, h), draw_it)

    @classmethod
    def make_sun_disc(cls, btype: str, is_night: bool, sky_top: Tuple[int, int, int]) -> pygame.Surface:
        size = 180
        def draw_it(surf, ss):
            c = (size * ss) // 2
            if is_night:
                # Soft glowing moon aura
                for r, a in ((76, 16), (60, 28), (46, 46)):
                    pygame.draw.circle(surf, (190, 216, 255, a), (c, c), r * ss)
                pygame.draw.circle(surf, (236, 244, 255, 255), (c, c), 30 * ss)
                pygame.draw.circle(surf, (*sky_top, 255), (c + 12 * ss, c - 6 * ss), 25 * ss)
            else:
                halo = (255, 194, 112) if btype == "desert" else (255, 232, 174)
                for r, a in ((86, 14), (70, 24), (56, 42), (44, 72)):
                    pygame.draw.circle(surf, (*halo, a), (c, c), r * ss)
                pygame.draw.circle(surf, (*halo, 220), (c, c), 34 * ss)
                pygame.draw.circle(surf, (255, 250, 232, 255), (c, c), 27 * ss)
        return cls._supersample((size, size), draw_it)

    @classmethod
    def make_tree(cls, btype: str, tree_col, tree_hi) -> pygame.Surface:
        if btype in ("desert", "badlands"):
            def draw_cactus(surf, ss):
                pygame.draw.rect(surf, tree_col, (12*ss, 8*ss, 6*ss, 32*ss), border_radius=3*ss)
                pygame.draw.rect(surf, tree_hi, (12*ss, 8*ss, 3*ss, 30*ss), border_radius=2*ss)
                pygame.draw.rect(surf, tree_col, (4*ss, 16*ss, 9*ss, 5*ss), border_radius=2*ss)
                pygame.draw.rect(surf, tree_col, (4*ss, 10*ss, 4*ss, 11*ss), border_radius=2*ss)
                pygame.draw.rect(surf, tree_col, (17*ss, 20*ss, 8*ss, 5*ss), border_radius=2*ss)
                pygame.draw.rect(surf, tree_col, (21*ss, 13*ss, 4*ss, 12*ss), border_radius=2*ss)
            return cls._supersample((30, 42), draw_cactus)

        dark_t = darken(tree_col, 0.72)
        def draw_pine(surf, ss):
            pygame.draw.rect(surf, (74, 52, 36), (17*ss, 38*ss, 6*ss, 14*ss))
            tiers = [
                (20, 4, 34, 24),
                (20, 14, 37, 34),
                (20, 24, 39, 44),
            ]
            for cx, top_y, bot_w, bot_y in tiers:
                hw = bot_w // 2
                # Right shaded side
                pygame.draw.polygon(surf, dark_t, [(cx*ss, top_y*ss), ((cx+hw)*ss, bot_y*ss), (cx*ss, bot_y*ss)])
                # Left sunlit side
                pygame.draw.polygon(surf, tree_col, [(cx*ss, top_y*ss), (cx*ss, bot_y*ss), ((cx-hw)*ss, bot_y*ss)])
                if btype == "mountain":
                    pygame.draw.polygon(surf, tree_hi, [(cx*ss, top_y*ss), ((cx+hw//2)*ss, (top_y+9)*ss), ((cx-hw//2)*ss, (top_y+9)*ss)])
                else:
                    pygame.draw.polygon(surf, tree_hi, [(cx*ss, top_y*ss), ((cx-2)*ss, (top_y+12)*ss), ((cx-hw+2)*ss, (bot_y-2)*ss)])
        if btype == "volcano":
            def draw_dead_volc(surf, ss):
                pygame.draw.polygon(surf, (44, 30, 28), [(16*ss, 52*ss), (18*ss, 16*ss), (22*ss, 16*ss), (24*ss, 52*ss)])
                pygame.draw.line(surf, (38, 26, 26), (19*ss, 28*ss), (8*ss, 14*ss), 3*ss)
                pygame.draw.line(surf, (38, 26, 26), (21*ss, 24*ss), (32*ss, 12*ss), 3*ss)
                pygame.draw.circle(surf, tree_hi, (20*ss, 48*ss), 6*ss)
                pygame.draw.polygon(surf, OUTLINE, [(16*ss, 52*ss), (18*ss, 16*ss), (22*ss, 16*ss), (24*ss, 52*ss)], max(1, ss))
            return cls._supersample((40, 54), draw_dead_volc)
        if btype == "cyber":
            def draw_neon_pylon(surf, ss):
                pygame.draw.rect(surf, (24, 20, 42), (16*ss, 12*ss, 8*ss, 40*ss))
                pygame.draw.rect(surf, tree_col, (12*ss, 14*ss, 16*ss, 4*ss))
                pygame.draw.rect(surf, tree_hi, (10*ss, 26*ss, 20*ss, 4*ss))
                pygame.draw.circle(surf, tree_hi, (20*ss, 10*ss), 5*ss)
                pygame.draw.rect(surf, OUTLINE, (16*ss, 12*ss, 8*ss, 40*ss), max(1, ss))
            return cls._supersample((40, 54), draw_neon_pylon)
        return cls._supersample((40, 52), draw_pine)

    @classmethod
    def make_glow(cls, radius: int, color: Tuple[int, int, int]) -> pygame.Surface:
        d = radius * 2
        def draw_it(surf, ss):
            c = radius * ss
            steps = 10
            for i in range(steps, 0, -1):
                r = int((radius * i / steps) * ss)
                t = 1.0 - (i / steps)
                a = int(165 * (t ** 1.35))
                pygame.draw.circle(surf, (*color, a), (c, c), r)
        return cls._supersample((d, d), draw_it)

    @staticmethod
    def plane(
        model_id: str = "sparrow",
        body=(54, 78, 106),
        wing=(92, 128, 162),
        accent=(244, 184, 64),
        is_enemy: bool = False,
    ) -> pygame.Surface:
        hi = lighten(body, 1.38)
        lo = darken(body, 0.58)
        canopy = (255, 106, 86) if is_enemy else (112, 232, 255)
        canopy_glint = (255, 210, 195) if is_enemy else (225, 250, 255)

        if model_id == "ironclad":
            def draw_it(surf, ss):
                Art._poly(surf, darken(wing, 0.72), [(32, 13), (54, 13), (46, 5), (28, 5)], ss)
                Art._poly(surf, body, [(6, 14), (24, 12), (66, 12), (76, 17), (64, 23), (16, 23), (6, 20)], ss)
                pygame.draw.polygon(surf, hi, [(18*ss, 12*ss), (64*ss, 12*ss), (68*ss, 15*ss), (18*ss, 15*ss)])
                pygame.draw.polygon(surf, lo, [(14*ss, 20*ss), (66*ss, 20*ss), (62*ss, 23*ss), (16*ss, 23*ss)])
                pygame.draw.line(surf, darken(body, 0.45), (34*ss, 13*ss), (34*ss, 22*ss), ss)
                pygame.draw.line(surf, darken(body, 0.45), (50*ss, 13*ss), (50*ss, 22*ss), ss)
                Art._poly(surf, canopy, [(44, 11), (58, 12), (61, 16), (41, 16)], ss)
                pygame.draw.line(surf, canopy_glint, (46*ss, 13*ss), (55*ss, 13*ss), ss)
                Art._poly(surf, body, [(5, 15), (19, 13), (10, 2), (3, 3)], ss)
                pygame.draw.line(surf, accent, (6*ss, 14*ss), (10*ss, 4*ss), 2*ss)
                Art._poly(surf, wing, [(26, 17), (56, 17), (50, 32), (25, 32)], ss)
                pygame.draw.line(surf, accent, (27*ss, 29*ss), (49*ss, 29*ss), 2*ss)
                pygame.draw.rect(surf, STEEL, (12*ss, 6*ss, 16*ss, 7*ss), border_radius=2*ss)
                pygame.draw.rect(surf, OUTLINE, (12*ss, 6*ss, 16*ss, 7*ss), ss, border_radius=2*ss)
                pygame.draw.line(surf, STEEL_LIGHT, (74*ss, 19*ss), (85*ss, 19*ss), 2*ss)
                pygame.draw.circle(surf, ORANGE, (5*ss, 17*ss), 2*ss)
            return Art._supersample((88, 36), draw_it, register_rot=True)

        if model_id == "raptor":
            def draw_it(surf, ss):
                Art._poly(surf, darken(wing, 0.70), [(28, 12), (48, 12), (34, 4), (22, 5)], ss)
                Art._poly(surf, body, [(4, 15), (26, 11), (56, 11), (82, 15), (58, 19), (18, 20), (4, 17)], ss)
                pygame.draw.polygon(surf, hi, [(24*ss, 11*ss), (56*ss, 11*ss), (74*ss, 14*ss), (22*ss, 14*ss)])
                pygame.draw.polygon(surf, lo, [(18*ss, 17*ss), (62*ss, 17*ss), (56*ss, 19*ss), (18*ss, 20*ss)])
                Art._poly(surf, canopy, [(46, 10), (60, 11), (63, 15), (43, 15)], ss)
                pygame.draw.line(surf, canopy_glint, (48*ss, 12*ss), (58*ss, 12*ss), ss)
                Art._poly(surf, body, [(4, 15), (21, 12), (10, 2), (3, 4)], ss)
                Art._poly(surf, wing, [(20, 16), (54, 15), (34, 27), (18, 26)], ss)
                pygame.draw.line(surf, accent, (22*ss, 23*ss), (39*ss, 23*ss), 2*ss)
                pygame.draw.line(surf, hi, (34*ss, 12*ss), (30*ss, 19*ss), ss)
                pygame.draw.circle(surf, ORANGE, (4*ss, 16*ss), 3*ss)
                pygame.draw.circle(surf, YELLOW, (4*ss, 16*ss), 2*ss)
            return Art._supersample((86, 30), draw_it, register_rot=True)

        if model_id == "valkyrie":
            def draw_it(surf, ss):
                Art._poly(surf, darken(wing, 0.72), [(36, 14), (62, 14), (50, 4), (38, 4)], ss)
                Art._poly(surf, body, [(4, 17), (20, 12), (76, 12), (94, 18), (78, 25), (18, 25), (4, 21)], ss)
                pygame.draw.polygon(surf, hi, [(20*ss, 12*ss), (76*ss, 12*ss), (85*ss, 16*ss), (18*ss, 16*ss)])
                pygame.draw.polygon(surf, lo, [(14*ss, 21*ss), (80*ss, 21*ss), (76*ss, 25*ss), (18*ss, 25*ss)])
                pygame.draw.line(surf, darken(body, 0.45), (38*ss, 12*ss), (38*ss, 24*ss), ss)
                pygame.draw.line(surf, darken(body, 0.45), (58*ss, 12*ss), (58*ss, 24*ss), ss)
                Art._poly(surf, canopy, [(64, 12), (79, 13), (84, 18), (60, 18)], ss)
                pygame.draw.line(surf, canopy_glint, (66*ss, 14*ss), (78*ss, 14*ss), ss)
                Art._poly(surf, body, [(4, 18), (26, 13), (14, 1), (4, 2)], ss)
                Art._poly(surf, wing, [(30, 19), (66, 19), (50, 35), (38, 35)], ss)
                pygame.draw.rect(surf, accent, (42*ss, 21*ss, 14*ss, 5*ss), border_radius=2*ss)
                pygame.draw.rect(surf, OUTLINE, (42*ss, 21*ss, 14*ss, 5*ss), ss, border_radius=2*ss)
                pygame.draw.circle(surf, ORANGE, (4*ss, 19*ss), 2*ss)
            return Art._supersample((98, 38), draw_it, register_rot=True)

        if model_id == "mustang":
            def draw_it(surf, ss):
                Art._poly(surf, darken(wing, 0.72), [(30, 13), (48, 13), (38, 5), (30, 5)], ss)
                Art._poly(surf, body, [(6, 14), (22, 11), (58, 11), (72, 15), (58, 19), (20, 19), (6, 17)], ss)
                pygame.draw.polygon(surf, hi, [(22*ss, 11*ss), (58*ss, 11*ss), (66*ss, 14*ss), (22*ss, 14*ss)])
                Art._poly(surf, accent, [(62, 11), (74, 15), (62, 19)], ss)
                pygame.draw.line(surf, WHITE, (74*ss, 5*ss), (74*ss, 25*ss), 2*ss)
                Art._poly(surf, canopy, [(32, 9), (46, 10), (48, 14), (30, 14)], ss)
                pygame.draw.line(surf, canopy_glint, (34*ss, 11*ss), (44*ss, 11*ss), ss)
                Art._poly(surf, body, [(6, 14), (19, 11), (11, 2), (4, 3)], ss)
                Art._poly(surf, wing, [(28, 16), (52, 15), (42, 28), (34, 28)], ss)
                pygame.draw.line(surf, accent, (34*ss, 25*ss), (44*ss, 25*ss), 2*ss)
            return Art._supersample((80, 30), draw_it, register_rot=True)

        if model_id == "phantom":
            def draw_it(surf, ss):
                Art._poly(surf, darken(wing, 0.68), [(18, 12), (46, 12), (24, 4), (14, 5)], ss)
                Art._poly(surf, body, [(2, 14), (26, 10), (62, 10), (95, 14), (64, 18), (20, 19), (2, 16)], ss)
                pygame.draw.polygon(surf, hi, [(28*ss, 10*ss), (62*ss, 10*ss), (90*ss, 13*ss), (26*ss, 13*ss)])
                Art._poly(surf, accent, [(54, 10), (66, 11), (69, 14), (50, 14)], ss)
                Art._poly(surf, body, [(2, 14), (20, 11), (8, 2), (1, 3)], ss)
                Art._poly(surf, wing, [(14, 16), (52, 15), (24, 26), (12, 25)], ss)
                pygame.draw.circle(surf, ORANGE, (3*ss, 15*ss), 4*ss)
                pygame.draw.circle(surf, YELLOW, (3*ss, 15*ss), 2*ss)
            return Art._supersample((98, 28), draw_it, register_rot=True)

        def draw_sparrow(surf, ss):
            Art._poly(surf, darken(wing, 0.72), [(28, 12), (48, 12), (38, 4), (30, 4)], ss)
            Art._poly(surf, body, [(4, 14), (20, 11), (56, 12), (74, 16), (58, 20), (18, 20), (5, 18)], ss)
            pygame.draw.polygon(surf, hi, [(20*ss, 11*ss), (56*ss, 12*ss), (66*ss, 15*ss), (18*ss, 15*ss)])
            pygame.draw.polygon(surf, lo, [(16*ss, 18*ss), (58*ss, 18*ss), (54*ss, 20*ss), (18*ss, 20*ss)])
            Art._poly(surf, canopy, [(36, 10), (50, 11), (53, 15), (33, 15)], ss)
            pygame.draw.line(surf, canopy_glint, (38*ss, 12*ss), (48*ss, 12*ss), ss)
            Art._poly(surf, body, [(4, 15), (19, 12), (10, 2), (3, 3)], ss)
            Art._poly(surf, wing, [(24, 16), (51, 15), (38, 29), (30, 29)], ss)
            pygame.draw.line(surf, accent, (30*ss, 26*ss), (40*ss, 26*ss), 2*ss)
            pygame.draw.circle(surf, accent, (71*ss, 16*ss), 2*ss)
            pygame.draw.circle(surf, ORANGE, (4*ss, 16*ss), 2*ss)
        return Art._supersample((80, 32), draw_sparrow, register_rot=True)

    @staticmethod
    def boss_plane() -> pygame.Surface:
        def draw_it(surf, ss):
            Art._poly(surf, (46, 22, 28), [(4, 26), (38, 14), (110, 14), (144, 26), (118, 38), (34, 38)], ss)
            pygame.draw.polygon(surf, (96, 36, 42), [(24*ss, 14*ss), (110*ss, 14*ss), (132*ss, 22*ss), (20*ss, 22*ss)])
            pygame.draw.line(surf, (154, 62, 66), (26*ss, 15*ss), (112*ss, 15*ss), ss)
            Art._poly(surf, (255, 84, 58), [(92, 16), (118, 18), (124, 24), (86, 24)], ss)
            Art._poly(surf, (42, 20, 24), [(4, 24), (34, 18), (16, 2), (4, 4)], ss)
            Art._poly(surf, (112, 40, 44), [(44, 26), (98, 26), (74, 48), (54, 48)], ss)
            pygame.draw.circle(surf, YELLOW, (8*ss, 26*ss), 5*ss)
            pygame.draw.circle(surf, ORANGE, (8*ss, 26*ss), 3*ss)
            for rx in (52, 72, 92):
                pygame.draw.circle(surf, (255, 198, 96), (rx*ss, 30*ss), 2*ss)
        return Art._supersample((148, 52), draw_it, register_rot=True)

    @staticmethod
    def turret_base(is_player: bool = False, snow: bool = False) -> pygame.Surface:
        if snow:
            base_col, side_col, top_col, eye_col = (232, 242, 250), (174, 194, 214), WHITE, CYAN
        elif is_player:
            base_col, side_col, top_col, eye_col = (68, 98, 126), (46, 68, 90), (118, 156, 190), CYAN
        else:
            base_col, side_col, top_col, eye_col = OLIVE, darken(OLIVE, 0.65), lighten(OLIVE, 1.32), RED

        def draw_it(surf, ss):
            Art._poly(surf, side_col, [(48, 29), (66, 29), (72, 48), (48, 48)], ss)
            Art._poly(surf, base_col, [(6, 48), (14, 29), (52, 29), (58, 48)], ss)
            pygame.draw.line(surf, top_col, (14*ss, 29*ss), (52*ss, 29*ss), 2*ss)
            pygame.draw.circle(surf, darken(STEEL, 0.78), (38*ss, 27*ss), 19*ss)
            pygame.draw.circle(surf, OUTLINE, (38*ss, 27*ss), 19*ss, ss)
            pygame.draw.circle(surf, STEEL if not snow else (240, 246, 252), (35*ss, 25*ss), 18*ss)
            pygame.draw.circle(surf, OUTLINE, (35*ss, 25*ss), 18*ss, ss)
            pygame.draw.arc(surf, STEEL_LIGHT if not snow else WHITE, (20*ss, 10*ss, 30*ss, 28*ss), 0.4, math.pi - 0.3, 2*ss)
            pygame.draw.circle(surf, eye_col, (35*ss, 19*ss), 3*ss)
        return Art._supersample((76, 50), draw_it)

    @staticmethod
    def barrel(is_player: bool = False, snow: bool = False) -> pygame.Surface:
        if snow:
            main, tip, hi = (224, 236, 248), (108, 162, 212), WHITE
        elif is_player:
            main, tip, hi = (98, 126, 156), ORANGE, STEEL_LIGHT
        else:
            main, tip, hi = STEEL, RED_DARK, STEEL_LIGHT

        def draw_it(surf, ss):
            pygame.draw.rect(surf, main, (0, 2*ss, 48*ss, 6*ss), border_radius=2*ss)
            pygame.draw.rect(surf, OUTLINE, (0, 2*ss, 48*ss, 6*ss), ss, border_radius=2*ss)
            pygame.draw.line(surf, hi, (2*ss, 3*ss), (46*ss, 3*ss), ss)
            pygame.draw.rect(surf, tip, (46*ss, 1*ss, 12*ss, 8*ss), border_radius=ss)
            pygame.draw.rect(surf, OUTLINE, (46*ss, 1*ss, 12*ss, 8*ss), ss, border_radius=ss)
            pygame.draw.circle(surf, hi, (4*ss, 5*ss), 3*ss)
        return Art._supersample((60, 10), draw_it, register_rot=True)


# ---------------------------------------------------------------------------
# Effects & Weapons
# ---------------------------------------------------------------------------

@dataclass
class Particle:
    x: float
    y: float
    kind: str = "smoke"
    vx: float = 0.0
    vy: float = 0.0
    life: int = 40
    max_life: int = 40
    size: float = 4.0

    def __post_init__(self):
        if self.kind == "smoke":
            self.vx = random.uniform(-0.45, 0.45)
            self.vy = random.uniform(-1.0, -0.25)
            self.life = self.max_life = random.randint(30, 48)
            self.size = random.uniform(3.0, 5.5)
        elif self.kind == "trail":
            self.vx = random.uniform(-0.2, 0.2)
            self.vy = random.uniform(-0.2, 0.2)
            self.life = self.max_life = 24
            self.size = random.uniform(3.0, 5.0)
        elif self.kind == "fire":
            ang = random.uniform(0, 2 * math.pi)
            spd = random.uniform(1.0, 4.6)
            self.vx = math.cos(ang) * spd
            self.vy = math.sin(ang) * spd
            self.life = self.max_life = random.randint(15, 26)
            self.size = random.uniform(3.0, 6.8)
        elif self.kind == "dirt":
            self.vx = random.uniform(-2.8, 2.8)
            self.vy = random.uniform(-5.0, -1.2)
            self.life = self.max_life = random.randint(24, 38)
            self.size = random.uniform(2.2, 4.4)
        elif self.kind == "ring":
            self.vx = 0.0
            self.vy = 0.0
            self.life = self.max_life = 20
            self.size = 6.0
        elif self.kind == "rubble":
            self.vx = random.uniform(-3.6, 3.6)
            self.vy = random.uniform(-6.2, -1.4)
            self.life = self.max_life = random.randint(34, 54)
            self.size = random.uniform(3.0, 5.6)
        elif self.kind == "water":
            self.vx = random.uniform(-3.2, 3.2)
            self.vy = random.uniform(-9.8, -4.0)
            self.life = self.max_life = random.randint(26, 44)
            self.size = random.uniform(3.0, 6.4)
        elif self.kind == "snow":
            self.vx = random.uniform(-3.8, 3.8)
            self.vy = random.uniform(-6.8, -1.8)
            self.life = self.max_life = random.randint(26, 44)
            self.size = random.uniform(2.8, 5.8)
        elif self.kind == "sand":
            self.vx = random.uniform(-4.0, 4.0)
            self.vy = random.uniform(-6.2, -1.6)
            self.life = self.max_life = random.randint(26, 46)
            self.size = random.uniform(3.0, 6.2)
        elif self.kind == "leaf":
            self.vx = random.uniform(-3.4, 3.4)
            self.vy = random.uniform(-5.8, -1.4)
            self.life = self.max_life = random.randint(32, 52)
            self.size = random.uniform(2.6, 5.0)
        else:
            self.vx = random.uniform(-3.8, 3.8)
            self.vy = random.uniform(-5.6, -1.0)
            self.life = self.max_life = random.randint(28, 48)
            self.size = random.uniform(2.4, 4.4)

    def update(self):
        self.x += self.vx
        self.y += self.vy
        if self.kind in ("debris", "dirt", "rubble", "water", "snow", "sand"):
            self.vy += GRAVITY * 1.9
        elif self.kind == "smoke":
            self.size += 0.08
        elif self.kind == "trail":
            self.size = max(0.8, self.size - 0.14)
        elif self.kind == "ring":
            self.size += 7.2
        else:
            self.vx *= 0.94
            self.vy *= 0.94
            self.size = max(0.5, self.size - 0.11)
        self.life -= 1

    def draw(self, surface: pygame.Surface, camera_x: float):
        if self.life <= 0:
            return
        sx, sy = int(self.x - camera_x), int(self.y)
        if sx < -140 or sx > WIDTH + 140 or sy < -120 or sy > HEIGHT + 120:
            return
        ratio = self.life / max(1, self.max_life)
        r = max(1, int(self.size))
        if self.kind == "smoke":
            shade = int(clamp(88 + (1.0 - ratio) * 116, 88, 210))
            pygame.draw.circle(surface, (shade, shade, shade + 6), (sx, sy), r)
        elif self.kind == "trail":
            shade = int(clamp(198 + ratio * 54, 198, 252))
            pygame.draw.circle(surface, (shade, shade, shade), (sx, sy), r)
        elif self.kind == "fire":
            color = WHITE if ratio > 0.82 else (YELLOW if ratio > 0.58 else (ORANGE if ratio > 0.28 else RED))
            pygame.draw.circle(surface, color, (sx, sy), r)
        elif self.kind == "ring":
            shade = int(clamp(255 * ratio, 50, 255))
            col = (shade, int(shade * 0.82), int(shade * 0.34))
            draw_sharp_circle(surface, col, (sx, sy), r, None, 0) if False else None
            if _use_aa() and HAS_GFXDRAW:
                try:
                    _gfx.aacircle(surface, sx, sy, r, col)
                    _gfx.aacircle(surface, sx, sy, max(1, r - 1), col)
                    _gfx.aacircle(surface, sx, sy, max(1, r - 2), WHITE if ratio > 0.65 else col)
                except Exception:
                    pygame.draw.circle(surface, col, (sx, sy), r, 3)
            else:
                pygame.draw.circle(surface, col, (sx, sy), r, 3)
        elif self.kind == "water":
            col = (228, 248, 255) if ratio > 0.55 else (54, 168, 228)
            pygame.draw.circle(surface, col, (sx, sy), r)
        elif self.kind == "snow":
            col = WHITE if ratio > 0.5 else (194, 222, 242)
            pygame.draw.circle(surface, col, (sx, sy), r)
        elif self.kind == "sand":
            col = (244, 200, 126) if ratio > 0.5 else (188, 134, 72)
            pygame.draw.circle(surface, col, (sx, sy), r)
        elif self.kind == "leaf":
            col = (68, 152, 72) if ratio > 0.5 else (40, 92, 44)
            pygame.draw.ellipse(surface, col, (sx, sy, max(2, int(self.size * 1.4)), max(2, int(self.size * 0.7))))
        elif self.kind == "rubble":
            pygame.draw.rect(surface, CONCRETE_DARK, (sx, sy, r, r))
            pygame.draw.rect(surface, OUTLINE, (sx, sy, r, r), 1)
        else:
            pygame.draw.rect(surface, INK, (sx, sy, r, r))


class Projectile:
    def __init__(
        self,
        x: float,
        y: float,
        angle: float,
        speed: float,
        owner: str,
        damage: int = 25,
        kind: str = "shell",
        target=None,
        splash_radius: float = 0.0,
    ):
        self.x, self.y = float(x), float(y)
        self.angle = angle
        self.speed = speed
        self.vx = math.cos(angle) * speed
        self.vy = math.sin(angle) * speed
        self.prev_x, self.prev_y = self.x, self.y
        self.owner = owner
        self.damage = damage
        self.kind = kind
        self.target = target
        self.splash_radius = splash_radius
        self.life = 220 if kind == "missile" else 300
        self.active = True
        self.radius = 6 if kind == "bomb" else (5 if kind == "missile" else (4 if owner == "player" else 3))

    def update(self, world_width: float):
        self.prev_x, self.prev_y = self.x, self.y
        self.life -= 1
        if self.life <= 0:
            self.active = False
            return

        if self.kind == "missile":
            if self.target and getattr(self.target, "hp", 0) > 0 and getattr(self.target, "alive", True):
                tx = self.target.x
                ty = self.target.center_y if hasattr(self.target, "center_y") else (self.target.y if isinstance(self.target, Plane) else self.target.y - 20)
                desired = math.atan2(ty - self.y, tx - self.x)
                self.angle += angle_delta(self.angle, desired) * 0.12
            self.speed = min(14.0, self.speed + 0.18)
            self.vx = math.cos(self.angle) * self.speed
            self.vy = math.sin(self.angle) * self.speed
            self.x += self.vx
            self.y += self.vy
        else:
            self.x += self.vx
            self.y += self.vy
            gravity_scale = 1.25 if self.kind == "bomb" else 0.18
            self.vy += GRAVITY * gravity_scale
            self.angle = math.atan2(self.vy, self.vx)

        if self.y > HEIGHT + 60 or self.y < -220 or (world_width < 1e9 and (self.x < -260 or self.x > world_width + 260)):
            self.active = False

    def draw(self, surface: pygame.Surface, camera_x: float):
        sx, sy = int(self.x - camera_x), int(self.y)
        px, py = int(self.prev_x - camera_x), int(self.prev_y)
        if sx < -50 or sx > WIDTH + 50:
            return
        if self.kind == "bomb":
            dx, dy = math.cos(self.angle) * 11, math.sin(self.angle) * 11
            px1, py1 = -dy * 0.65, dx * 0.65
            # Heavy crisp cel-shaded bomb casing + tail fins
            fin_pts = [(sx - dx + px1, sy - dy + py1), (sx - dx - px1, sy - dy - py1), (sx - dx * 0.35, sy - dy * 0.35)]
            draw_sharp_poly(surface, RED if self.owner == "player" else ORANGE, fin_pts, OUTLINE, 2)
            aa_line(surface, OUTLINE, (sx - dx, sy - dy), (sx + dx, sy + dy), 13)
            aa_line(surface, (48, 56, 66), (sx - dx, sy - dy), (sx + dx, sy + dy), 9)
            aa_line(surface, YELLOW if self.owner == "player" else RED, (sx, sy), (sx + dx * 0.65, sy + dy * 0.65), 6)
            draw_sharp_circle(surface, YELLOW if self.owner == "player" else RED, (int(sx + dx), int(sy + dy)), 4, OUTLINE, 1)
        elif self.kind == "missile":
            dx, dy = math.cos(self.angle) * 12, math.sin(self.angle) * 12
            pygame.draw.line(surface, OUTLINE, (int(sx - dx), int(sy - dy)), (int(sx + dx), int(sy + dy)), 7)
            pygame.draw.line(surface, STEEL_LIGHT, (int(sx - dx), int(sy - dy)), (int(sx + dx), int(sy + dy)), 4)
            pygame.draw.circle(surface, WHITE, (int(sx - dx), int(sy - dy)), 4)
            pygame.draw.circle(surface, YELLOW, (int(sx - dx), int(sy - dy)), 2)
            pygame.draw.circle(surface, RED, (int(sx + dx), int(sy + dy)), 3)
        else:
            color = ORANGE if self.owner == "player" else RED
            pygame.draw.line(surface, color, (px, py), (sx, sy), 3 if self.owner == "player" else 2)
            pygame.draw.circle(surface, WHITE if self.owner == "player" else YELLOW, (sx, sy), max(1, self.radius - 1))


# ---------------------------------------------------------------------------
# 2.5D Environment & World Objects
# ---------------------------------------------------------------------------

class Building:
    def __init__(self, x: float, ground_y: float, w: int, h: int, style: str, window_col):
        self.x = float(x)
        self.ground_y = float(ground_y)
        self.w = w
        self.h = h
        self.depth = max(10, int(w * 0.28))
        self.style = style
        self.window_col = window_col
        self.max_hp = 85 if style == "factory" else (110 if style == "tower" else 75)
        self.hp = self.max_hp
        self.destroyed = False
        self.alive = True
        self.lit_mask: List[bool] = [random.random() < 0.58 for _ in range(120)]

        if style == "tower":
            self.front_col = random.choice([(66, 88, 114), (74, 98, 124), (58, 76, 98)])
        elif style == "brick":
            self.front_col = random.choice([BRICK, (132, 84, 72), (122, 92, 74)])
        else:
            self.front_col = random.choice([(96, 102, 110), (112, 108, 98)])
        self.side_col = darken(self.front_col, 0.58)
        self.roof_col = lighten(self.front_col, 1.24)

    @property
    def center_y(self) -> float:
        return self.ground_y - (18 if self.destroyed else self.h * 0.5)

    def draw(self, surface: pygame.Surface, camera_x: float):
        sx = int(self.x - camera_x - self.w // 2)
        if sx + self.w + self.depth < -40 or sx > WIDTH + 40:
            return
        gy = int(self.ground_y)

        if self.destroyed:
            pts = [(sx - 6, gy + 6), (sx + 10, gy - 14), (sx + self.w // 2, gy - 8),
                   (sx + self.w - 8, gy - 18), (sx + self.w + self.depth + 4, gy + 6)]
            pygame.draw.polygon(surface, CONCRETE_DARK, pts)
            pygame.draw.polygon(surface, INK, [(sx + 6, gy + 4), (sx + self.w // 3, gy - 10), (sx + self.w - 14, gy + 4)])
            return

        top_y = gy - self.h
        d = self.depth
        side_pts = [(sx + self.w, top_y), (sx + self.w + d, top_y + d // 2),
                    (sx + self.w + d, gy + 4), (sx + self.w, gy + 4)]
        roof_pts = [(sx, top_y), (sx + d, top_y - d // 3),
                    (sx + self.w + d, top_y + d // 2), (sx + self.w, top_y)]
        draw_sharp_poly(surface, self.side_col, side_pts, OUTLINE, 2)
        draw_sharp_poly(surface, self.roof_col, roof_pts, OUTLINE, 2)
        pygame.draw.rect(surface, self.front_col, (sx, top_y, self.w, self.h + 4))
        pygame.draw.rect(surface, OUTLINE, (sx, top_y, self.w, self.h + 4), 2)
        # Sharp cel-shaded sunlight bevel + diagonal shadow facet
        pygame.draw.line(surface, lighten(self.front_col, 1.44), (sx + 2, top_y + 2), (sx + self.w - 2, top_y + 2), 2)
        pygame.draw.line(surface, lighten(self.front_col, 1.30), (sx + 2, top_y + 2), (sx + 2, gy), 2)

        cols = max(2, (self.w - 12) // 13)
        rows = max(2, (self.h - 18) // 16)
        unlit_col = darken(self.front_col, 0.48)
        idx = 0
        for r in range(rows):
            wy = top_y + 10 + r * 16
            if wy > gy - 12:
                break
            for c in range(cols):
                wx = sx + 7 + c * 13
                if wx + 7 > sx + self.w - 4:
                    continue
                lit = self.lit_mask[idx % len(self.lit_mask)]
                idx += 1
                pygame.draw.rect(surface, self.window_col if lit else unlit_col, (wx, wy, 7, 9))

        if self.style == "tower" and self.h > 110:
            pygame.draw.line(surface, STEEL_LIGHT, (sx + self.w // 2, top_y), (sx + self.w // 2, top_y - 24), 2)
            pygame.draw.circle(surface, RED, (sx + self.w // 2, top_y - 25), 3)
        elif self.style == "factory":
            pygame.draw.rect(surface, BRICK_DARK, (sx + 10, top_y - 26, 12, 26))
            pygame.draw.rect(surface, BRICK, (sx + 10, top_y - 26, 7, 26))
    
        if self.hp < self.max_hp:
            bar_w = min(54, self.w)
            ratio = clamp(self.hp / self.max_hp, 0, 1)
            pygame.draw.rect(surface, INK, (sx + self.w // 2 - bar_w // 2, top_y - 10, bar_w, 5))
            pygame.draw.rect(surface, ORANGE, (sx + self.w // 2 - bar_w // 2, top_y - 10, int(bar_w * ratio), 5))


class FuelDepot:
    def __init__(self, x: float, ground_y: float):
        self.x = float(x)
        self.ground_y = float(ground_y)
        self.y = float(ground_y)
        self.max_hp = 30
        self.hp = 30
        self.alive = True
        self.splash_radius = 160.0

    @property
    def center_y(self) -> float:
        return self.ground_y - 22

    def draw(self, surface: pygame.Surface, camera_x: float):
        sx = int(self.x - camera_x)
        if sx < -80 or sx > WIDTH + 80 or not self.alive:
            return
        gy = int(self.ground_y)
        pygame.draw.rect(surface, CONCRETE_DARK, (sx - 34, gy - 4, 68, 10))
        pygame.draw.rect(surface, RED_DARK, (sx - 24, gy - 42, 48, 38), border_radius=8)
        pygame.draw.rect(surface, RED, (sx - 24, gy - 42, 34, 38), border_radius=8)
        pygame.draw.rect(surface, OFF_WHITE, (sx - 24, gy - 26, 48, 8))
        pygame.draw.ellipse(surface, (242, 98, 88), (sx - 24, gy - 48, 48, 12))
        pygame.draw.circle(surface, YELLOW, (sx, gy - 22), 3)


class RadarTower:
    def __init__(self, x: float, ground_y: float):
        self.x = float(x)
        self.ground_y = float(ground_y)
        self.y = float(ground_y)
        self.max_hp = 60
        self.hp = 60
        self.alive = True
        self.sweep = random.uniform(0, 2 * math.pi)

    @property
    def center_y(self) -> float:
        return self.ground_y - 46

    def update(self):
        self.sweep += 0.05

    def draw(self, surface: pygame.Surface, camera_x: float):
        sx = int(self.x - camera_x)
        if sx < -80 or sx > WIDTH + 80 or not self.alive:
            return
        gy = int(self.ground_y)
        pygame.draw.polygon(surface, STEEL, [(sx - 16, gy + 4), (sx - 5, gy - 48), (sx + 5, gy - 48), (sx + 16, gy + 4)], 3)
        pygame.draw.line(surface, STEEL_LIGHT, (sx - 12, gy - 12), (sx + 12, gy - 12), 2)
        pygame.draw.line(surface, STEEL_LIGHT, (sx - 8, gy - 28), (sx + 8, gy - 28), 2)
        dish_w = max(8, int(abs(math.cos(self.sweep)) * 28))
        pygame.draw.ellipse(surface, OFF_WHITE, (sx - dish_w // 2, gy - 68, dish_w, 22))
        pygame.draw.ellipse(surface, CYAN, (sx - dish_w // 2, gy - 68, dish_w, 22), 2)
        pygame.draw.circle(surface, CYAN if int(self.sweep * 4) % 2 == 0 else WHITE, (sx, gy - 57), 3)


class TrainCar:
    _beam_right: Optional[pygame.Surface] = None
    _beam_left: Optional[pygame.Surface] = None

    @classmethod
    def _ensure_beams(cls):
        if cls._beam_right is None:
            b = make_alpha_surface(130, 52)
            pygame.draw.polygon(b, (255, 240, 175, 58), [(0, 26), (128, 2), (128, 50)])
            cls._beam_right = b
            cls._beam_left = pygame.transform.flip(b, True, False).convert_alpha()

    def __init__(self, x: float, y: float, kind: str, speed: float, offset_idx: int):
        self.x = float(x)
        self.y = float(y)
        self.kind = kind
        self.speed = speed
        self.offset_idx = offset_idx
        self.max_hp = 90 if kind == "loco" else (45 if kind == "fuel" else 70)
        self.hp = self.max_hp
        self.alive = True
        self.w = 78 if kind == "loco" else 68
        self.h = 34 if kind == "loco" else 28
        self.turret_angle = -math.pi / 2
        self.cooldown = random.randint(25, 65)

    @property
    def center_y(self) -> float:
        return self.y - self.h * 0.55

    def draw(self, surface: pygame.Surface, camera_x: float):
        sx = int(self.x - camera_x)
        if sx < -110 or sx > WIDTH + 110 or not self.alive:
            return
        gy = int(self.y)
        left = sx - self.w // 2
        top = gy - self.h - 6

        if self.kind == "loco":
            self._ensure_beams()
            if self.speed >= 0:
                surface.blit(self._beam_right, (sx + self.w // 2 - 4, top - 2))
            else:
                surface.blit(self._beam_left, (sx - self.w // 2 - 124, top - 2))
            pygame.draw.rect(surface, (42, 54, 68), (left, top, self.w, self.h), border_radius=4)
            pygame.draw.rect(surface, (70, 90, 114), (left, top, self.w - 10, self.h - 4), border_radius=4)
            pygame.draw.rect(surface, ORANGE, (left + 6, top + 6, self.w - 12, 6))
            pygame.draw.rect(surface, OUTLINE, (left, top, self.w, self.h), 1, border_radius=4)
            cab_x = left + 10 if self.speed >= 0 else left + self.w - 30
            pygame.draw.rect(surface, CYAN, (cab_x, top - 8, 20, 14), border_radius=2)
            pygame.draw.rect(surface, OUTLINE, (cab_x, top - 8, 20, 14), 1, border_radius=2)
            st_x = left + self.w - 22 if self.speed >= 0 else left + 12
            pygame.draw.rect(surface, INK, (st_x, top - 14, 10, 14))
        elif self.kind == "fuel":
            pygame.draw.rect(surface, STEEL, (left, gy - 14, self.w, 8))
            pygame.draw.rect(surface, RED_DARK, (left + 6, top + 4, self.w - 12, 22), border_radius=10)
            pygame.draw.rect(surface, RED, (left + 6, top + 4, self.w - 20, 16), border_radius=10)
            pygame.draw.rect(surface, OUTLINE, (left + 6, top + 4, self.w - 12, 22), 1, border_radius=10)
            pygame.draw.line(surface, WHITE, (left + 12, top + 12), (left + self.w - 14, top + 12), 2)
        elif self.kind == "flatbed":
            pygame.draw.rect(surface, OLIVE, (left, gy - 15, self.w, 9))
            pygame.draw.rect(surface, OUTLINE, (left, gy - 15, self.w, 9), 1)
            tx, ty = sx, gy - 18
            bx = tx + math.cos(self.turret_angle) * 26
            by = ty + math.sin(self.turret_angle) * 26
            pygame.draw.line(surface, STEEL_LIGHT, (tx, ty), (int(bx), int(by)), 4)
            pygame.draw.circle(surface, STEEL, (tx, ty), 8)
            pygame.draw.circle(surface, RED, (tx, ty - 2), 2)
        else:
            pygame.draw.rect(surface, (86, 62, 54), (left, top, self.w, self.h), border_radius=2)
            pygame.draw.rect(surface, BRICK, (left, top, self.w - 10, self.h - 3), border_radius=2)
            pygame.draw.rect(surface, OUTLINE, (left, top, self.w, self.h), 1, border_radius=2)
            pygame.draw.line(surface, lighten(BRICK, 1.28), (left + 1, top + 2), (left + self.w - 2, top + 2), 2)

        for wx_off in (-self.w // 2 + 14, 0, self.w // 2 - 14):
            wx = sx + wx_off
            pygame.draw.circle(surface, INK, (wx, gy - 2), 6)
            pygame.draw.circle(surface, STEEL_LIGHT, (wx, gy - 2), 2)

        if self.hp < self.max_hp:
            ratio = clamp(self.hp / self.max_hp, 0, 1)
            pygame.draw.rect(surface, INK, (sx - 24, top - 16, 48, 5))
            pygame.draw.rect(surface, ORANGE, (sx - 24, top - 16, int(48 * ratio), 5))


class Train:
    def __init__(self, start_x: float, speed: float, terrain_fn, min_x: float, max_x: float):
        self.head_x = start_x
        self.speed = speed
        self.min_x = min_x
        self.max_x = max_x
        kinds = ["loco", "cargo", "fuel", "flatbed", "cargo"]
        self.cars: List[TrainCar] = []
        spacing = 76
        for i, kind in enumerate(kinds):
            cx = start_x - i * spacing * (1 if speed >= 0 else -1)
            self.cars.append(TrainCar(cx, terrain_fn(cx), kind, speed, i))

    def update(self, terrain_fn):
        self.head_x += self.speed
        if self.head_x > self.max_x:
            self.speed = -abs(self.speed)
        elif self.head_x < self.min_x:
            self.speed = abs(self.speed)
        spacing = 76
        dir_sign = 1 if self.speed >= 0 else -1
        for car in self.cars:
            car.speed = self.speed
            car.x = self.head_x - car.offset_idx * spacing * dir_sign
            car.y = terrain_fn(car.x)

    def try_shoot(self, target, difficulty: int = 1) -> Optional[Projectile]:
        if not target:
            return None
        for car in self.cars:
            if not car.alive or car.kind != "flatbed":
                continue
            if car.cooldown > 0:
                car.cooldown -= 1
            px, py = car.x, car.y - 18
            desired = predict_lead_angle(px, py, target, 11.0, accuracy=0.80)
            if desired > 0.0:
                desired = -math.pi + 0.14 if target.x < px else -0.14
            car.turret_angle += angle_delta(car.turret_angle, clamp(desired, -math.pi + 0.14, -0.14)) * 0.14
            if car.cooldown <= 0 and math.hypot(target.x - px, target.y - py) < 880:
                if random.random() < (0.025 + 0.015 * difficulty):
                    car.cooldown = 44
                    mx = px + math.cos(car.turret_angle) * 28
                    my = py + math.sin(car.turret_angle) * 28
                    return Projectile(mx, my, car.turret_angle, 10.6, "enemy", damage=14)
        return None

    def draw(self, surface: pygame.Surface, camera_x: float):
        for car in self.cars:
            car.draw(surface, camera_x)


class SupplyCrate:
    def __init__(self, x: float, y: float):
        self.x = float(x)
        self.y = float(y)
        self.vy = 1.65
        self.sway = random.uniform(0, 6.28)
        self.alive = True

    def update(self, terrain_fn, player=None) -> bool:
        self.sway += 0.08
        self.x += math.sin(self.sway) * 0.65
        self.y += self.vy
        if self.y >= terrain_fn(self.x) - 8:
            self.alive = False
            if player:
                player.hp = min(player.max_hp, player.hp + 30)
                return True
        return False

    def draw(self, surface: pygame.Surface, camera_x: float):
        if not self.alive:
            return
        sx, sy = int(self.x - camera_x), int(self.y)
        if sx < -40 or sx > WIDTH + 40:
            return
        pygame.draw.arc(surface, OFF_WHITE, (sx - 16, sy - 30, 32, 22), 0, math.pi, 3)
        pygame.draw.line(surface, OFF_WHITE, (sx - 14, sy - 19), (sx - 6, sy - 6), 1)
        pygame.draw.line(surface, OFF_WHITE, (sx + 14, sy - 19), (sx + 6, sy - 6), 1)
        pygame.draw.rect(surface, GREEN_DARK, (sx - 10, sy - 6, 20, 16), border_radius=2)
        pygame.draw.rect(surface, GREEN, (sx - 9, sy - 5, 18, 14), border_radius=2)
        pygame.draw.line(surface, WHITE, (sx, sy - 2), (sx, sy + 6), 2)
        pygame.draw.line(surface, WHITE, (sx - 4, sy + 2), (sx + 4, sy + 2), 2)


class Warship:
    def __init__(self, x: float, y: float, kind: str, speed: float, min_x: float, max_x: float, difficulty: int = 1):
        self.x = float(x)
        self.y = float(y)
        self.kind = kind
        self.speed = speed
        self.min_x = min_x
        self.max_x = max_x
        self.alive = True
        self.bob_phase = random.uniform(0, 6.28)
        self.turret_angle = -math.pi / 2
        self.cooldown = random.randint(25, 70)

        if kind == "carrier":
            self.w, self.h = 220, 42
            self.max_hp = 240 + (difficulty - 1) * 45
            self.pts, self.credits = 400, 140
            self.hull_col = (58, 72, 86)
        elif kind == "cruiser":
            self.w, self.h = 165, 34
            self.max_hp = 160 + (difficulty - 1) * 35
            self.pts, self.credits = 280, 95
            self.hull_col = (68, 84, 100)
        else:
            self.w, self.h = 128, 28
            self.max_hp = 110 + (difficulty - 1) * 25
            self.pts, self.credits = 200, 65
            self.hull_col = (76, 92, 108)
        self.hp = self.max_hp

    @property
    def center_y(self) -> float:
        return self.y - self.h * 0.5

    def update(self, terrain_fn, wave_phase: float, target=None):
        self.x += self.speed
        if self.x > self.max_x:
            self.speed = -abs(self.speed)
        elif self.x < self.min_x:
            self.speed = abs(self.speed)
        self.y = terrain_fn(self.x) + math.sin(wave_phase * 1.8 + self.bob_phase) * 3.5
        if self.cooldown > 0:
            self.cooldown -= 1
        if target:
            px, py = self.x, self.y - self.h - 4
            desired = predict_lead_angle(px, py, target, 11.2, accuracy=0.82)
            if desired > 0.0:
                desired = -math.pi + 0.14 if target.x < px else -0.14
            self.turret_angle += angle_delta(self.turret_angle, clamp(desired, -math.pi + 0.14, -0.14)) * 0.14

    def try_shoot(self, target, difficulty: int = 1) -> Optional[Projectile]:
        if not self.alive or not target or self.cooldown > 0:
            return None
        dist = math.hypot(target.x - self.x, target.y - self.y)
        if dist < 920 and random.random() < (0.025 + 0.014 * difficulty):
            self.cooldown = 34 if self.kind == "carrier" else (42 if self.kind == "cruiser" else 50)
            px, py = self.x, self.y - self.h - 6
            mx = px + math.cos(self.turret_angle) * 34
            my = py + math.sin(self.turret_angle) * 34
            return Projectile(mx, my, self.turret_angle, 10.6, "enemy", damage=16)
        return None

    def draw(self, surface: pygame.Surface, camera_x: float, wave_phase: float):
        if not self.alive:
            return
        sx = int(self.x - camera_x)
        if sx < -260 or sx > WIDTH + 260:
            return
        gy = int(self.y)
        hw = self.w // 2
        dir_s = 1 if self.speed >= 0 else -1

        wake_x = sx - dir_s * (hw + 6)
        for i in range(4):
            wx = wake_x - dir_s * (i * 14)
            ww = 10 + i * 5
            pygame.draw.ellipse(surface, (224, 246, 255), (wx - ww // 2, gy + 1, ww, 5))

        bow_ext = 20 * dir_s
        hull_pts = [
            (sx - hw, gy + 4),
            (sx + hw, gy + 4),
            (sx + hw + (bow_ext if dir_s > 0 else 0), gy - 16),
            (sx - hw + (bow_ext if dir_s < 0 else 0), gy - 16),
        ]
        pygame.draw.polygon(surface, darken(self.hull_col, 0.72), hull_pts)
        pygame.draw.line(surface, lighten(self.hull_col, 1.38), (sx - hw + 6, gy - 15), (sx + hw - 6, gy - 15), 2)
        pygame.draw.line(surface, RED_DARK, (sx - hw + 4, gy + 1), (sx + hw - 4, gy + 1), 3)

        if self.kind == "carrier":
            pygame.draw.rect(surface, (46, 54, 64), (sx - hw - 10, gy - 26, self.w + 20, 12), border_radius=2)
            for rx in range(sx - hw + 8, sx + hw - 8, 22):
                pygame.draw.line(surface, YELLOW, (rx, gy - 20), (rx + 12, gy - 20), 2)
            ix = sx - 12 if dir_s > 0 else sx + 12
            pygame.draw.rect(surface, self.hull_col, (ix - 18, gy - 54, 36, 28), border_radius=2)
            pygame.draw.rect(surface, CYAN, (ix - 12, gy - 48, 24, 6))
            pygame.draw.line(surface, STEEL_LIGHT, (ix, gy - 54), (ix, gy - 70), 2)
            pygame.draw.circle(surface, RED, (ix, gy - 71), 2)
        else:
            bw = 44 if self.kind == "cruiser" else 34
            bh = 24 if self.kind == "cruiser" else 18
            pygame.draw.rect(surface, self.hull_col, (sx - bw // 2, gy - 16 - bh, bw, bh), border_radius=2)
            pygame.draw.rect(surface, CYAN, (sx - bw // 2 + 6, gy - 16 - bh + 4, bw - 12, 5))
            st_x = sx - dir_s * (bw // 2 + 8)
            pygame.draw.rect(surface, darken(self.hull_col, 0.55), (st_x - 6, gy - 16 - bh - 10, 12, bh + 10))
            pygame.draw.line(surface, STEEL_LIGHT, (sx + dir_s * 6, gy - 16 - bh), (sx + dir_s * 6, gy - 16 - bh - 20), 2)
            pygame.draw.circle(surface, YELLOW if int(wave_phase * 3) % 2 == 0 else RED, (sx + dir_s * 6, gy - 16 - bh - 21), 2)

        tx, ty = sx, gy - self.h
        bx = tx + math.cos(self.turret_angle) * 28
        by = ty + math.sin(self.turret_angle) * 28
        pygame.draw.line(surface, STEEL_LIGHT, (tx, ty), (int(bx), int(by)), 4)
        pygame.draw.circle(surface, STEEL, (tx, ty), 8)
        pygame.draw.circle(surface, RED, (tx, ty - 2), 2)

        if self.hp < self.max_hp:
            bar_w = min(90, self.w - 20)
            ratio = clamp(self.hp / self.max_hp, 0, 1)
            pygame.draw.rect(surface, INK, (sx - bar_w // 2, gy - self.h - 46, bar_w, 6))
            pygame.draw.rect(surface, ORANGE, (sx - bar_w // 2, gy - self.h - 46, int(bar_w * ratio), 6))


class Truck:
    def __init__(self, x: float, y: float, speed: float, min_x: float, max_x: float, difficulty: int = 1, icy: bool = False):
        self.x = float(x)
        self.y = float(y)
        self.speed = speed
        self.min_x = min_x
        self.max_x = max_x
        self.alive = True
        self.icy = icy
        self.w, self.h = 56, 20
        self.max_hp = 55 + (difficulty - 1) * 15
        self.hp = self.max_hp
        self.turret_angle = -math.pi / 2
        self.cooldown = random.randint(25, 65)

    @property
    def center_y(self) -> float:
        return self.y - 14

    def update(self, terrain_fn, target=None):
        self.x += self.speed
        if self.x > self.max_x:
            self.speed = -abs(self.speed)
        elif self.x < self.min_x:
            self.speed = abs(self.speed)
        self.y = terrain_fn(self.x)
        if self.cooldown > 0:
            self.cooldown -= 1
        if target:
            px, py = self.x - (6 if self.speed >= 0 else -6), self.y - 22
            desired = predict_lead_angle(px, py, target, 11.0, accuracy=0.80)
            if desired > 0.0:
                desired = -math.pi + 0.14 if target.x < px else -0.14
            self.turret_angle += angle_delta(self.turret_angle, clamp(desired, -math.pi + 0.14, -0.14)) * 0.14

    def try_shoot(self, target, difficulty: int = 1) -> Optional[Projectile]:
        if not self.alive or not target or self.cooldown > 0:
            return None
        if math.hypot(target.x - self.x, target.y - self.y) < 820:
            if random.random() < (0.022 + 0.012 * difficulty):
                self.cooldown = 48
                px, py = self.x - (6 if self.speed >= 0 else -6), self.y - 22
                mx = px + math.cos(self.turret_angle) * 24
                my = py + math.sin(self.turret_angle) * 24
                return Projectile(mx, my, self.turret_angle, 10.4, "enemy", damage=12)
        return None

    def draw(self, surface: pygame.Surface, camera_x: float):
        if not self.alive:
            return
        sx = int(self.x - camera_x)
        if sx < -80 or sx > WIDTH + 80:
            return
        gy = int(self.y)
        dir_s = 1 if self.speed >= 0 else -1
        body_c = (214, 228, 240) if self.icy else OLIVE
        cab_c = (238, 246, 252) if self.icy else OLIVE_LIGHT
        pygame.draw.rect(surface, body_c, (sx - 26, gy - 19, 52, 13), border_radius=2)
        cab_x = sx + 8 if dir_s > 0 else sx - 26
        pygame.draw.rect(surface, cab_c, (cab_x, gy - 26, 18, 12), border_radius=2)
        pygame.draw.rect(surface, CYAN, (cab_x + (8 if dir_s > 0 else 2), gy - 24, 8, 6))
        for wx_off in (-16, 14):
            pygame.draw.circle(surface, INK, (sx + wx_off, gy - 3), 6)
            pygame.draw.circle(surface, STEEL_LIGHT, (sx + wx_off, gy - 3), 2)
        tx, ty = sx - (6 if dir_s > 0 else -6), gy - 22
        bx = tx + math.cos(self.turret_angle) * 22
        by = ty + math.sin(self.turret_angle) * 22
        pygame.draw.line(surface, STEEL_LIGHT, (tx, ty), (int(bx), int(by)), 3)
        pygame.draw.circle(surface, STEEL, (tx, ty), 6)
        pygame.draw.circle(surface, RED, (tx, ty - 2), 2)


# ---------------------------------------------------------------------------
# Entities: Plane & Turret
# ---------------------------------------------------------------------------


class SAMSite:
    """Surface-to-Air Missile battery that launches slow homing missiles (flareable!)."""
    def __init__(self, x: float, ground_y: float, difficulty: int = 1):
        self.x = float(x)
        self.ground_y = float(ground_y)
        self.y = float(ground_y)
        self.max_hp = 85 + (difficulty - 1) * 20
        self.hp = self.max_hp
        self.alive = True
        self.aim_angle = -math.pi * 0.65
        self.cooldown = random.randint(90, 170)

    @property
    def center_y(self) -> float:
        return self.ground_y - 26

    def update(self, target=None):
        if not self.alive:
            return
        if self.cooldown > 0:
            self.cooldown -= 1
        if target:
            desired = math.atan2(target.y - self.center_y, target.x - self.x)
            desired = clamp(desired, -math.pi + 0.18, -0.18)
            self.aim_angle += angle_delta(self.aim_angle, desired) * 0.10

    def try_launch(self, target, difficulty: int = 1) -> Optional[Projectile]:
        if not self.alive or not target or self.cooldown > 0:
            return None
        dist = math.hypot(target.x - self.x, target.y - self.center_y)
        if dist < 960 and random.random() < (0.015 + 0.008 * difficulty):
            self.cooldown = max(145, 220 - difficulty * 22)
            mx = self.x + math.cos(self.aim_angle) * 26
            my = self.center_y + math.sin(self.aim_angle) * 26
            return Projectile(mx, my, self.aim_angle, 5.2, "enemy", damage=22, kind="missile", target=target, splash_radius=45)
        return None

    def draw(self, surface: pygame.Surface, camera_x: float):
        sx = int(self.x - camera_x)
        if sx < -80 or sx > WIDTH + 80 or not self.alive:
            return
        gy = int(self.ground_y)
        base_pts = [(sx - 30, gy + 4), (sx - 24, gy - 14), (sx + 24, gy - 14), (sx + 30, gy + 4)]
        draw_sharp_poly(surface, (66, 76, 60), base_pts, OUTLINE, 2)
        pygame.draw.rect(surface, (88, 102, 80), (sx - 16, gy - 26, 32, 14), border_radius=2)
        pygame.draw.rect(surface, OUTLINE, (sx - 16, gy - 26, 32, 14), 2, border_radius=2)
        # Dual launcher rail
        tx, ty = sx, gy - 24
        dx, dy = math.cos(self.aim_angle), math.sin(self.aim_angle)
        nx, ny = -dy * 5, dx * 5
        for off in (-1, 1):
            p1 = (tx - dx * 8 + nx * off, ty - dy * 8 + ny * off)
            p2 = (tx + dx * 28 + nx * off, ty + dy * 28 + ny * off)
            aa_line(surface, OUTLINE, p1, p2, 8)
            aa_line(surface, OFF_WHITE, p1, p2, 4)
            draw_sharp_circle(surface, RED, (int(p2[0]), int(p2[1])), 3, OUTLINE, 1)
        draw_sharp_circle(surface, STEEL, (tx, ty), 8, OUTLINE, 2)
        if self.hp < self.max_hp:
            ratio = clamp(self.hp / self.max_hp, 0, 1)
            pygame.draw.rect(surface, INK, (sx - 24, gy - 54, 48, 5))
            pygame.draw.rect(surface, ORANGE, (sx - 24, gy - 54, int(48 * ratio), 5))


class Bunker:
    """Heavy reinforced concrete pillbox — tough target ideal for heavy bombs."""
    def __init__(self, x: float, ground_y: float, difficulty: int = 1):
        self.x = float(x)
        self.ground_y = float(ground_y)
        self.y = float(ground_y)
        self.max_hp = 160 + (difficulty - 1) * 30
        self.hp = self.max_hp
        self.alive = True
        self.cooldown = random.randint(28, 70)

    @property
    def center_y(self) -> float:
        return self.ground_y - 18

    def try_shoot(self, target, difficulty: int = 1) -> Optional[Projectile]:
        if not self.alive or not target:
            return None
        if self.cooldown > 0:
            self.cooldown -= 1
            return None
        dist = math.hypot(target.x - self.x, target.y - self.center_y)
        if dist < 760 and target.y < self.ground_y - 30 and random.random() < (0.025 + 0.015 * difficulty):
            self.cooldown = 36
            ang = math.atan2(target.y - (self.ground_y - 22), target.x - self.x)
            return Projectile(self.x, self.ground_y - 22, ang, 11.4, "enemy", damage=14)
        return None

    def draw(self, surface: pygame.Surface, camera_x: float):
        sx = int(self.x - camera_x)
        if sx < -90 or sx > WIDTH + 90 or not self.alive:
            return
        gy = int(self.ground_y)
        pts = [(sx - 44, gy + 6), (sx - 34, gy - 32), (sx + 34, gy - 32), (sx + 44, gy + 6)]
        draw_sharp_poly(surface, CONCRETE, pts, OUTLINE, 2)
        shad_pts = [(sx + 8, gy - 32), (sx + 34, gy - 32), (sx + 44, gy + 6), (sx + 16, gy + 6)]
        draw_sharp_poly(surface, CONCRETE_DARK, shad_pts, OUTLINE, 2)
        pygame.draw.line(surface, WHITE, (sx - 32, gy - 30), (sx + 10, gy - 30), 2)
        # Firing slit
        pygame.draw.rect(surface, INK, (sx - 24, gy - 20, 48, 8))
        pygame.draw.rect(surface, RED, (sx - 10, gy - 18, 6, 4))
        pygame.draw.rect(surface, RED, (sx + 4, gy - 18, 6, 4))
        if self.hp < self.max_hp:
            ratio = clamp(self.hp / self.max_hp, 0, 1)
            pygame.draw.rect(surface, INK, (sx - 28, gy - 44, 56, 5))
            pygame.draw.rect(surface, ORANGE, (sx - 28, gy - 44, int(56 * ratio), 5))


class Hangar:
    """Large military aircraft shelter — huge explosion reward for bombers."""
    def __init__(self, x: float, ground_y: float):
        self.x = float(x)
        self.ground_y = float(ground_y)
        self.y = float(ground_y)
        self.w = 112
        self.h = 56
        self.max_hp = 135
        self.hp = self.max_hp
        self.alive = True
        self.splash_radius = 120.0

    @property
    def center_y(self) -> float:
        return self.ground_y - 28

    def draw(self, surface: pygame.Surface, camera_x: float):
        sx = int(self.x - camera_x)
        if sx < -120 or sx > WIDTH + 120 or not self.alive:
            return
        gy = int(self.ground_y)
        hw = self.w // 2
        roof_pts = [
            (sx - hw, gy + 4), (sx - hw, gy - 26), (sx - hw + 18, gy - 48),
            (sx, gy - 56), (sx + hw - 18, gy - 48), (sx + hw, gy - 26), (sx + hw, gy + 4)
        ]
        draw_sharp_poly(surface, (86, 98, 112), roof_pts, OUTLINE, 2)
        # Side cel-shadow
        draw_sharp_poly(surface, (58, 68, 80), [(sx + 10, gy - 54), (sx + hw - 18, gy - 48), (sx + hw, gy - 26), (sx + hw, gy + 4), (sx + 10, gy + 4)], OUTLINE, 1)
        # Dark bay doorway
        pygame.draw.rect(surface, (18, 22, 28), (sx - 30, gy - 32, 60, 36))
        pygame.draw.rect(surface, YELLOW, (sx - 32, gy - 35, 64, 5))
        pygame.draw.rect(surface, OUTLINE, (sx - 32, gy - 35, 64, 39), 2)
        if self.hp < self.max_hp:
            ratio = clamp(self.hp / self.max_hp, 0, 1)
            pygame.draw.rect(surface, INK, (sx - 34, gy - 68, 68, 5))
            pygame.draw.rect(surface, ORANGE, (sx - 34, gy - 68, int(68 * ratio), 5))


class WindTurbine:
    """Spinning industrial/clean wind turbine prop — destructible hazard."""
    def __init__(self, x: float, ground_y: float):
        self.x = float(x)
        self.ground_y = float(ground_y)
        self.y = float(ground_y)
        self.h = 128
        self.max_hp = 45
        self.hp = self.max_hp
        self.alive = True
        self.phase = random.uniform(0, 6.28)

    @property
    def center_y(self) -> float:
        return self.ground_y - self.h + 12

    def update(self):
        if self.alive:
            self.phase += 0.045

    def draw(self, surface: pygame.Surface, camera_x: float):
        sx = int(self.x - camera_x)
        if sx < -80 or sx > WIDTH + 80 or not self.alive:
            return
        gy = int(self.ground_y)
        top_y = gy - self.h
        mast = [(sx - 6, gy + 4), (sx - 3, top_y), (sx + 3, top_y), (sx + 6, gy + 4)]
        draw_sharp_poly(surface, OFF_WHITE, mast, OUTLINE, 2)
        for k in range(3):
            ang = self.phase + k * (2.0 * math.pi / 3.0)
            bx = sx + math.cos(ang) * 44
            by = top_y + math.sin(ang) * 44
            px = -math.sin(ang) * 4
            py = math.cos(ang) * 4
            bpts = [(sx, top_y), (sx + math.cos(ang) * 14 + px, top_y + math.sin(ang) * 14 + py), (bx, by)]
            draw_sharp_poly(surface, WHITE, bpts, OUTLINE, 2)
        draw_sharp_circle(surface, RED, (sx, top_y), 5, OUTLINE, 2)


class Watchtower:
    """Observation tower with sweeping spotlight beam."""
    def __init__(self, x: float, ground_y: float):
        self.x = float(x)
        self.ground_y = float(ground_y)
        self.y = float(ground_y)
        self.max_hp = 65
        self.hp = self.max_hp
        self.alive = True
        self.sweep = random.uniform(0, 6.28)

    @property
    def center_y(self) -> float:
        return self.ground_y - 68

    def update(self):
        if self.alive:
            self.sweep += 0.032

    def draw(self, surface: pygame.Surface, camera_x: float):
        sx = int(self.x - camera_x)
        if sx < -120 or sx > WIDTH + 120 or not self.alive:
            return
        gy = int(self.ground_y)
        # Support truss
        aa_line(surface, OUTLINE, (sx - 18, gy + 4), (sx - 10, gy - 68), 4)
        aa_line(surface, OUTLINE, (sx + 18, gy + 4), (sx + 10, gy - 68), 4)
        aa_line(surface, STEEL, (sx - 18, gy + 4), (sx - 10, gy - 68), 2)
        aa_line(surface, STEEL, (sx + 18, gy + 4), (sx + 10, gy - 68), 2)
        aa_line(surface, STEEL_LIGHT, (sx - 14, gy - 26), (sx + 14, gy - 26), 2)
        aa_line(surface, STEEL_LIGHT, (sx - 12, gy - 48), (sx + 12, gy - 48), 2)
        # Cabin
        pygame.draw.rect(surface, (82, 92, 104), (sx - 18, gy - 88, 36, 22), border_radius=2)
        pygame.draw.rect(surface, CYAN, (sx - 12, gy - 82, 24, 7))
        pygame.draw.rect(surface, OUTLINE, (sx - 18, gy - 88, 36, 22), 2, border_radius=2)
        # Spotlight cone
        beam_ang = -math.pi * 0.5 + math.sin(self.sweep) * 0.85
        bx = sx + math.cos(beam_ang) * 140
        by = (gy - 84) + math.sin(beam_ang) * 140
        aa_line(surface, YELLOW, (sx, gy - 84), (int(bx), int(by)), 2)


class OilRig:
    """Offshore or wasteland oil derrick with burning flare — massive chain blast!"""
    def __init__(self, x: float, ground_y: float):
        self.x = float(x)
        self.ground_y = float(ground_y)
        self.y = float(ground_y)
        self.max_hp = 110
        self.hp = self.max_hp
        self.alive = True
        self.splash_radius = 230.0
        self.flicker = random.uniform(0, 6.28)

    @property
    def center_y(self) -> float:
        return self.ground_y - 54

    def update(self):
        self.flicker += 0.25

    def draw(self, surface: pygame.Surface, camera_x: float):
        sx = int(self.x - camera_x)
        if sx < -120 or sx > WIDTH + 120 or not self.alive:
            return
        gy = int(self.ground_y)
        # Platform legs
        pygame.draw.rect(surface, (42, 48, 56), (sx - 44, gy - 26, 12, 34))
        pygame.draw.rect(surface, (42, 48, 56), (sx + 32, gy - 26, 12, 34))
        pygame.draw.rect(surface, (118, 62, 48), (sx - 56, gy - 36, 112, 16), border_radius=2)
        pygame.draw.rect(surface, OUTLINE, (sx - 56, gy - 36, 112, 16), 2, border_radius=2)
        # Derrick tower
        pts = [(sx - 18, gy - 36), (sx - 4, gy - 118), (sx + 4, gy - 118), (sx + 18, gy - 36)]
        draw_sharp_poly(surface, (76, 84, 92), pts, OUTLINE, 2)
        aa_line(surface, YELLOW, (sx - 12, gy - 62), (sx + 12, gy - 62), 2)
        aa_line(surface, YELLOW, (sx - 8, gy - 88), (sx + 8, gy - 88), 2)
        # Live flare flame
        fr = int(6 + math.sin(self.flicker) * 3)
        draw_sharp_circle(surface, ORANGE, (sx, gy - 124), fr + 2, None, 0)
        draw_sharp_circle(surface, YELLOW, (sx, gy - 124), max(2, fr - 1), None, 0)
        if self.hp < self.max_hp:
            ratio = clamp(self.hp / self.max_hp, 0, 1)
            pygame.draw.rect(surface, INK, (sx - 32, gy - 142, 64, 5))
            pygame.draw.rect(surface, ORANGE, (sx - 32, gy - 142, int(64 * ratio), 5))


class AmmoCrateGround:
    """Ground resupply crate — shoot or fly close to refill bombs, missiles & HP!"""
    def __init__(self, x: float, ground_y: float):
        self.x = float(x)
        self.ground_y = float(ground_y)
        self.y = float(ground_y)
        self.max_hp = 20
        self.hp = 20
        self.alive = True
        self.pulse = random.uniform(0, 6.28)

    @property
    def center_y(self) -> float:
        return self.ground_y - 14

    def update(self):
        self.pulse += 0.12

    def draw(self, surface: pygame.Surface, camera_x: float):
        sx = int(self.x - camera_x)
        if sx < -50 or sx > WIDTH + 50 or not self.alive:
            return
        gy = int(self.ground_y)
        glow_r = int(18 + math.sin(self.pulse) * 3)
        draw_sharp_circle(surface, GREEN, (sx, gy - 12), glow_r, None, 0) if False else None
        pygame.draw.rect(surface, GREEN_DARK, (sx - 18, gy - 26, 36, 26), border_radius=3)
        pygame.draw.rect(surface, GREEN, (sx - 16, gy - 24, 32, 20), border_radius=3)
        pygame.draw.rect(surface, OUTLINE, (sx - 18, gy - 26, 36, 26), 2, border_radius=3)
        pygame.draw.line(surface, YELLOW, (sx - 8, gy - 14), (sx + 8, gy - 14), 3)
        pygame.draw.line(surface, YELLOW, (sx, gy - 22), (sx, gy - 6), 3)

class Plane:
    _shadow_cache: Dict[int, pygame.Surface] = {}

    @classmethod
    def _get_shadow(cls, scale_bucket: int) -> pygame.Surface:
        s = cls._shadow_cache.get(scale_bucket)
        if s is None:
            sc = scale_bucket / 20.0
            sw = max(8, int(70 * sc))
            sh = max(4, int(12 * sc))
            alpha = int(clamp(128 * sc, 24, 128))
            s = make_alpha_surface(sw, sh)
            pygame.draw.ellipse(s, (8, 12, 16, alpha), (0, 0, sw, sh))
            cls._shadow_cache[scale_bucket] = s
        return s

    def __init__(
        self,
        x: float,
        y: float,
        image: pygame.Surface,
        player: bool = False,
        direction: int = 1,
        difficulty: int = 1,
        spec: Optional[Dict] = None,
        upgrades: Optional[Dict[str, int]] = None,
        enemy_type: str = "fighter",
        ally: bool = False,
    ):
        self.x, self.y = float(x), float(y)
        self.image = image
        self.player = player
        self.ally = ally
        self.direction = direction
        self.enemy_type = enemy_type
        self.upgrades = upgrades or {}
        self.alive = True

        if player and spec:
            self.name = spec["name"]
            self.max_hp = spec["hp"] + self.upgrades.get("armor", 0) * 25
            self.base_speed = spec["speed"]
            self.turn_rate = spec["turn"]
            self.fire_cd = max(4, spec["fire_cd"] - self.upgrades.get("cannon", 0))
            self.cannon_dmg = spec["cannon_dmg"] + self.upgrades.get("cannon", 0) * 8
            self.max_bombs = spec["bombs"] + self.upgrades.get("bombs", 0) * 3
            self.bomb_splash = 185 + self.upgrades.get("bombs", 0) * 30
            self.bomb_dmg = 220 + self.upgrades.get("bombs", 0) * 40
            self.max_missiles = spec["missiles"] + self.upgrades.get("missiles", 0) * 2
            self.bombs = self.max_bombs
            self.missiles = self.max_missiles
            self.angle = 0.0
            self.speed = self.base_speed
            self.vx = self.speed
            self.vy = 0.0
        else:
            self.name = enemy_type.upper()
            hp_mult = 6.2 if enemy_type == "boss" else (1.8 if enemy_type == "bomber" else (1.2 if enemy_type == "fighter" else 0.85))
            self.max_hp = int((45 + (difficulty - 1) * 15) * hp_mult)
            spd_base = 2.2 if enemy_type == "bomber" else (3.4 if enemy_type == "scout" else 2.8)
            self.base_speed = spd_base + difficulty * 0.35 + random.uniform(-0.15, 0.35)
            self.turn_rate = 0.04
            self.fire_cd = 28
            self.cannon_dmg = 18
            self.max_bombs = 3
            self.bomb_splash = 90
            self.bomb_dmg = 30
            self.max_missiles = 0
            self.bombs = self.max_bombs
            self.missiles = 0
            self.angle = 0.0 if direction > 0 else math.pi
            self.speed = self.base_speed
            self.vx = math.cos(self.angle) * self.speed
            self.vy = 0.0

        self.hp = self.max_hp
        self.cooldown = 0
        self.bomb_cooldown = 0 if player else random.randint(60, 130)
        self.missile_cooldown = 0
        self.boost_fuel = 100.0
        self.boosting = False
        self.flares = 3 + self.upgrades.get("flares", 0)
        self.flare_cooldown = 0
        self.repair_kits = 1

    @property
    def center_y(self) -> float:
        return self.y

    def tail_pos(self) -> Tuple[float, float]:
        return (
            self.x - math.cos(self.angle) * 36,
            self.y - math.sin(self.angle) * 36,
        )

    def update(self, keys=None, target=None, world_width: float = 5000):
        if self.cooldown > 0:
            self.cooldown -= 1
        if self.bomb_cooldown > 0:
            self.bomb_cooldown -= 1
        if self.missile_cooldown > 0:
            self.missile_cooldown -= 1
        if self.flare_cooldown > 0:
            self.flare_cooldown -= 1

        if self.player:
            keys = keys or pygame.key.get_pressed()
            kb = getattr(self, "keybinds", None)
            k_up = kb["pitch_up"] if kb else pygame.K_a
            k_dn = kb["pitch_down"] if kb else pygame.K_d
            k_thr = kb["thrust"] if kb else pygame.K_w
            k_brk = kb["dive"] if kb else pygame.K_s
            k_bst = kb["boost"] if kb else pygame.K_LSHIFT

            if keys[k_up] or keys[pygame.K_LEFT]:
                self.angle -= self.turn_rate
            if keys[k_dn] or keys[pygame.K_RIGHT]:
                self.angle += self.turn_rate
            self.angle = normalize_angle(self.angle)

            self.boosting = False
            if keys[k_bst] and self.boost_fuel > 4.0:
                self.boosting = True
                self.boost_fuel = max(0.0, self.boost_fuel - 1.15)
                self.speed = clamp(self.speed + 0.34, 2.4, self.base_speed + 4.4)
            else:
                self.boost_fuel = min(100.0, self.boost_fuel + 0.35)
                if keys[k_thr] or keys[pygame.K_UP]:
                    self.speed = clamp(self.speed + 0.14, 2.4, self.base_speed + 2.6)
                elif keys[k_brk] or keys[pygame.K_DOWN]:
                    self.speed = clamp(self.speed - 0.14, 2.4, self.base_speed + 3.4)
                    self.vy += 0.18
                else:
                    self.speed += (self.base_speed - self.speed) * 0.02

            thrust_x = math.cos(self.angle) * self.speed
            thrust_y = math.sin(self.angle) * self.speed
            self.vx += (thrust_x - self.vx) * 0.14
            self.vy += (thrust_y - self.vy) * 0.14
            self.vy += GRAVITY * 0.10
            self.x = clamp(self.x + self.vx, 45, world_width - 45)
            self.y = max(32, self.y + self.vy)
        else:
            if target:
                desired_y = clamp(
                    target.y - (210 if self.enemy_type == "bomber" else 175)
                    + math.sin(pygame.time.get_ticks() * 0.002 + id(self)) * 42,
                    65, 310
                )
                vert_push = clamp((desired_y - self.y) * 0.018, -0.9, 0.9)
                self.vx = self.direction * self.speed
                self.vy += (vert_push - self.vy) * 0.06
                self.angle = math.atan2(self.vy, self.vx)
            elif getattr(self, "chase_target", None) and not self.ally:
                ch = self.chase_target
                dx = ch.x - self.x
                dy = ch.y - self.y
                desired = math.atan2(dy, dx)
                if self.y > 320:
                    desired = -0.35 if dx >= 0 else -math.pi + 0.35
                self.angle += angle_delta(self.angle, desired) * 0.045
                self.vx = math.cos(self.angle) * (self.speed * 1.12)
                self.vy = math.sin(self.angle) * (self.speed * 1.12)
                self.direction = 1 if self.vx >= 0 else -1
            else:
                self.vx = self.direction * self.speed
                self.vy *= 0.95
                self.angle = math.atan2(self.vy, self.vx)
            self.x += self.vx
            self.y = clamp(self.y + self.vy, 55, 345)

    def shoot(self) -> Optional[Projectile]:
        if self.cooldown > 0:
            return None
        self.cooldown = self.fire_cd
        nx = self.x + math.cos(self.angle) * 42
        ny = self.y + math.sin(self.angle) * 42
        return Projectile(nx, ny, self.angle, 15.8, "player" if (self.player or self.ally) else "enemy", damage=self.cannon_dmg)

    def drop_bomb(self) -> Optional[Projectile]:
        if not self.player or self.bombs <= 0 or self.bomb_cooldown > 0:
            return None
        self.bombs -= 1
        self.bomb_cooldown = 20
        vx_init = self.vx * 0.72 if abs(self.vx) > 0.3 else (0.5 if math.cos(self.angle) >= 0 else -0.5)
        vy_init = max(1.3, self.vy + 1.5)
        return Projectile(self.x, self.y + 14, math.atan2(vy_init, vx_init), math.hypot(vx_init, vy_init), "player", damage=getattr(self, "bomb_dmg", 220), kind="bomb", splash_radius=self.bomb_splash)

    def fire_missile(self, target) -> Optional[Projectile]:
        if not self.player or self.missiles <= 0 or self.missile_cooldown > 0:
            return None
        self.missiles -= 1
        self.missile_cooldown = 28
        nx = self.x + math.cos(self.angle) * 34
        ny = self.y + math.sin(self.angle) * 34 + 6
        return Projectile(nx, ny, self.angle, 7.5, "player", damage=100, kind="missile", target=target, splash_radius=65)

    def try_drop_enemy_bomb(self, target) -> Optional[Projectile]:
        """Solve exact ballistic drop time + lead moving AA carrier so bombs land accurately."""
        if self.player or self.bomb_cooldown > 0 or not target:
            return None
        drop_x = self.x
        drop_y = self.y + 12
        ty = target.center_y if hasattr(target, "center_y") else target.y
        dy = ty - drop_y
        if dy <= 25:
            return None
        # Bomb physics match Projectile.update(): vy += GRAVITY * 1.25
        g = GRAVITY * 1.25
        vy0 = 1.6
        disc = max(0.0, vy0 * vy0 + 2.0 * g * dy)
        flight_t = (-vy0 + math.sqrt(disc)) / max(0.001, g)
        target_vx = getattr(target, "carrier_vx", getattr(target, "vx", 0.0))
        pred_tx = target.x + target_vx * flight_t
        vx0 = clamp(self.vx * 0.85, -3.2, 3.2)
        land_x = drop_x + vx0 * flight_t
        if abs(land_x - pred_tx) <= 28.0:
            dmg = 34 if self.enemy_type == "bomber" else 22
            self.bomb_cooldown = 115 if self.enemy_type == "bomber" else 155
            return Projectile(
                drop_x, drop_y,
                math.atan2(vy0, vx0),
                math.hypot(vx0, vy0),
                "enemy", damage=dmg, kind="bomb", splash_radius=88
            )
        return None

    def draw_shadow(self, surface: pygame.Surface, camera_x: float, ground_y: float):
        sx = int(self.x - camera_x)
        if sx < -100 or sx > WIDTH + 100:
            return
        alt = max(10.0, ground_y - self.y)
        scale = clamp(1.0 - alt / 520.0, 0.30, 0.95)
        bucket = max(6, min(19, int(round(scale * 20))))
        shad = self._get_shadow(bucket)
        surface.blit(shad, (sx - shad.get_width() // 2, int(ground_y - shad.get_height() // 2 + 2)))

    def draw(self, surface: pygame.Surface, camera_x: float):
        sx, sy = int(self.x - camera_x), int(self.y)
        if sx < -120 or sx > WIDTH + 120:
            return
        flip_y = math.cos(self.angle) < 0
        rotated = get_rotated_sprite(self.image, self.angle, flip_y=flip_y, step_deg=2)
        rect = rotated.get_rect(center=(sx, sy))
        surface.blit(rotated, rect)
        if self.ally:
            pygame.draw.polygon(surface, GREEN, [(sx, sy - 24), (sx - 6, sy - 32), (sx + 6, sy - 32)])
            pygame.draw.polygon(surface, OUTLINE, [(sx, sy - 24), (sx - 6, sy - 32), (sx + 6, sy - 32)], 1)
        elif not self.player and self.hp < self.max_hp:
            bar_w = 44
            ratio = clamp(self.hp / self.max_hp, 0, 1)
            pygame.draw.rect(surface, INK, (sx - bar_w // 2, sy - 30, bar_w, 5))
            pygame.draw.rect(surface, RED, (sx - bar_w // 2, sy - 30, int(bar_w * ratio), 5))


class Turret:
    def __init__(self, x: float, y: float, base_image: pygame.Surface, barrel_image: pygame.Surface, player: bool = False, difficulty: int = 1):
        self.x, self.y = float(x), float(y)
        self.base_image = base_image
        self.barrel_image = barrel_image
        self.pivot_offset = pygame.math.Vector2(26, 0)
        self.angle = -math.pi / 2
        self.player = player
        self.alive = True
        self.max_hp = 100 if player else (55 + (difficulty - 1) * 25)
        self.hp = self.max_hp
        self.cooldown = 0
        self.recoil = 0.0
        self.aim_accuracy = {1: 0.72, 2: 0.85, 3: 0.96}.get(difficulty, 0.84)

    @property
    def center_y(self) -> float:
        return self.y - 20

    @property
    def pivot(self) -> Tuple[float, float]:
        return (self.x, self.y - 22)

    def update(self, target=None, mouse_world=None):
        if self.cooldown > 0:
            self.cooldown -= 1
        if self.recoil > 0:
            self.recoil = max(0.0, self.recoil - 0.9)
        px, py = self.pivot
        if self.player and mouse_world:
            desired = math.atan2(mouse_world[1] - py, mouse_world[0] - px)
            if desired > 0.08:
                desired = math.pi if desired > math.pi / 2 else 0.0
            self.angle = clamp(desired, -math.pi + 0.08, -0.08)
        elif target:
            acc = getattr(self, "aim_accuracy", 0.84)
            desired = predict_lead_angle(px, py, target, 11.4, accuracy=acc)
            if desired > 0.0:
                desired = -math.pi + 0.12 if target.x < px else -0.12
            desired = clamp(desired, -math.pi + 0.12, -0.12)
            self.angle += angle_delta(self.angle, desired) * 0.14

    def shoot(self, owner: Optional[str] = None) -> Optional[Projectile]:
        if self.cooldown > 0:
            return None
        self.cooldown = 13 if self.player else 28
        self.recoil = 6.0
        px, py = self.pivot
        muzzle_x = px + math.cos(self.angle) * 54
        muzzle_y = py + math.sin(self.angle) * 54
        speed = 15.5 if self.player else 11.4
        return Projectile(muzzle_x, muzzle_y, self.angle, speed, owner or ("player" if self.player else "enemy"), damage=25)

    def draw(self, surface: pygame.Surface, camera_x: float):
        sx = int(self.x - camera_x)
        if sx < -90 or sx > WIDTH + 90:
            return
        px, py = sx, int(self.y - 22)
        rotated = get_rotated_sprite(self.barrel_image, self.angle, flip_y=False, step_deg=2)
        recoil_vec = pygame.math.Vector2(self.pivot_offset.x - self.recoil, 0).rotate(math.degrees(self.angle))
        barrel_rect = rotated.get_rect(center=(px + recoil_vec.x, py + recoil_vec.y))
        surface.blit(rotated, barrel_rect)
        base_rect = self.base_image.get_rect(midbottom=(sx, int(self.y + 4)))
        surface.blit(self.base_image, base_rect)
        if not self.player and self.hp < self.max_hp:
            bar_w = 46
            ratio = clamp(self.hp / self.max_hp, 0, 1)
            pygame.draw.rect(surface, INK, (sx - bar_w // 2, int(self.y - 56), bar_w, 5))
            pygame.draw.rect(surface, RED, (sx - bar_w // 2, int(self.y - 56), int(bar_w * ratio), 5))


# ---------------------------------------------------------------------------
# Main Game Controller
# ---------------------------------------------------------------------------

class Game:
    def __init__(self):
        pygame.init()
        pygame.display.set_caption("Silhouette War: Air & AA  —  2.5D Tactical Edition")
        self.sfx = SoundBank()

        # Resolution & sharp scaling settings
        self.resolution_idx = DEFAULT_RESOLUTION_IDX
        self.aa_idx = DEFAULT_AA_IDX  # index into AA_LEVELS [1, 2, 4, 8]
        self.scale_filter = "SMOOTH"  # "SMOOTH" reduces edging on resized/scaled displays
        global CURRENT_AA_LEVEL
        CURRENT_AA_LEVEL = AA_LEVELS[self.aa_idx]
        Art.aa_level = CURRENT_AA_LEVEL
        self.fullscreen = False
        self.screen = pygame.display.set_mode(RESOLUTIONS[self.resolution_idx], pygame.RESIZABLE)
        self.canvas = pygame.Surface((WIDTH, HEIGHT)).convert()
        self.clock = pygame.time.Clock()

        self.font = pygame.font.SysFont("consolas", 22, bold=False)
        self.med = pygame.font.SysFont("consolas", 18, bold=True)
        self.small = pygame.font.SysFont("consolas", 15, bold=True)
        self.big = pygame.font.SysFont("consolas", 52, bold=True)

        # Caches for ultra-fast rendering
        self._text_cache: Dict[Tuple[int, str, Tuple[int, int, int]], pygame.Surface] = {}
        self._grad_cache: Dict[Tuple[Tuple[int, int, int], Tuple[int, int, int]], pygame.Surface] = {}
        self._panel_cache: Dict[Tuple[int, int, Tuple[int, int, int, int]], pygame.Surface] = {}
        self._mist_cache: Dict[Tuple[int, int, int], pygame.Surface] = {}
        self._grade_cache: Dict[str, pygame.Surface] = {}
        self._extract_beam = make_alpha_surface(78, HEIGHT)
        self._extract_beam.fill((74, 206, 124, 44))
        self._overlay_shade = make_alpha_surface(WIDTH, HEIGHT)
        self._overlay_shade.fill((6, 10, 14, 186))
        self._pause_shade = make_alpha_surface(WIDTH, HEIGHT)
        self._pause_shade.fill((6, 10, 14, 172))
        self._searchlight_surf = make_alpha_surface(WIDTH, HEIGHT)
        self._lighthouse_surf = make_alpha_surface(WIDTH, HEIGHT)

        self._cloud_cache: Dict[Tuple[int, Tuple[int, int, int]], pygame.Surface] = {}
        self._sun_cache: Dict[Tuple[str, bool, Tuple[int, int, int]], pygame.Surface] = {}
        self._tree_cache: Dict[Tuple[str, Tuple[int, int, int], Tuple[int, int, int]], pygame.Surface] = {}
        self._glow_fire = Art.make_glow(28, (255, 168, 64))
        self._glow_white = Art.make_glow(16, (255, 248, 214))
        self.rebuild_art_assets()

        # Meta / progression state
        self.credits = 250
        self.owned_planes = {"sparrow"}
        self.cleared_levels = set()
        self.selected_plane_idx = 0
        self.selected_level_idx = 0
        self.selected_aa_biome_idx = 0
        self.aa_biome_id = "snow"
        self.aa_carrier = None
        self.level_page = 0
        self.equipped_plane_id = "sparrow"
        self.upgrades = {"armor": 0, "cannon": 0, "bombs": 0, "missiles": 0}
        self.max_upgrade_level = 5

        # Settings & customizable keybindings
        self.default_keybinds = {
            "thrust": pygame.K_w,
            "dive": pygame.K_s,
            "pitch_up": pygame.K_a,
            "pitch_down": pygame.K_d,
            "fire": pygame.K_SPACE,
            "bomb": pygame.K_b,
            "missile": pygame.K_m,
            "boost": pygame.K_LSHIFT,
            "flares": pygame.K_c,
            "repair": pygame.K_v,
            "support": pygame.K_f,
            "pause": pygame.K_p,
        }
        self.keybinds = dict(self.default_keybinds)
        self.rebinding_action: Optional[str] = None
        self.paused_from_state: Optional[str] = None
        self.screen_shake_enabled = True
        self.weather_enabled = True
        self.show_fps = False
        self.sfx_enabled = True
        self.graphics_mode = "HIGH"  # "NORMAL", "HIGH", "HDR"
        self.vignette_surf = self.make_vignette()

        self.state = "LOGO"
        self.logo_timer = 0
        self.toast_msg = ""
        self.toast_timer = 0
        self.last_mode = "PILOT"
        self.difficulty = 1
        self.level = 1
        self.wave = 1
        self.world_width = LEVEL_SPECS[0]["length"]
        self.infinite_world = False
        self.camera_x = 0.0
        self.camera_y = 0.0
        self.wave_phase = 0.0
        self.shake = 0.0
        self.score = 0
        self.level_kills = 0
        self.level_reward_earned = 0
        self.banner_timer = 0
        self.spawn_timer = 0
        self.shop_feedback = ""
        self.shop_feedback_timer = 0
        self.clickable_rects: List[Tuple[pygame.Rect, str]] = []

        self.player = None
        self.enemies: List = []
        self.allies: List[Plane] = []
        self.crates: List[SupplyCrate] = []
        self.support_cooldown = 0
        self.support_timer = 0
        self.strike_air_kills = 0
        self.strike_ground_kills = 0
        self.buildings: List[Building] = []
        self.fuel_depots: List[FuelDepot] = []
        self.radars: List[RadarTower] = []
        self.trains: List[Train] = []
        self.warships: List[Warship] = []
        self.trucks: List[Truck] = []
        self.sam_sites: List[SAMSite] = []
        self.bunkers: List[Bunker] = []
        self.hangars: List[Hangar] = []
        self.turbines: List[WindTurbine] = []
        self.watchtowers: List[Watchtower] = []
        self.oil_rigs: List[OilRig] = []
        self.ammo_crates: List[AmmoCrateGround] = []
        self.craters: List[Tuple[float, float, float]] = []
        self.bullet_marks: List[Tuple[float, float, str]] = []
        self.bullets: List[Projectile] = []
        self.particles: List[Particle] = []
        self.terrain: List[Tuple[int, int]] = []
        self.far_ridge: List[Tuple[int, int]] = []
        self.mid_ridge: List[Tuple[int, int]] = []
        self.bg_skyline: List[Tuple[int, int, int]] = []
        self.trees: List[Tuple[int, int, int]] = []
        self.clouds: List[Tuple[float, float, float, float]] = []
        self.rain_drops: List[List[float]] = [[random.uniform(0, WIDTH), random.uniform(0, HEIGHT), random.uniform(12, 20)] for _ in range(90)]
        self.stars: List[Tuple[int, int, int]] = [(random.randint(0, WIDTH), random.randint(0, HEIGHT // 2), random.choice([1, 1, 2])) for _ in range(70)]
        self.birds: List[List[float]] = [[random.uniform(0, WIDTH), random.uniform(60, 230), random.uniform(0.6, 1.3), random.uniform(0, 6.28)] for _ in range(9)]
        self.snow_flakes: List[List[float]] = [[random.uniform(0, WIDTH), random.uniform(0, HEIGHT), random.uniform(1.0, 2.6), random.uniform(0.4, 1.4)] for _ in range(60)]
        self.sand_wisps: List[List[float]] = [[random.uniform(0, WIDTH), random.uniform(HEIGHT - 280, HEIGHT - 110), random.uniform(28, 76), random.uniform(1.8, 3.8)] for _ in range(26)]
        self.bg_ships: List[List[float]] = [[random.uniform(80, WIDTH - 80), random.choice([-0.28, 0.28]), random.uniform(22, 42)] for _ in range(3)]
        self.bg_blimp_x = WIDTH * 0.25
        self.searchlight_ang = 0.0

        self.current_theme = LEVEL_SPECS[0]
        self.background = self.get_gradient(self.current_theme["sky_top"], self.current_theme["sky_bottom"])
        self.make_world(LEVEL_SPECS[0])
        self.load_game()
        self.running = True

    # -----------------------------------------------------------------------
    # Caching Helpers
    # -----------------------------------------------------------------------

    def get_gradient(self, top: Tuple[int, int, int], bottom: Tuple[int, int, int]) -> pygame.Surface:
        key = (top, bottom)
        surf = self._grad_cache.get(key)
        if surf is None:
            surf = pygame.Surface((WIDTH, HEIGHT)).convert()
            for y in range(HEIGHT):
                t = y / HEIGHT
                color = (
                    int(top[0] + (bottom[0] - top[0]) * t),
                    int(top[1] + (bottom[1] - top[1]) * t),
                    int(top[2] + (bottom[2] - top[2]) * t),
                )
                pygame.draw.line(surf, color, (0, y), (WIDTH, y))
            self._grad_cache[key] = surf
        return surf

    def get_panel(self, w: int, h: int, color: Tuple[int, int, int, int] = PANEL_BG) -> pygame.Surface:
        key = (w, h, color)
        surf = self._panel_cache.get(key)
        if surf is None:
            surf = make_alpha_surface(w, h)
            surf.fill(color)
            self._panel_cache[key] = surf
        return surf

    def get_mist(self, sb: Tuple[int, int, int]) -> pygame.Surface:
        surf = self._mist_cache.get(sb)
        if surf is None:
            surf = make_alpha_surface(WIDTH, 130)
            for my in range(130):
                ma = int(84 * (1.0 - my / 130.0))
                pygame.draw.line(surf, (sb[0], sb[1], sb[2], ma), (0, my), (WIDTH, my))
            self._mist_cache[sb] = surf
        return surf

    def get_grade(self, key: str, rgba: Tuple[int, int, int, int]) -> pygame.Surface:
        surf = self._grade_cache.get(key)
        if surf is None:
            surf = make_alpha_surface(WIDTH, HEIGHT)
            surf.fill(rgba)
            self._grade_cache[key] = surf
        return surf

    def render_text_cached(self, text: str, font: pygame.font.Font, color: Tuple[int, int, int]) -> pygame.Surface:
        key = (id(font), text, color)
        img = self._text_cache.get(key)
        if img is None:
            if len(self._text_cache) > 600:
                self._text_cache.clear()
            img = font.render(text, True, color).convert_alpha()
            self._text_cache[key] = img
        return img

    def draw_text(self, text: str, font: pygame.font.Font, color, center: Tuple[int, int], shadow: bool = False):
        if shadow:
            sh = self.render_text_cached(text, font, (8, 12, 18))
            r = sh.get_rect(center=(center[0] + 2, center[1] + 2))
            self.canvas.blit(sh, r)
        img = self.render_text_cached(text, font, color)
        self.canvas.blit(img, img.get_rect(center=center))

    def rebuild_art_assets(self):
        global CURRENT_AA_LEVEL
        CURRENT_AA_LEVEL = AA_LEVELS[self.aa_idx]
        Art.aa_level = CURRENT_AA_LEVEL
        _ROT_CACHE.clear()
        _HI_RES_SOURCES.clear()
        self._cloud_cache.clear()
        self._sun_cache.clear()
        self._tree_cache.clear()
        Plane._shadow_cache.clear()
        self._glow_fire = Art.make_glow(28, (255, 168, 64))
        self._glow_white = Art.make_glow(16, (255, 248, 214))

        self.plane_sprites = {
            spec["id"]: Art.plane(spec["id"], spec["body"], spec["wing"], spec["accent"], is_enemy=False)
            for spec in PLANE_SPECS
        }
        self.shop_plane_sprites = {
            pid: progressive_downscale(
                spr, (int(spr.get_width() * 1.18), int(spr.get_height() * 1.18))
            )
            for pid, spr in self.plane_sprites.items()
        }
        self.ally_sprite = Art.plane("sparrow", (46, 112, 80), (72, 174, 118), YELLOW, is_enemy=False)
        self.ally_supply_sprite = Art.plane("valkyrie", (56, 108, 124), (88, 168, 186), GREEN, is_enemy=False)
        self.enemy_sprites = {
            "scout": Art.plane("raptor", (64, 72, 80), (98, 48, 52), RED, is_enemy=True),
            "fighter": Art.plane("sparrow", (74, 54, 46), (118, 62, 52), ORANGE, is_enemy=True),
            "bomber": Art.plane("valkyrie", (60, 36, 40), (102, 48, 54), RED, is_enemy=True),
            "boss": Art.boss_plane(),
        }
        self.player_turret_base = Art.turret_base(is_player=True)
        self.player_barrel = Art.barrel(is_player=True)
        self.snow_turret_base = Art.turret_base(is_player=True, snow=True)
        self.snow_barrel = Art.barrel(is_player=True, snow=True)
        self.enemy_turret_base = Art.turret_base(is_player=False)
        self.enemy_barrel = Art.barrel(is_player=False)

        # Refresh active entity sprite references if a match is running
        if hasattr(self, "player") and self.player is not None:
            if isinstance(self.player, Plane):
                self.player.image = self.plane_sprites[self.equipped_plane_id]
            elif isinstance(self.player, Turret):
                is_snow = (self.aa_biome_id == "snow")
                self.player.base_image = self.snow_turret_base if is_snow else self.player_turret_base
                self.player.barrel_image = self.snow_barrel if is_snow else self.player_barrel
        if hasattr(self, "enemies"):
            for e in self.enemies:
                if isinstance(e, Plane):
                    e.image = self.enemy_sprites.get(e.enemy_type, e.image)
                elif isinstance(e, Turret):
                    e.base_image = self.enemy_turret_base
                    e.barrel_image = self.enemy_barrel

    def set_aa_level(self, new_idx: int, toast: bool = True):
        self.aa_idx = int(clamp(new_idx, 0, len(AA_LEVELS) - 1))
        lvl = AA_LEVELS[self.aa_idx]
        self.rebuild_art_assets()
        if toast:
            self.show_toast(f"ANTI-ALIASING: {AA_DESCS[lvl]}", duration=110)
            self.sfx.play("click", self.sfx_enabled)

    def get_cloud_sprite(self, width: float, color: Tuple[int, int, int]) -> pygame.Surface:
        qw = max(60, int(round(width / 16.0) * 16))
        key = (qw, color)
        s = self._cloud_cache.get(key)
        if s is None:
            s = Art.make_cloud(qw, color)
            self._cloud_cache[key] = s
        return s

    def get_sun_sprite(self, btype: str, is_night: bool, sky_top: Tuple[int, int, int]) -> pygame.Surface:
        key = (btype, is_night, sky_top)
        s = self._sun_cache.get(key)
        if s is None:
            s = Art.make_sun_disc(btype, is_night, sky_top)
            self._sun_cache[key] = s
        return s

    def get_tree_sprite(self, btype: str, tree_col, tree_hi) -> pygame.Surface:
        key = (btype, tree_col, tree_hi)
        s = self._tree_cache.get(key)
        if s is None:
            s = Art.make_tree(btype, tree_col, tree_hi)
            self._tree_cache[key] = s
        return s

    def make_vignette(self) -> pygame.Surface:
        surf = make_alpha_surface(WIDTH, HEIGHT)
        for i in range(8):
            alpha = int((i ** 1.55) * 2.2)
            pad = (7 - i) * 38
            rect = pygame.Rect(-pad, -pad, WIDTH + pad * 2, HEIGHT + pad * 2)
            pygame.draw.rect(surf, (6, 10, 18, alpha), rect, width=26, border_radius=150)
        return surf

    # -----------------------------------------------------------------------
    # Resolution Management
    # -----------------------------------------------------------------------

    def apply_resolution(self, new_idx: int, toast: bool = True):
        self.resolution_idx = int(clamp(new_idx, 0, len(RESOLUTIONS) - 1))
        w, h = RESOLUTIONS[self.resolution_idx]
        if self.fullscreen:
            self.screen = pygame.display.set_mode((w, h), pygame.FULLSCREEN)
        else:
            self.screen = pygame.display.set_mode((w, h), pygame.RESIZABLE)
        if toast:
            self.show_toast(f"RESOLUTION: {w} x {h}", duration=90)
            self.sfx.play("click", self.sfx_enabled)

    def change_resolution(self, delta: int):
        new_idx = (self.resolution_idx + delta) % len(RESOLUTIONS)
        self.apply_resolution(new_idx, toast=True)

    def toggle_fullscreen(self):
        self.fullscreen = not self.fullscreen
        w, h = RESOLUTIONS[self.resolution_idx]
        if self.fullscreen:
            self.screen = pygame.display.set_mode((w, h), pygame.FULLSCREEN)
        else:
            self.screen = pygame.display.set_mode((w, h), pygame.RESIZABLE)

    def _present_rect(self) -> pygame.Rect:
        """Compute aspect-ratio-locked sharp display rectangle inside current window."""
        sw, sh = self.screen.get_width(), self.screen.get_height()
        if sw == WIDTH and sh == HEIGHT:
            return pygame.Rect(0, 0, WIDTH, HEIGHT)
        scale = min(sw / WIDTH, sh / HEIGHT)
        dw = max(1, int(round(WIDTH * scale)))
        dh = max(1, int(round(HEIGHT * scale)))
        return pygame.Rect((sw - dw) // 2, (sh - dh) // 2, dw, dh)

    def window_to_canvas(self, pos: Tuple[int, int]) -> Tuple[float, float]:
        rect = self._present_rect()
        vx = (pos[0] - rect.x) * WIDTH / max(1, rect.w)
        vy = (pos[1] - rect.y) * HEIGHT / max(1, rect.h)
        return (clamp(vx, 0, WIDTH), clamp(vy, 0, HEIGHT))

    # -----------------------------------------------------------------------
    # World Generation
    # -----------------------------------------------------------------------

    def make_world(self, spec: Dict):
        random.seed(spec.get("seed", 42))
        self.world_width = spec["length"]
        roughness = spec["roughness"]
        self.terrain.clear()
        self.far_ridge.clear()
        self.mid_ridge.clear()
        self.bg_skyline.clear()
        self.trees.clear()
        self.clouds.clear()
        self.buildings.clear()
        self.fuel_depots.clear()
        self.radars.clear()
        self.trains.clear()
        self.warships.clear()
        self.trucks.clear()
        self.sam_sites.clear()
        self.bunkers.clear()
        self.hangars.clear()
        self.turbines.clear()
        self.watchtowers.clear()
        self.oil_rigs.clear()
        self.ammo_crates.clear()
        self.craters.clear()
        self.bullet_marks.clear()

        btype = spec.get("biome_type", "town")
        y = GROUND_BASE
        for x in range(0, self.world_width + 40, 20):
            if x < 360 or x > self.world_width - 380:
                y = int(y + (GROUND_BASE - y) * 0.22)
            elif btype in ("sea", "arctic"):
                y = int(GROUND_BASE + 14 + math.sin(x * 0.015) * (8 if btype == "sea" else 14))
            elif btype in ("desert", "badlands"):
                amp = 42 if btype == "badlands" else 34
                y = int(clamp(GROUND_BASE + math.sin(x * 0.0042) * amp + math.sin(x * 0.011) * 12, HEIGHT - 215, HEIGHT - 102))
            elif btype in ("mountain", "volcano"):
                y = int(clamp(GROUND_BASE + math.sin(x * 0.0038) * 62 + random.randint(-roughness, roughness), HEIGHT - 290, HEIGHT - 96))
            elif btype == "wasteland":
                y = int(clamp(GROUND_BASE + math.sin(x * 0.007) * 20 + random.randint(-roughness // 2, roughness // 2), HEIGHT - 195, HEIGHT - 100))
            else:
                y = int(clamp(y + random.randint(-roughness, roughness), HEIGHT - 220, HEIGHT - 98))
            self.terrain.append((x, y))
            if btype != "sea" and 260 < x < self.world_width - 320 and random.random() < (0.28 if btype == "forest" else (0.045 if btype == "desert" else 0.075)):
                self.trees.append((x, y, random.randint(24, 54)))

        fy = HEIGHT - 265
        for x in range(0, max(WIDTH * 3, self.world_width // 4 + WIDTH) + 80, 40):
            fy = int(clamp(fy + random.randint(-18, 18), HEIGHT - 345, HEIGHT - 190))
            self.far_ridge.append((x, fy))

        my = HEIGHT - 208
        for x in range(0, max(WIDTH * 3, self.world_width // 2 + WIDTH) + 80, 32):
            my = int(clamp(my + random.randint(-14, 14), HEIGHT - 275, HEIGHT - 140))
            self.mid_ridge.append((x, my))

        sx = 0
        while sx < self.world_width * 0.55 + WIDTH:
            bw = random.randint(28, 72)
            bh = random.randint(52, 165) if random.random() < spec["city_density"] else random.randint(22, 55)
            self.bg_skyline.append((sx, bw, bh))
            sx += bw + random.randint(4, 18)

        for _ in range(16):
            self.clouds.append((
                random.uniform(0, WIDTH),
                random.uniform(40, 215),
                random.uniform(68, 165),
                random.uniform(0.12, 0.36),
            ))

    def populate_level_objects(self, spec: Dict):
        btype = spec.get("biome_type", "town")
        bx = 520 if btype not in ("sea", "forest") else self.world_width
        while bx < self.world_width - 540:
            if random.random() < spec["city_density"]:
                style = random.choices(["tower", "brick", "factory"], weights=[45, 35, 20])[0]
                bw = random.randint(46, 78) if style == "tower" else random.randint(56, 94)
                bh = random.randint(92, 165) if style == "tower" else random.randint(52, 92)
                gy = self.terrain_y_at(bx)
                self.buildings.append(Building(bx, gy, bw, bh, style, spec["window_col"]))
                bx += bw + random.randint(36, 95)
            else:
                bx += random.randint(150, 280)

        for _ in range(spec["fuel_depots"]):
            fx = random.uniform(760, self.world_width - 620)
            self.fuel_depots.append(FuelDepot(fx, self.terrain_y_at(fx)))

        for _ in range(spec["radars"]):
            rx = random.uniform(900, self.world_width - 650)
            self.radars.append(RadarTower(rx, self.terrain_y_at(rx)))

        for t in range(0 if btype == "sea" else spec["trains"]):
            min_x = 650 + t * (self.world_width * 0.42)
            max_x = min(self.world_width - 560, min_x + 2600)
            if max_x > min_x + 400:
                start = random.uniform(min_x + 200, max_x - 200)
                spd = random.choice([-1.9, 1.9]) * (1.0 + 0.1 * self.level)
                self.trains.append(Train(start, spd, self.terrain_y_at, min_x, max_x))

        if btype == "sea":
            ship_count = min(6, 2 + self.level // 6)
            usable = self.world_width - 1400
            step = usable / max(1, ship_count)
            for s in range(ship_count):
                sx = clamp(820 + s * step + random.uniform(-120, 120), 680, self.world_width - 580)
                if s == ship_count - 1 and self.level >= 4:
                    skind = "carrier"
                elif s % 2 == 1:
                    skind = "cruiser"
                else:
                    skind = "destroyer"
                s_min = max(560, sx - 520)
                s_max = min(self.world_width - 420, sx + 520)
                spd = random.choice([-0.85, 0.85]) * (0.75 if skind == "carrier" else 1.0)
                self.warships.append(Warship(sx, self.terrain_y_at(sx), skind, spd, s_min, s_max, difficulty=self.difficulty))
            # Offshore Oil Rigs in sea / arctic sectors
            rig_count = min(4, 1 + self.level // 8)
            for r_i in range(rig_count):
                rx = random.uniform(860, self.world_width - 680)
                self.oil_rigs.append(OilRig(rx, self.terrain_y_at(rx)))
        else:
            truck_count = min(6, 2 + self.level // 7)
            for _ in range(truck_count):
                tx = random.uniform(750, self.world_width - 560)
                t_min = max(480, tx - 380)
                t_max = min(self.world_width - 420, tx + 380)
                tspd = random.choice([-1.2, 1.2])
                self.trucks.append(Truck(tx, self.terrain_y_at(tx), tspd, t_min, t_max, difficulty=self.difficulty, icy=(btype in ("mountain", "arctic"))))

            # Populate extra tactical structures: Bunkers, SAM Sites, Hangars, Turbines, Watchtowers, Oil Rigs
            for _ in range(min(5, 2 + self.level // 8)):
                bx = random.uniform(840, self.world_width - 620)
                self.bunkers.append(Bunker(bx, self.terrain_y_at(bx), difficulty=self.difficulty))
            for _ in range(min(5, 1 + self.level // 6)):
                sx = random.uniform(960, self.world_width - 640)
                self.sam_sites.append(SAMSite(sx, self.terrain_y_at(sx), difficulty=self.difficulty))
            if btype in ("town", "cyber", "wasteland", "badlands", "desert"):
                for _ in range(min(4, 1 + self.level // 9)):
                    hx = random.uniform(900, self.world_width - 680)
                    self.hangars.append(Hangar(hx, self.terrain_y_at(hx)))
            if btype in ("town", "mountain", "arctic", "wasteland", "badlands"):
                for _ in range(min(6, 2 + self.level // 6)):
                    wx = random.uniform(720, self.world_width - 560)
                    self.turbines.append(WindTurbine(wx, self.terrain_y_at(wx)))
            if btype in ("town", "forest", "jungle", "cyber", "volcano"):
                for _ in range(min(5, 2 + self.level // 8)):
                    wtx = random.uniform(820, self.world_width - 600)
                    self.watchtowers.append(Watchtower(wtx, self.terrain_y_at(wtx)))
            if btype in ("wasteland", "volcano", "desert"):
                for _ in range(min(3, 1 + self.level // 10)):
                    ox = random.uniform(920, self.world_width - 680)
                    self.oil_rigs.append(OilRig(ox, self.terrain_y_at(ox)))

        # Ground resupply ammo crates (great risk-reward!)
        for _ in range(min(4, 1 + self.level // 10)):
            ax = random.uniform(1000, self.world_width - 800)
            self.ammo_crates.append(AmmoCrateGround(ax, self.terrain_y_at(ax)))

    def terrain_y_at(self, world_x: float) -> float:
        if self.infinite_world:
            btype = self.current_theme.get("biome_type", "town")
            if btype in ("sea", "arctic"):
                return float(GROUND_BASE + 14 + math.sin(world_x * 0.014) * (7.0 if btype == "sea" else 9.0))
            if btype == "desert":
                return float(GROUND_BASE + 8 + math.sin(world_x * 0.0028) * 18.0 + math.sin(world_x * 0.007) * 5.0)
            if btype in ("mountain", "volcano"):
                return float(GROUND_BASE + 4 + math.sin(world_x * 0.0024) * 26.0 + math.sin(world_x * 0.006) * 8.0)
            # Flat crisp road/deck for city, cyber, wasteland
            return float(GROUND_BASE + 6 + math.sin(world_x * 0.0018) * 6.0)
        if not self.terrain:
            return GROUND_BASE
        wx = clamp(world_x, 0, self.terrain[-1][0])
        idx = int(wx // 20)
        if idx >= len(self.terrain) - 1:
            return float(self.terrain[-1][1])
        x0, y0 = self.terrain[idx]
        x1, y1 = self.terrain[idx + 1]
        t = (wx - x0) / max(1, x1 - x0)
        return y0 + (y1 - y0) * t

    def is_level_unlocked(self, level_num: int) -> bool:
        """Mission progression lock: Sector 1 is open; Sector N requires Sector N-1 cleared."""
        if level_num <= 1:
            return True
        return (level_num - 1) in self.cleared_levels

    def highest_unlocked_level(self) -> int:
        for i in range(1, TOTAL_LEVELS + 1):
            if not self.is_level_unlocked(i):
                return max(1, i - 1)
        return TOTAL_LEVELS

    def get_plane_spec(self, plane_id: str) -> Dict:
        for spec in PLANE_SPECS:
            if spec["id"] == plane_id:
                return spec
        return PLANE_SPECS[0]

    def upgrade_cost(self, key: str) -> int:
        return 120 + self.upgrades[key] * 140

    def try_buy_or_equip_plane(self, idx: int):
        spec = PLANE_SPECS[idx]
        pid = spec["id"]
        if pid in self.owned_planes:
            self.equipped_plane_id = pid
            self.show_shop_feedback(f"EQUIPPED {spec['name']}")
            self.save_game()
        elif self.credits >= spec["cost"]:
            self.credits -= spec["cost"]
            self.owned_planes.add(pid)
            self.equipped_plane_id = pid
            self.show_shop_feedback(f"PURCHASED & EQUIPPED {spec['name']}")
            self.save_game()
        else:
            self.show_shop_feedback(f"NEED ${spec['cost'] - self.credits} MORE CREDITS")

    def try_buy_upgrade(self, key: str):
        lvl = self.upgrades[key]
        if lvl >= self.max_upgrade_level:
            self.show_shop_feedback(f"{key.upper()} ALREADY MAXED")
            return
        cost = self.upgrade_cost(key)
        if self.credits >= cost:
            self.credits -= cost
            self.upgrades[key] += 1
            self.show_shop_feedback(f"UPGRADED {key.upper()} TO LV {self.upgrades[key]}")
            self.save_game()
        else:
            self.show_shop_feedback(f"NEED ${cost - self.credits} MORE CREDITS")

    def show_shop_feedback(self, msg: str):
        self.sfx.play("click", self.sfx_enabled)
        self.shop_feedback = msg
        self.shop_feedback_timer = 110

    def reset(self, mode: str, keep_campaign: bool = False):
        self.last_mode = mode
        if not keep_campaign:
            self.score = 0
            if mode == "AA":
                self.wave = 1

        self.camera_x = 0.0
        self.camera_y = 0.0
        self.shake = 0.0
        self.bullets.clear()
        self.particles.clear()
        self.enemies.clear()
        self.allies.clear()
        self.crates.clear()
        self.level_kills = 0
        self.strike_air_kills = 0
        self.strike_ground_kills = 0
        self.support_cooldown = 0
        self.support_timer = 320
        self.banner_timer = 135
        self.spawn_timer = 40

        self.infinite_world = (mode == "AA")
        if mode == "PILOT":
            self.selected_level_idx = int(clamp(self.level - 1, 0, len(LEVEL_SPECS) - 1))
            spec = LEVEL_SPECS[self.selected_level_idx]
            self.current_theme = spec
            self.background = self.get_gradient(spec["sky_top"], spec["sky_bottom"])
            self.make_world(spec)
            self.populate_level_objects(spec)

            plane_spec = self.get_plane_spec(self.equipped_plane_id)
            start_x = 220.0
            start_y = min(255.0, self.terrain_y_at(start_x) - 195)
            self.player = Plane(
                start_x, start_y,
                self.plane_sprites[self.equipped_plane_id],
                player=True,
                difficulty=self.difficulty,
                spec=plane_spec,
                upgrades=self.upgrades,
            )
            self.player.keybinds = self.keybinds

            turret_count = spec["turrets"] + (self.difficulty - 1)
            usable = self.world_width - 1350
            spacing = usable / max(1, turret_count)
            for i in range(turret_count):
                tx = clamp(780 + i * spacing + random.uniform(-110, 110), 700, self.world_width - 520)
                ty = self.terrain_y_at(tx)
                self.enemies.append(Turret(tx, ty, self.enemy_turret_base, self.enemy_barrel, player=False, difficulty=self.difficulty))

            for _ in range(spec["patrols"]):
                px = random.uniform(1350, self.world_width - 700)
                py = random.uniform(90, 285)
                etype = random.choice(["scout", "fighter", "bomber"]) if self.level >= 3 else "fighter"
                self.enemies.append(
                    Plane(px, py, self.enemy_sprites[etype], player=False, direction=-1, difficulty=self.difficulty, enemy_type=etype)
                )
            if self.level % 5 == 0:
                self.spawn_boss(near_x=self.world_width * 0.65)
        elif mode == "STRIKE":
            spec = dict(LEVEL_SPECS[(self.wave - 1) % len(LEVEL_SPECS)])
            spec["length"] = 5600
            spec["city_density"] = 0.72
            spec["fuel_depots"] = 5
            spec["radars"] = 3
            spec["trains"] = 1
            self.current_theme = spec
            self.background = self.get_gradient(spec["sky_top"], spec["sky_bottom"])
            self.make_world(spec)
            self.populate_level_objects(spec)

            plane_spec = self.get_plane_spec(self.equipped_plane_id)
            start_x = 320.0
            start_y = 220.0
            self.player = Plane(
                start_x, start_y,
                self.plane_sprites[self.equipped_plane_id],
                player=True,
                difficulty=self.difficulty,
                spec=plane_spec,
                upgrades=self.upgrades,
            )
            self.player.keybinds = self.keybinds
            for i in range(2):
                wx = start_x - 120 - i * 85
                wy = 160 + i * 95
                self.allies.append(Plane(wx, wy, self.ally_sprite, player=False, direction=1, difficulty=self.difficulty, enemy_type="fighter", ally=True))
            for _ in range(4 + self.difficulty):
                ex = random.uniform(1100, self.world_width - 600)
                ey = random.randint(80, 290)
                etype = random.choices(["scout", "fighter", "bomber"], weights=[35, 45, 20])[0]
                self.enemies.append(Plane(ex, ey, self.enemy_sprites[etype], player=False, direction=-1, difficulty=self.difficulty, enemy_type=etype))
        else:
            aa_spec = AA_BIOMES[self.selected_aa_biome_idx]
            self.aa_biome_id = aa_spec["id"]
            self.aa_carrier = None
            pal = dict(BIOME_PALETTES[aa_spec["palette_idx"]])
            pal["length"] = 8000
            pal["roughness"] = 6
            pal["city_density"] = 0.85 if self.aa_biome_id in ("city", "cyber") else 0.40
            pal["seed"] = 777 + self.selected_aa_biome_idx * 91
            self.current_theme = pal
            self.background = self.get_gradient(pal["sky_top"], pal["sky_bottom"])
            self.make_world(pal)
            # Unlimited world bounds for AA Defense
            INF = 1e12
            self.world_width = INF

            if self.aa_biome_id == "snow":
                tk = Truck(0.0, self.terrain_y_at(0.0), 0.0, -INF, INF, difficulty=1, icy=True)
                self.trucks.append(tk)
                self.aa_carrier = tk
                self.player = Turret(tk.x, tk.y - 22, self.snow_turret_base, self.snow_barrel, player=True, difficulty=self.difficulty)
                self.player.max_hp = 140
                self.player.hp = 140
            elif self.aa_biome_id == "desert":
                tr = Train(0.0, 0.0, self.terrain_y_at, -INF, INF)
                self.trains.append(tr)
                self.aa_carrier = tr
                self.player = Turret(tr.cars[1].x, tr.cars[1].y - 34, self.player_turret_base, self.player_barrel, player=True, difficulty=self.difficulty)
                self.player.max_hp = 145
                self.player.hp = 145
            elif self.aa_biome_id == "sea":
                ws = Warship(0.0, self.terrain_y_at(0.0), "cruiser", 0.0, -INF, INF, difficulty=1)
                self.warships.append(ws)
                self.aa_carrier = ws
                self.player = Turret(ws.x, ws.y - ws.h, self.player_turret_base, self.player_barrel, player=True, difficulty=self.difficulty)
                self.player.max_hp = 160
                self.player.hp = 160
            elif self.aa_biome_id == "arctic":
                ws = Warship(0.0, self.terrain_y_at(0.0), "cruiser", 0.0, -INF, INF, difficulty=1)
                self.warships.append(ws)
                self.aa_carrier = ws
                self.player = Turret(ws.x, ws.y - ws.h, self.snow_turret_base, self.snow_barrel, player=True, difficulty=self.difficulty)
                self.player.max_hp = 165
                self.player.hp = 165
            elif self.aa_biome_id == "volcano":
                tk = Truck(0.0, self.terrain_y_at(0.0), 0.0, -INF, INF, difficulty=1, icy=False)
                self.trucks.append(tk)
                self.aa_carrier = tk
                self.player = Turret(tk.x, tk.y - 22, self.player_turret_base, self.player_barrel, player=True, difficulty=self.difficulty)
                self.player.max_hp = 145
                self.player.hp = 145
            elif self.aa_biome_id == "cyber":
                tk = Truck(0.0, self.terrain_y_at(0.0), 0.0, -INF, INF, difficulty=1, icy=False)
                self.trucks.append(tk)
                self.aa_carrier = tk
                self.player = Turret(tk.x, tk.y - 22, self.player_turret_base, self.player_barrel, player=True, difficulty=self.difficulty)
                self.player.max_hp = 140
                self.player.hp = 140
            elif self.aa_biome_id == "wasteland":
                tk = Truck(0.0, self.terrain_y_at(0.0), 0.0, -INF, INF, difficulty=1, icy=False)
                self.trucks.append(tk)
                self.aa_carrier = tk
                self.player = Turret(tk.x, tk.y - 22, self.player_turret_base, self.player_barrel, player=True, difficulty=self.difficulty)
                self.player.max_hp = 140
                self.player.hp = 140
            else:
                tk = Truck(0.0, self.terrain_y_at(0.0), 0.0, -INF, INF, difficulty=1, icy=False)
                self.trucks.append(tk)
                self.aa_carrier = tk
                self.player = Turret(tk.x, tk.y - 22, self.player_turret_base, self.player_barrel, player=True, difficulty=self.difficulty)
                self.player.max_hp = 130
                self.player.hp = 130
            self.player.carrier_vx = 0.0
            self.camera_x = self.player.x - WIDTH * 0.45

            self.spawn_enemy_plane()
            self.spawn_enemy_plane()
            self.spawn_friendly_support()

        self.state = "PLAY_" + mode
        pygame.mouse.set_visible(mode != "AA")

    def spawn_enemy_plane(self):
        direction = random.choice([-1, 1])
        x = (self.camera_x - 85) if direction > 0 else (self.camera_x + WIDTH + 85)
        y = random.randint(85, 295)
        etype = random.choices(["scout", "fighter", "bomber"], weights=[35, 45, 20])[0]
        self.enemies.append(
            Plane(x, y, self.enemy_sprites[etype], player=False, direction=direction,
                  difficulty=self.difficulty + (self.wave // 3), enemy_type=etype)
        )

    def spawn_boss(self, near_x: Optional[float] = None):
        x = near_x if near_x is not None else self.camera_x + WIDTH + 120
        boss = Plane(x, 145, self.enemy_sprites["boss"], player=False, direction=-1, difficulty=self.difficulty, enemy_type="boss")
        self.enemies.append(boss)
        self.sfx.play("alarm", self.sfx_enabled)
        self.show_toast("WARNING: BOSS DREADNOUGHT INBOUND!", duration=150)

    def spawn_friendly_support(self, drop_supply: bool = True):
        direction = random.choice([-1, 1])
        x = (self.camera_x - 95) if direction > 0 else (self.camera_x + WIDTH + 95)
        y = random.randint(95, 195)
        self.allies.append(
            Plane(x, y, self.ally_sprite, player=False, direction=direction, difficulty=self.difficulty, enemy_type="fighter", ally=True)
        )
        if drop_supply:
            sx = (self.camera_x - 150) if direction > 0 else (self.camera_x + WIDTH + 150)
            self.allies.append(
                Plane(sx, random.randint(110, 165), self.ally_supply_sprite, player=False, direction=direction, difficulty=self.difficulty, enemy_type="bomber", ally=True)
            )
            self.support_cooldown = 720

    def spawn_particles(self, x: float, y: float, kind: str, amount: int):
        for _ in range(amount):
            self.particles.append(Particle(x, y, kind))

    def all_missile_candidates(self) -> List:
        """Pure read-only query of lockable targets (no simulation side effects)."""
        cands: List = list(self.enemies)
        for fd in self.fuel_depots:
            if fd.alive:
                cands.append(fd)
        for rd in self.radars:
            if rd.alive:
                cands.append(rd)
        for tr in self.trains:
            for car in tr.cars:
                if car.alive:
                    cands.append(car)
        for ws in self.warships:
            if ws.alive:
                cands.append(ws)
        for tk in self.trucks:
            if tk.alive:
                cands.append(tk)
        for ss in self.sam_sites:
            if ss.alive:
                cands.append(ss)
        for bk in self.bunkers:
            if bk.alive:
                cands.append(bk)
        for hg in self.hangars:
            if hg.alive:
                cands.append(hg)
        for or_obj in self.oil_rigs:
            if or_obj.alive:
                cands.append(or_obj)
        for wt in self.watchtowers:
            if wt.alive:
                cands.append(wt)
        return cands

    def find_missile_target(self):
        if not self.player:
            return None
        best = None
        best_dist = 980.0
        for obj in self.all_missile_candidates():
            oy = obj.center_y if hasattr(obj, "center_y") else obj.y
            dist = math.hypot(obj.x - self.player.x, oy - self.player.y)
            if dist < best_dist:
                best_dist = dist
                best = obj
        return best

    # -----------------------------------------------------------------------
    # Input Handling
    # -----------------------------------------------------------------------

    def handle_events(self):
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                self.save_game()
                self.running = False
            elif event.type == pygame.VIDEORESIZE and not self.fullscreen:
                self.screen = pygame.display.set_mode(event.size, pygame.RESIZABLE)
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                mx, my = self.window_to_canvas(event.pos)
                if self.state == "SETTINGS":
                    for rect, action in self.clickable_rects:
                        if rect.collidepoint(mx, my):
                            if action == "set:res_dec":
                                self.change_resolution(-1)
                            elif action == "set:res_inc":
                                self.change_resolution(1)
                            elif action.startswith("set:aa:"):
                                self.set_aa_level(int(action.split(":")[2]), toast=True)
                            elif action == "set:scale_filter":
                                self.scale_filter = "SMOOTH" if self.scale_filter == "SHARP" else "SHARP"
                                self.sfx.play("click", self.sfx_enabled)
                            elif action == "set:fullscreen":
                                self.toggle_fullscreen()
                            elif action == "set:difficulty":
                                self.difficulty = (self.difficulty % 3) + 1
                            elif action == "set:shake":
                                self.screen_shake_enabled = not self.screen_shake_enabled
                            elif action == "set:weather":
                                self.weather_enabled = not self.weather_enabled
                            elif action == "set:fps":
                                self.show_fps = not self.show_fps
                            elif action == "set:sfx":
                                self.sfx_enabled = not self.sfx_enabled
                            elif action == "set:graphics":
                                order = ["NORMAL", "HIGH", "HDR"]
                                self.graphics_mode = order[(order.index(self.graphics_mode) + 1) % 3]
                            elif action == "set:keybinds":
                                self.rebinding_action = None
                                self.state = "KEYBINDS"
                            elif action == "set:back":
                                self.state = self.paused_from_state if self.paused_from_state else "MENU"
                            break
                elif self.state == "KEYBINDS":
                    for rect, action in self.clickable_rects:
                        if rect.collidepoint(mx, my):
                            if action == "kb:reset":
                                self.keybinds = dict(self.default_keybinds)
                                self.rebinding_action = None
                            elif action == "kb:back":
                                self.rebinding_action = None
                                self.state = "SETTINGS"
                            elif action.startswith("kb:"):
                                self.rebinding_action = action.split(":")[1]
                            break
                elif self.state == "PAUSED":
                    for rect, action in self.clickable_rects:
                        if rect.collidepoint(mx, my):
                            if action == "pause:resume":
                                self.state = self.paused_from_state or "MENU"
                                self.paused_from_state = None
                                if self.state == "PLAY_AA":
                                    pygame.mouse.set_visible(False)
                            elif action == "pause:settings":
                                self.state = "SETTINGS"
                            elif action == "pause:menu":
                                self.paused_from_state = None
                                self.state = "MENU"
                            break
                elif self.state == "AA_BIOME_SELECT":
                    for rect, action in self.clickable_rects:
                        if rect.collidepoint(mx, my) and action.startswith("aab:"):
                            idx = int(action.split(":")[1])
                            if idx == self.selected_aa_biome_idx:
                                self.reset("AA")
                            else:
                                self.selected_aa_biome_idx = idx
                            break
                elif self.state == "SHOP":
                    for rect, action in self.clickable_rects:
                        if rect.collidepoint(mx, my):
                            if action.startswith("plane:"):
                                idx = int(action.split(":")[1])
                                self.selected_plane_idx = idx
                                self.try_buy_or_equip_plane(idx)
                            elif action.startswith("upg:"):
                                self.try_buy_upgrade(action.split(":")[1])
                            break
                elif self.state == "LEVEL_SELECT":
                    for rect, action in self.clickable_rects:
                        if rect.collidepoint(mx, my):
                            if action == "page:prev":
                                self.level_page = max(0, self.level_page - 1)
                                self.selected_level_idx = self.level_page * LEVELS_PER_PAGE
                                self.level = self.selected_level_idx + 1
                            elif action == "page:next":
                                max_page = (len(LEVEL_SPECS) - 1) // LEVELS_PER_PAGE
                                self.level_page = min(max_page, self.level_page + 1)
                                self.selected_level_idx = self.level_page * LEVELS_PER_PAGE
                                self.level = self.selected_level_idx + 1
                            elif action.startswith("lvl:"):
                                idx = int(action.split(":")[1])
                                target_lvl = idx + 1
                                if not self.is_level_unlocked(target_lvl):
                                    self.sfx.play("alarm", self.sfx_enabled)
                                    self.show_toast(f"LOCKED! CLEAR SECTOR {target_lvl - 1} FIRST", duration=120)
                                elif idx == self.selected_level_idx:
                                    self.level = target_lvl
                                    self.reset("PILOT", keep_campaign=False)
                                else:
                                    self.selected_level_idx = idx
                                    self.level = target_lvl
                            break
            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_F5:
                    self.save_game()
                    continue
                if self.state == "LOGO":
                    self.state = "MENU"
                elif self.state == "MENU":
                    if event.key == pygame.K_RETURN:
                        self.state = "MISSION_SELECT"
                    elif event.key == pygame.K_l:
                        self.state = "LEVEL_SELECT"
                    elif event.key == pygame.K_h:
                        self.state = "SHOP"
                    elif event.key == pygame.K_s:
                        self.state = "SETTINGS"
                    elif event.key == pygame.K_ESCAPE:
                        self.save_game()
                        self.running = False
                elif self.state == "KEYBINDS":
                    if self.rebinding_action:
                        if event.key != pygame.K_ESCAPE:
                            self.keybinds[self.rebinding_action] = event.key
                        self.rebinding_action = None
                    elif event.key == pygame.K_ESCAPE:
                        self.state = "SETTINGS"
                elif self.state == "SETTINGS":
                    if event.key == pygame.K_ESCAPE:
                        self.state = self.paused_from_state if self.paused_from_state else "MENU"
                    elif event.key in (pygame.K_LEFT, pygame.K_LEFTBRACKET):
                        self.change_resolution(-1)
                    elif event.key in (pygame.K_RIGHT, pygame.K_RIGHTBRACKET):
                        self.change_resolution(1)
                    elif event.key == pygame.K_k:
                        self.rebinding_action = None
                        self.state = "KEYBINDS"
                    elif event.key == pygame.K_a:
                        self.set_aa_level((self.aa_idx + 1) % len(AA_LEVELS), toast=True)
                    elif event.key == pygame.K_g:
                        order = ["NORMAL", "HIGH", "HDR"]
                        self.graphics_mode = order[(order.index(self.graphics_mode) + 1) % 3]
                    elif event.key == pygame.K_f:
                        self.toggle_fullscreen()
                    elif event.key in (pygame.K_PLUS, pygame.K_EQUALS, pygame.K_KP_PLUS):
                        self.difficulty = min(3, self.difficulty + 1)
                    elif event.key in (pygame.K_MINUS, pygame.K_KP_MINUS):
                        self.difficulty = max(1, self.difficulty - 1)
                elif self.state == "PAUSED":
                    if event.key in (pygame.K_ESCAPE, self.keybinds["pause"]):
                        self.state = self.paused_from_state or "MENU"
                        self.paused_from_state = None
                        if self.state == "PLAY_AA":
                            pygame.mouse.set_visible(False)
                    elif event.key == pygame.K_s:
                        self.state = "SETTINGS"
                    elif event.key == pygame.K_m:
                        self.paused_from_state = None
                        self.state = "MENU"
                elif self.state == "AA_BIOME_SELECT":
                    if event.key == pygame.K_ESCAPE:
                        self.state = "MISSION_SELECT"
                    elif event.key == pygame.K_LEFT:
                        self.selected_aa_biome_idx = (self.selected_aa_biome_idx - 1) % len(AA_BIOMES)
                    elif event.key == pygame.K_RIGHT:
                        self.selected_aa_biome_idx = (self.selected_aa_biome_idx + 1) % len(AA_BIOMES)
                    elif event.key in (pygame.K_1, pygame.K_2, pygame.K_3, pygame.K_4, pygame.K_5, pygame.K_6, pygame.K_7, pygame.K_8):
                        kidx = event.key - pygame.K_1
                        if kidx < len(AA_BIOMES):
                            self.selected_aa_biome_idx = kidx
                    elif event.key == pygame.K_RETURN:
                        self.reset("AA")
                elif self.state == "MISSION_SELECT":
                    if event.key == pygame.K_1:
                        self.state = "LEVEL_SELECT"
                    elif event.key == pygame.K_2:
                        self.state = "AA_BIOME_SELECT"
                    elif event.key == pygame.K_3:
                        self.reset("STRIKE")
                    elif event.key == pygame.K_h:
                        self.state = "SHOP"
                    elif event.key == pygame.K_ESCAPE:
                        self.state = "MENU"
                elif self.state == "LEVEL_SELECT":
                    max_page = (len(LEVEL_SPECS) - 1) // LEVELS_PER_PAGE
                    if event.key == pygame.K_ESCAPE:
                        self.state = "MISSION_SELECT"
                    elif event.key == pygame.K_h:
                        self.state = "SHOP"
                    elif event.key == pygame.K_LEFT:
                        self.selected_level_idx = (self.selected_level_idx - 1) % len(LEVEL_SPECS)
                        self.level_page = self.selected_level_idx // LEVELS_PER_PAGE
                        self.level = self.selected_level_idx + 1
                    elif event.key == pygame.K_RIGHT:
                        self.selected_level_idx = (self.selected_level_idx + 1) % len(LEVEL_SPECS)
                        self.level_page = self.selected_level_idx // LEVELS_PER_PAGE
                        self.level = self.selected_level_idx + 1
                    elif event.key in (pygame.K_PAGEUP, pygame.K_UP):
                        self.level_page = max(0, self.level_page - 1)
                        self.selected_level_idx = self.level_page * LEVELS_PER_PAGE
                        self.level = self.selected_level_idx + 1
                    elif event.key in (pygame.K_PAGEDOWN, pygame.K_DOWN):
                        self.level_page = min(max_page, self.level_page + 1)
                        self.selected_level_idx = self.level_page * LEVELS_PER_PAGE
                        self.level = self.selected_level_idx + 1
                    elif event.key in (pygame.K_1, pygame.K_2, pygame.K_3, pygame.K_4, pygame.K_5):
                        idx = self.level_page * LEVELS_PER_PAGE + (event.key - pygame.K_1)
                        if idx < len(LEVEL_SPECS):
                            self.selected_level_idx = idx
                            self.level = idx + 1
                    elif event.key == pygame.K_RETURN:
                        target_lvl = self.selected_level_idx + 1
                        if not self.is_level_unlocked(target_lvl):
                            self.sfx.play("alarm", self.sfx_enabled)
                            self.show_toast(f"LOCKED! CLEAR SECTOR {target_lvl - 1} FIRST", duration=120)
                        else:
                            self.level = target_lvl
                            self.reset("PILOT", keep_campaign=False)
                elif self.state == "SHOP":
                    if event.key == pygame.K_ESCAPE:
                        self.state = "LEVEL_SELECT"
                    elif event.key in (pygame.K_1, pygame.K_2, pygame.K_3, pygame.K_4, pygame.K_5, pygame.K_6):
                        self.selected_plane_idx = event.key - pygame.K_1
                    elif event.key == pygame.K_LEFT:
                        self.selected_plane_idx = (self.selected_plane_idx - 1) % len(PLANE_SPECS)
                    elif event.key == pygame.K_RIGHT:
                        self.selected_plane_idx = (self.selected_plane_idx + 1) % len(PLANE_SPECS)
                    elif event.key == pygame.K_RETURN:
                        self.try_buy_or_equip_plane(self.selected_plane_idx)
                    elif event.key == pygame.K_q:
                        self.try_buy_upgrade("armor")
                    elif event.key == pygame.K_e:
                        self.try_buy_upgrade("cannon")
                    elif event.key == pygame.K_r:
                        self.try_buy_upgrade("bombs")
                    elif event.key == pygame.K_t:
                        self.try_buy_upgrade("missiles")
                elif self.state in ("PLAY_PILOT", "PLAY_STRIKE"):
                    if event.key == pygame.K_ESCAPE:
                        self.state = "LEVEL_SELECT" if self.state == "PLAY_PILOT" else "MISSION_SELECT"
                        pygame.mouse.set_visible(True)
                    elif event.key == self.keybinds["pause"]:
                        self.paused_from_state = self.state
                        self.state = "PAUSED"
                        pygame.mouse.set_visible(True)
                    elif event.key == self.keybinds["bomb"]:
                        bomb = self.player.drop_bomb()
                        if bomb:
                            self.bullets.append(bomb)
                            self.sfx.play("bomb_drop", self.sfx_enabled)
                    elif event.key == self.keybinds["missile"]:
                        target = self.find_missile_target()
                        missile = self.player.fire_missile(target)
                        if missile:
                            self.bullets.append(missile)
                            self.sfx.play("missile", self.sfx_enabled)
                            self.shake = max(self.shake, 2.5)
                    elif event.key == self.keybinds["flares"]:
                        if self.player.flares > 0 and self.player.flare_cooldown <= 0:
                            self.player.flares -= 1
                            self.player.flare_cooldown = 90
                            self.sfx.play("flare", self.sfx_enabled)
                            self.spawn_particles(self.player.x, self.player.y, "fire", 14)
                            self.particles.append(Particle(self.player.x, self.player.y, "ring"))
                            for b in self.bullets[:]:
                                if b.owner == "enemy" and math.hypot(b.x - self.player.x, b.y - self.player.y) < 220:
                                    self.bullets.remove(b)
                                    self.spawn_particles(b.x, b.y, "fire", 4)
                    elif event.key == self.keybinds["repair"]:
                        if self.player.repair_kits > 0 and self.player.hp < self.player.max_hp:
                            self.player.repair_kits -= 1
                            self.player.hp = min(self.player.max_hp, self.player.hp + 45)
                            self.sfx.play("win", self.sfx_enabled)
                            self.particles.append(Particle(self.player.x, self.player.y, "ring"))
                elif self.state == "PLAY_AA":
                    if event.key == pygame.K_ESCAPE:
                        self.state = "MENU"
                        pygame.mouse.set_visible(True)
                    elif event.key == self.keybinds["pause"]:
                        self.paused_from_state = self.state
                        self.state = "PAUSED"
                        pygame.mouse.set_visible(True)
                    elif event.key == self.keybinds["support"] and self.support_cooldown <= 0:
                        self.spawn_friendly_support(drop_supply=True)
                elif self.state == "LEVEL_COMPLETE":
                    if event.key == pygame.K_RETURN:
                        self.level = min(len(LEVEL_SPECS), self.level + 1)
                        self.reset("PILOT", keep_campaign=True)
                    elif event.key == pygame.K_l:
                        self.state = "LEVEL_SELECT"
                    elif event.key == pygame.K_h:
                        self.state = "SHOP"
                    elif event.key == pygame.K_ESCAPE:
                        self.state = "MENU"
                elif self.state == "CAMPAIGN_WIN":
                    if event.key == pygame.K_RETURN:
                        self.level = 1
                        self.reset("PILOT", keep_campaign=False)
                    elif event.key == pygame.K_l:
                        self.state = "LEVEL_SELECT"
                    elif event.key == pygame.K_h:
                        self.state = "SHOP"
                    elif event.key == pygame.K_ESCAPE:
                        self.state = "MENU"
                elif self.state == "GAMEOVER":
                    if event.key == pygame.K_ESCAPE:
                        self.state = "MENU"
                        pygame.mouse.set_visible(True)
                    elif event.key == pygame.K_l:
                        self.state = "LEVEL_SELECT"
                        pygame.mouse.set_visible(True)
                    elif event.key == pygame.K_h:
                        self.state = "SHOP"
                        pygame.mouse.set_visible(True)
                    elif event.key == pygame.K_RETURN:
                        self.reset(self.last_mode, keep_campaign=(self.last_mode == "PILOT"))

    def show_toast(self, msg: str, duration: int = 110):
        self.toast_msg = msg
        self.toast_timer = duration

    # -----------------------------------------------------------------------
    # Save / Load
    # -----------------------------------------------------------------------

    def save_game(self):
        try:
            os.makedirs(SAVE_DIR, exist_ok=True)
            data = {
                "credits": self.credits,
                "owned_planes": sorted(list(self.owned_planes)),
                "equipped_plane_id": self.equipped_plane_id,
                "upgrades": self.upgrades,
                "cleared_levels": sorted(list(self.cleared_levels)),
                "level": self.level,
                "score": self.score,
                "difficulty": self.difficulty,
                "graphics_mode": self.graphics_mode,
                "resolution_idx": self.resolution_idx,
                "aa_idx": self.aa_idx,
                "scale_filter": self.scale_filter,
                "screen_shake_enabled": self.screen_shake_enabled,
                "weather_enabled": self.weather_enabled,
                "show_fps": self.show_fps,
                "sfx_enabled": self.sfx_enabled,
                "keybinds": self.keybinds,
            }
            with open(SAVE_FILE, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
            self.show_toast("GAME SAVED (/save)")
        except Exception:
            self.show_toast("SAVE FAILED")

    def load_game(self):
        if not os.path.exists(SAVE_FILE):
            return
        try:
            with open(SAVE_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            self.credits = int(data.get("credits", self.credits))
            valid_ids = {p["id"] for p in PLANE_SPECS}
            owned = set(data.get("owned_planes", ["sparrow"])) & valid_ids
            self.owned_planes = owned if owned else {"sparrow"}
            eq = data.get("equipped_plane_id", "sparrow")
            self.equipped_plane_id = eq if eq in self.owned_planes else "sparrow"
            upg = data.get("upgrades", {})
            for k in self.upgrades:
                self.upgrades[k] = int(clamp(upg.get(k, 0), 0, self.max_upgrade_level))
            self.cleared_levels = set(int(x) for x in data.get("cleared_levels", []) if 1 <= int(x) <= TOTAL_LEVELS)
            loaded_lvl = int(clamp(data.get("level", 1), 1, TOTAL_LEVELS))
            if not self.is_level_unlocked(loaded_lvl):
                loaded_lvl = self.highest_unlocked_level()
            self.level = loaded_lvl
            self.selected_level_idx = self.level - 1
            self.level_page = self.selected_level_idx // LEVELS_PER_PAGE
            self.score = int(data.get("score", 0))
            self.difficulty = int(clamp(data.get("difficulty", 1), 1, 3))
            gfx = data.get("graphics_mode", "HIGH")
            if gfx in ("NORMAL", "HIGH", "HDR"):
                self.graphics_mode = gfx
            sf = data.get("scale_filter", "SMOOTH")
            if sf in ("SHARP", "SMOOTH"):
                self.scale_filter = sf
            loaded_aa = int(clamp(data.get("aa_idx", DEFAULT_AA_IDX), 0, len(AA_LEVELS) - 1))
            if loaded_aa != self.aa_idx:
                self.set_aa_level(loaded_aa, toast=False)
            res_idx = int(clamp(data.get("resolution_idx", DEFAULT_RESOLUTION_IDX), 0, len(RESOLUTIONS) - 1))
            if res_idx != self.resolution_idx:
                self.apply_resolution(res_idx, toast=False)
            self.screen_shake_enabled = bool(data.get("screen_shake_enabled", True))
            self.weather_enabled = bool(data.get("weather_enabled", True))
            self.show_fps = bool(data.get("show_fps", False))
            self.sfx_enabled = bool(data.get("sfx_enabled", True))
            kb = data.get("keybinds", {})
            for k in self.default_keybinds:
                if k in kb and isinstance(kb[k], int):
                    self.keybinds[k] = kb[k]
            self.show_toast("SAVE LOADED")
        except Exception:
            pass

    # -----------------------------------------------------------------------
    # Combat & Destruction
    # -----------------------------------------------------------------------

    def carve_crater(self, world_x: float, radius: float = 38.0, depth: float = 16.0):
        if self.current_theme.get("biome_type") in ("sea", "arctic"):
            return
        for i, (tx, ty) in enumerate(self.terrain):
            dist = abs(tx - world_x)
            if dist < radius:
                dip = depth * math.cos((dist / radius) * (math.pi / 2))
                self.terrain[i] = (tx, int(min(HEIGHT - 36, ty + dip)))
        self.craters.append((world_x, self.terrain_y_at(world_x), radius))

    def explode(self, x: float, y: float, big: bool = False, bomb: bool = False):
        self.sfx.play("explosion" if (big or bomb) else "hit", self.sfx_enabled)
        self.particles.append(Particle(x, y, "ring"))
        if bomb:
            r2 = Particle(x, y, "ring")
            r2.size = 18.0
            r2.life = r2.max_life = 28
            self.particles.append(r2)
            self.spawn_particles(x, y, "fire", 42)
            self.spawn_particles(x, y, "smoke", 18)
            self.spawn_particles(x, y, "rubble", 16)
            self.spawn_particles(x, y, "debris", 18)
            self.shake = max(self.shake, 14.5)
            # Blast wave intercepts nearby enemy projectiles!
            for ob in self.bullets[:]:
                if ob.owner == "enemy" and math.hypot(ob.x - x, ob.y - y) <= 210:
                    self.bullets.remove(ob)
                    self.spawn_particles(ob.x, ob.y, "fire", 3)
            return
        self.spawn_particles(x, y, "fire", 24 if big else 8)
        self.spawn_particles(x, y, "smoke", 10 if big else 3)
        if big:
            self.spawn_particles(x, y, "debris", 12)
            self.shake = max(self.shake, 9.5)
        else:
            self.shake = max(self.shake, 2.8)

    def apply_splash_damage(self, x: float, y: float, radius: float, damage: int, owner: str):
        if owner == "player":
            for enemy in self.enemies[:]:
                ty = enemy.center_y if hasattr(enemy, "center_y") else enemy.y
                dist = math.hypot(enemy.x - x, ty - y)
                if dist <= radius:
                    falloff = 1.0 - (dist / max(1.0, radius)) * 0.45
                    enemy.hp -= int(damage * falloff)
                    if enemy.hp <= 0:
                        self.handle_target_destroyed(enemy)
            for fd in self.fuel_depots:
                if fd.alive and math.hypot(fd.x - x, fd.center_y - y) <= radius:
                    fd.hp -= damage
                    if fd.hp <= 0:
                        self.destroy_fuel_depot(fd)
            for rd in self.radars:
                if rd.alive and math.hypot(rd.x - x, rd.center_y - y) <= radius:
                    rd.hp -= damage
                    if rd.hp <= 0:
                        rd.alive = False
                        self.score += 180
                        self.credits += 60
                        self.level_kills += 1
                        self.explode(rd.x, rd.center_y, big=True)
            for b in self.buildings:
                if not b.destroyed and math.hypot(b.x - x, b.center_y - y) <= radius + 16:
                    b.hp -= int(damage * 0.85)
                    if b.hp <= 0:
                        self.destroy_building(b)
            for tr in self.trains:
                for car in tr.cars:
                    if car.alive and math.hypot(car.x - x, car.center_y - y) <= radius + 10:
                        car.hp -= damage
                        if car.hp <= 0:
                            self.destroy_train_car(car)
            for tk in self.trucks:
                if tk.alive and abs(tk.x - x) <= radius + 24 and abs(tk.center_y - y) <= radius + 16:
                    tk.hp -= damage
                    if tk.hp <= 0:
                        tk.alive = False
                        self.score += 130
                        self.credits += 40
                        self.level_kills += 1
                        self.explode(tk.x, tk.center_y, big=True)
            for ws in self.warships:
                if ws.alive and abs(ws.x - x) <= radius + ws.w * 0.45 and abs(ws.center_y - y) <= radius + ws.h * 0.6:
                    ws.hp -= damage
                    if ws.hp <= 0:
                        self.destroy_warship(ws)
            for ss in self.sam_sites:
                if ss.alive and math.hypot(ss.x - x, ss.center_y - y) <= radius + 16:
                    ss.hp -= damage
                    if ss.hp <= 0:
                        ss.alive = False
                        self.score += 220
                        self.credits += 75
                        self.level_kills += 1
                        self.explode(ss.x, ss.center_y, big=True)
            for bk in self.bunkers:
                if bk.alive and math.hypot(bk.x - x, bk.center_y - y) <= radius + 24:
                    bk.hp -= damage
                    if bk.hp <= 0:
                        bk.alive = False
                        self.score += 260
                        self.credits += 85
                        self.level_kills += 1
                        self.explode(bk.x, bk.center_y, big=True)
            for hg in self.hangars:
                if hg.alive and math.hypot(hg.x - x, hg.center_y - y) <= radius + 36:
                    hg.hp -= damage
                    if hg.hp <= 0:
                        hg.alive = False
                        self.score += 240
                        self.credits += 80
                        self.level_kills += 1
                        self.explode(hg.x, hg.center_y, big=True, bomb=True)
            for tb in self.turbines:
                if tb.alive and math.hypot(tb.x - x, tb.center_y - y) <= radius + 28:
                    tb.hp -= damage
                    if tb.hp <= 0:
                        tb.alive = False
                        self.score += 90
                        self.credits += 30
                        self.explode(tb.x, tb.center_y, big=True)
            for wt in self.watchtowers:
                if wt.alive and math.hypot(wt.x - x, wt.center_y - y) <= radius + 24:
                    wt.hp -= damage
                    if wt.hp <= 0:
                        wt.alive = False
                        self.score += 120
                        self.credits += 40
                        self.explode(wt.x, wt.center_y, big=True)
            for rig in self.oil_rigs:
                if rig.alive and math.hypot(rig.x - x, rig.center_y - y) <= radius + 36:
                    rig.hp -= damage
                    if rig.hp <= 0:
                        rig.alive = False
                        self.score += 300
                        self.credits += 110
                        self.level_kills += 1
                        self.explode(rig.x, rig.center_y, bomb=True)
                        self.apply_splash_damage(rig.x, rig.center_y, rig.splash_radius, 140, "player")
        elif self.player:
            ty = self.player.center_y if hasattr(self.player, "center_y") else self.player.y
            dist = math.hypot(self.player.x - x, ty - y)
            if dist <= radius:
                falloff = 1.0 - (dist / max(1.0, radius)) * 0.45
                self.player.hp -= int(damage * falloff)
                if self.player.hp <= 0:
                    self.handle_target_destroyed(self.player)

    def destroy_fuel_depot(self, fd: FuelDepot):
        if not fd.alive:
            return
        fd.alive = False
        self.score += 200
        self.credits += 70
        self.level_kills += 1
        self.explode(fd.x, fd.center_y, big=True)
        self.apply_splash_damage(fd.x, fd.center_y, fd.splash_radius, 95, "player")

    def destroy_building(self, b: Building):
        if b.destroyed:
            return
        b.destroyed = True
        b.alive = False
        self.score += 120
        self.credits += 35
        self.spawn_particles(b.x, b.ground_y - b.h * 0.5, "rubble", 16)
        self.explode(b.x, b.ground_y - b.h * 0.45, big=True)

    def destroy_warship(self, ws: Warship):
        if not ws.alive:
            return
        ws.alive = False
        self.score += ws.pts
        self.credits += ws.credits
        self.level_kills += 1
        if self.state == "PLAY_STRIKE":
            self.strike_ground_kills += 1
        self.explode(ws.x - 24, ws.center_y, big=True)
        self.explode(ws.x + 24, ws.center_y, big=True)
        self.spawn_particles(ws.x, ws.y, "dirt", 12)

    def destroy_train_car(self, car: TrainCar):
        if not car.alive:
            return
        car.alive = False
        pts = 260 if car.kind == "loco" else (220 if car.kind == "fuel" else 140)
        cr = 90 if car.kind == "loco" else (75 if car.kind == "fuel" else 45)
        self.score += pts
        self.credits += cr
        self.level_kills += 1
        self.explode(car.x, car.center_y, big=True)
        if car.kind == "fuel":
            self.apply_splash_damage(car.x, car.center_y, 130, 85, "player")

    def handle_target_destroyed(self, target):
        ty = target.center_y if hasattr(target, "center_y") else target.y
        self.explode(target.x, ty, big=True)
        if target is self.player:
            self.state = "GAMEOVER"
            pygame.mouse.set_visible(True)
        elif target in self.enemies:
            self.enemies.remove(target)
            self.level_kills += 1
            if self.state == "PLAY_STRIKE":
                if isinstance(target, Plane):
                    self.strike_air_kills += 1
                else:
                    self.strike_ground_kills += 1
            if isinstance(target, Turret):
                pts, cr = 150, 45
            else:
                pts = 800 if target.enemy_type == "boss" else (220 if target.enemy_type == "bomber" else (160 if target.enemy_type == "fighter" else 120))
                cr = 250 if target.enemy_type == "boss" else (65 if target.enemy_type == "bomber" else 35)
            self.score += pts
            self.credits += cr
            if self.state == "PLAY_AA" and self.score > 0 and self.score % 700 == 0:
                self.wave += 1
                self.banner_timer = 110
                if self.wave % 3 == 0:
                    self.spawn_boss(near_x=self.camera_x + WIDTH + 120)

    # -----------------------------------------------------------------------
    # Simulation Update
    # -----------------------------------------------------------------------

    def update(self):
        if self.toast_timer > 0:
            self.toast_timer -= 1
        if self.state == "LOGO":
            self.logo_timer += 1
            if self.logo_timer >= 170:
                self.state = "MENU"
            return

        self.searchlight_ang += 0.015
        self.wave_phase += 0.045
        for i, (cx, cy, cw, spd) in enumerate(self.clouds):
            cx -= spd
            if cx < -cw:
                cx = WIDTH + cw * 0.5
            self.clouds[i] = (cx, cy, cw, spd)

        btype_live = self.current_theme.get("biome_type", "town")
        for b in self.birds:
            b[0] += b[2]
            b[3] += 0.14
            if b[0] > WIDTH + 40:
                b[0] = -40
                b[1] = random.uniform(60, 230)
        if btype_live in ("mountain", "arctic") and self.weather_enabled:
            for fl in self.snow_flakes:
                fl[0] -= fl[3] * 0.7
                fl[1] += fl[3] * 1.4
                if fl[1] > HEIGHT:
                    fl[1] = random.uniform(-20, -4)
                    fl[0] = random.uniform(0, WIDTH + 80)
                if fl[0] < -10:
                    fl[0] = WIDTH + 10
        if btype_live in ("desert", "badlands", "wasteland") and self.weather_enabled:
            for sw in self.sand_wisps:
                sw[0] -= sw[3]
                if sw[0] < -sw[2]:
                    sw[0] = WIDTH + random.uniform(10, 80)
                    sw[1] = random.uniform(HEIGHT - 280, HEIGHT - 110)
        if btype_live == "sea":
            for sh in self.bg_ships:
                sh[0] += sh[1]
                if sh[0] < -80:
                    sh[0] = WIDTH + 70
                elif sh[0] > WIDTH + 80:
                    sh[0] = -70
        if btype_live == "town":
            self.bg_blimp_x += 0.22
            if self.bg_blimp_x > WIDTH + 120:
                self.bg_blimp_x = -120

        if self.weather_enabled and self.current_theme.get("rain"):
            for drop in self.rain_drops:
                drop[0] -= 2.8
                drop[1] += drop[2]
                if drop[1] > HEIGHT:
                    drop[1] = random.uniform(-30, -5)
                    drop[0] = random.uniform(0, WIDTH + 120)

        if self.shake > 0:
            self.shake = max(0.0, self.shake - 0.6)
        if self.banner_timer > 0:
            self.banner_timer -= 1
        if self.shop_feedback_timer > 0:
            self.shop_feedback_timer -= 1

        if not self.state.startswith("PLAY"):
            return

        keys = pygame.key.get_pressed()
        mouse_buttons = pygame.mouse.get_pressed()
        mouse_virtual = self.window_to_canvas(pygame.mouse.get_pos())

        for rd in self.radars:
            if rd.alive:
                rd.update()
        for tb in self.turbines:
            tb.update()
        for wt in self.watchtowers:
            wt.update()
        for rig in self.oil_rigs:
            if rig.alive:
                rig.update()
        for ac in self.ammo_crates:
            if ac.alive:
                ac.update()
                if self.player and self.state in ("PLAY_PILOT", "PLAY_STRIKE"):
                    if math.hypot(self.player.x - ac.x, self.player.y - ac.center_y) < 74:
                        ac.alive = False
                        self.player.bombs = min(self.player.max_bombs, self.player.bombs + 3)
                        self.player.missiles = min(self.player.max_missiles, self.player.missiles + 2)
                        self.player.hp = min(self.player.max_hp, self.player.hp + 30)
                        self.sfx.play("win", self.sfx_enabled)
                        self.show_toast("RESUPPLIED: +3 BOMBS  +2 MSL  +30 HP", duration=100)
        for ss in self.sam_sites:
            if not ss.alive:
                continue
            ss.update(target=self.player if self.state in ("PLAY_PILOT", "PLAY_STRIKE") else None)
            if self.state in ("PLAY_PILOT", "PLAY_STRIKE"):
                s_msl = ss.try_launch(self.player, self.difficulty)
                if s_msl:
                    self.bullets.append(s_msl)
                    self.sfx.play("missile", self.sfx_enabled)
        for bk in self.bunkers:
            if bk.alive and self.state in ("PLAY_PILOT", "PLAY_STRIKE"):
                bshot = bk.try_shoot(self.player, self.difficulty)
                if bshot:
                    self.bullets.append(bshot)
        for tr in self.trains:
            tr.update(self.terrain_y_at)
            loco = tr.cars[0]
            if loco.alive and random.random() < 0.22:
                self.spawn_particles(loco.x + (20 if tr.speed >= 0 else -20), loco.y - 46, "smoke", 1)
            if self.state in ("PLAY_PILOT", "PLAY_STRIKE"):
                tshot = tr.try_shoot(self.player, self.difficulty)
                if tshot:
                    self.bullets.append(tshot)
        for tk in self.trucks:
            if not tk.alive:
                continue
            tk.update(self.terrain_y_at, target=self.player if self.state in ("PLAY_PILOT", "PLAY_STRIKE") else None)
            if self.state in ("PLAY_PILOT", "PLAY_STRIKE"):
                tk_shot = tk.try_shoot(self.player, self.difficulty)
                if tk_shot:
                    self.bullets.append(tk_shot)
        for ws in self.warships:
            if not ws.alive:
                continue
            ws.update(self.terrain_y_at, self.wave_phase, target=self.player if self.state in ("PLAY_PILOT", "PLAY_STRIKE") else None)
            if ws.kind != "carrier" and random.random() < 0.14:
                self.spawn_particles(ws.x, ws.y - ws.h - 24, "smoke", 1)
            if self.state in ("PLAY_PILOT", "PLAY_STRIKE"):
                shot = ws.try_shoot(self.player, self.difficulty)
                if shot:
                    self.bullets.append(shot)

        if self.support_cooldown > 0:
            self.support_cooldown -= 1

        if self.state in ("PLAY_PILOT", "PLAY_STRIKE"):
            self.player.update(keys=keys, world_width=self.world_width)
            if keys[self.keybinds["fire"]]:
                shot = self.player.shoot()
                if shot:
                    self.bullets.append(shot)
                    self.sfx.play("cannon", self.sfx_enabled)
            btype = self.current_theme.get("biome_type", "town")
            look_ahead = WIDTH * (0.24 if btype == "desert" else 0.28) + clamp(self.player.vx * 18, -110, 150)
            target_cx = clamp(self.player.x - (WIDTH * 0.48 - look_ahead * 0.45), 0, self.world_width - WIDTH)
            self.camera_x += (target_cx - self.camera_x) * 0.085
            if btype == "mountain":
                target_cy = clamp((self.player.y - HEIGHT * 0.42) * 0.30, -48, 34)
                self.camera_y += (target_cy - self.camera_y) * 0.06
            elif btype == "sea":
                target_cy = math.sin(self.wave_phase * 1.4) * 5.0
                self.camera_y += (target_cy - self.camera_y) * 0.08
            elif btype == "desert":
                target_cy = math.sin(self.wave_phase * 0.8) * 2.5
                self.camera_y += (target_cy - self.camera_y) * 0.06
            else:
                self.camera_y += (0.0 - self.camera_y) * 0.08
            if random.random() < 0.35:
                tx, ty = self.player.tail_pos()
                self.spawn_particles(tx, ty, "fire" if self.player.boosting else "smoke", 2 if self.player.boosting else 1)

            if self.state == "PLAY_PILOT":
                if self.player.x >= self.world_width - 150:
                    spec = LEVEL_SPECS[min(self.level - 1, len(LEVEL_SPECS) - 1)]
                    hull_bonus = int(self.player.hp * 1.5)
                    self.level_reward_earned = spec["reward"] + hull_bonus
                    self.credits += self.level_reward_earned
                    self.score += self.level_reward_earned * 2
                    self.cleared_levels.add(self.level)
                    self.sfx.play("win", self.sfx_enabled)
                    self.save_game()
                    pygame.mouse.set_visible(True)
                    self.state = "CAMPAIGN_WIN" if self.level >= len(LEVEL_SPECS) else "LEVEL_COMPLETE"
                    return
            else:
                enemy_planes = [e for e in self.enemies if isinstance(e, Plane)]
                if len(enemy_planes) < 3 + self.difficulty:
                    self.spawn_timer -= 1
                    if self.spawn_timer <= 0:
                        ex = self.camera_x + WIDTH + 90 if random.random() < 0.6 else max(80, self.camera_x - 90)
                        ey = random.randint(85, 290)
                        etype = random.choices(["scout", "fighter", "bomber"], weights=[35, 45, 20])[0]
                        self.enemies.append(Plane(ex, ey, self.enemy_sprites[etype], player=False,
                                                  direction=-1 if ex > self.player.x else 1,
                                                  difficulty=self.difficulty, enemy_type=etype))
                        self.spawn_timer = max(45, 110 - self.wave * 6)
                if self.strike_air_kills > 0 and self.strike_air_kills >= self.wave * 6:
                    self.wave += 1
                    self.banner_timer = 110
                    self.player.bombs = min(self.player.max_bombs, self.player.bombs + 3)
                    self.player.missiles = min(self.player.max_missiles, self.player.missiles + 2)
                    self.player.hp = min(self.player.max_hp, self.player.hp + 20)
                    if self.wave % 2 == 0:
                        self.spawn_boss(near_x=self.camera_x + WIDTH + 140)

            if self.player.y >= self.terrain_y_at(self.player.x) - 10:
                self.explode(self.player.x, self.player.y, big=True)
                self.state = "GAMEOVER"
                pygame.mouse.set_visible(True)
                return
        else:
            if self.aa_carrier is not None:
                if isinstance(self.aa_carrier, Train):
                    car = self.aa_carrier.cars[1]
                    self.player.x = car.x
                    self.player.y = car.y - 34
                    car.hp = max(0, self.player.hp)
                elif isinstance(self.aa_carrier, Warship):
                    self.player.x = self.aa_carrier.x
                    self.player.y = self.aa_carrier.y - self.aa_carrier.h + 4
                    self.aa_carrier.hp = max(0, self.player.hp)
                elif isinstance(self.aa_carrier, Truck):
                    self.player.x = self.aa_carrier.x
                    self.player.y = self.aa_carrier.y - 22
                    self.aa_carrier.hp = max(0, self.player.hp)
                v_spd = -4.2 if (keys[pygame.K_a] or keys[pygame.K_LEFT]) else (4.2 if (keys[pygame.K_d] or keys[pygame.K_RIGHT]) else 0.0)
                self.aa_carrier.speed = v_spd
                self.player.carrier_vx = v_spd

            target_cx = self.player.x - WIDTH * 0.45
            self.camera_x += (target_cx - self.camera_x) * 0.14
            self.camera_y = 0.0

            world_mouse = (mouse_virtual[0] + self.camera_x, mouse_virtual[1])
            self.player.update(mouse_world=world_mouse)
            if mouse_buttons[0]:
                shot = self.player.shoot("player")
                if shot:
                    self.bullets.append(shot)
                    self.sfx.play("aa_fire", self.sfx_enabled)

            self.spawn_timer -= 1
            desired_active = min(2 + self.wave + self.difficulty, 8)
            if self.spawn_timer <= 0 and len(self.enemies) < desired_active:
                self.spawn_enemy_plane()
                self.spawn_timer = max(35, 112 - self.wave * 8 - self.difficulty * 12)

        if self.state == "PLAY_AA":
            self.support_timer -= 1
            if self.support_timer <= 0 and len(self.allies) == 0:
                self.spawn_friendly_support(drop_supply=True)
                self.support_timer = 900

        for ally in self.allies[:]:
            ally.update(target=None, world_width=self.world_width)
            if random.random() < 0.25:
                tx, ty = ally.tail_pos()
                self.spawn_particles(tx, ty, "trail", 1)
            if self.state == "PLAY_AA" and ally.enemy_type == "bomber" and ally.bomb_cooldown <= 0:
                if abs(ally.x - self.player.x) < 120:
                    ally.bomb_cooldown = 400
                    self.crates.append(SupplyCrate(ally.x, ally.y + 14))
            enemy_planes = [e for e in self.enemies if isinstance(e, Plane)]
            if ally.cooldown <= 0 and enemy_planes:
                nearest = min(enemy_planes, key=lambda ep: math.hypot(ep.x - ally.x, ep.y - ally.y))
                if math.hypot(nearest.x - ally.x, nearest.y - ally.y) < 560:
                    ally.angle = math.atan2(nearest.y - ally.y, nearest.x - ally.x)
                    shot = ally.shoot()
                    if shot:
                        self.bullets.append(shot)
            if self.state == "PLAY_AA":
                if ally.x < self.camera_x - 240 or ally.x > self.camera_x + WIDTH + 240:
                    self.allies.remove(ally)
            else:
                if ally.x < 180:
                    ally.direction = 1
                elif ally.x > self.world_width - 180:
                    ally.direction = -1

        for crate in self.crates[:]:
            if crate.update(self.terrain_y_at, self.player if self.state == "PLAY_AA" else None):
                self.spawn_particles(crate.x, crate.y, "ring", 1)
            if not crate.alive:
                self.crates.remove(crate)

        for enemy in self.enemies[:]:
            if isinstance(enemy, Turret):
                enemy.update(target=self.player if self.state == "PLAY_PILOT" else None)
                dist = math.hypot(self.player.x - enemy.x, self.player.y - enemy.y)
                if dist < 960 and enemy.cooldown <= 0:
                    if random.random() < (0.022 + 0.015 * self.difficulty):
                        shot = enemy.shoot("enemy")
                        if shot:
                            self.bullets.append(shot)
            else:
                enemy.chase_target = self.player if (self.state in ("PLAY_PILOT", "PLAY_STRIKE") and not enemy.ally) else None
                enemy.update(target=self.player if self.state == "PLAY_AA" else None, world_width=self.world_width)
                if random.random() < 0.22:
                    tx, ty = enemy.tail_pos()
                    self.spawn_particles(tx, ty, "smoke", 1)
                if self.state == "PLAY_AA":
                    bomb = enemy.try_drop_enemy_bomb(self.player)
                    if bomb:
                        self.bullets.append(bomb)
                    if enemy.x < self.camera_x - 260 or enemy.x > self.camera_x + WIDTH + 260:
                        self.enemies.remove(enemy)
                else:
                    if enemy.x < 420:
                        enemy.direction = 1
                    elif enemy.x > self.world_width - 420:
                        enemy.direction = -1
                    if self.player and enemy.cooldown <= 0:
                        dist = math.hypot(self.player.x - enemy.x, self.player.y - enemy.y)
                        if dist < 680 and random.random() < (0.018 + 0.012 * self.difficulty):
                            aim = math.atan2(self.player.y - enemy.y, self.player.x - enemy.x)
                            enemy.cooldown = 52
                            self.bullets.append(Projectile(enemy.x, enemy.y, aim, 11.2, "enemy", damage=12))

        # Move all projectiles first so bullet-vs-bullet interception sees updated positions
        for bullet in self.bullets[:]:
            bullet.update(self.world_width)
            if bullet.kind == "missile":
                self.spawn_particles(bullet.x, bullet.y, "trail", 1)
            elif bullet.kind == "bomb" and random.random() < 0.42:
                self.spawn_particles(bullet.x, bullet.y, "smoke", 1)
            if not bullet.active:
                self.bullets.remove(bullet)

        # Bullet-cancels-bullet mid-air interception (player vs enemy projectiles)
        player_proj = [b for b in self.bullets if b.owner == "player"]
        enemy_proj = [b for b in self.bullets if b.owner == "enemy"]
        cancelled = set()
        for pb in player_proj:
            if id(pb) in cancelled:
                continue
            for eb in enemy_proj:
                if id(eb) in cancelled:
                    continue
                hit_r = pb.radius + eb.radius + 9
                # Check both current position and previous midpoint to prevent high-speed tunneling
                pmx, pmy = (pb.x + pb.prev_x) * 0.5, (pb.y + pb.prev_y) * 0.5
                emx, emy = (eb.x + eb.prev_x) * 0.5, (eb.y + eb.prev_y) * 0.5
                if (
                    math.hypot(pb.x - eb.x, pb.y - eb.y) <= hit_r
                    or math.hypot(pmx - emx, pmy - emy) <= hit_r
                ):
                    cancelled.add(id(pb))
                    cancelled.add(id(eb))
                    mx, my = (pb.x + eb.x) * 0.5, (pb.y + eb.y) * 0.5
                    is_heavy = (pb.kind in ("bomb", "missile")) or (eb.kind in ("bomb", "missile"))
                    if is_heavy:
                        self.explode(mx, my, big=True, bomb=(pb.kind == "bomb" or eb.kind == "bomb"))
                    else:
                        self.sfx.play("hit", self.sfx_enabled)
                        self.spawn_particles(mx, my, "fire", 7)
                        self.spawn_particles(mx, my, "smoke", 3)
                        self.particles.append(Particle(mx, my, "ring"))
                    self.score += 10
                    break
        if cancelled:
            self.bullets = [b for b in self.bullets if id(b) not in cancelled]

        for bullet in self.bullets[:]:

            if bullet.y >= self.terrain_y_at(bullet.x):
                btype_hit = self.current_theme.get("biome_type", "town")
                if bullet.kind in ("bomb", "missile"):
                    if btype_hit == "sea":
                        self.sfx.play("splash", self.sfx_enabled)
                        self.spawn_particles(bullet.x, bullet.y, "water", 32 if bullet.kind == "bomb" else 20)
                        self.particles.append(Particle(bullet.x, bullet.y, "ring"))
                        self.shake = max(self.shake, 7.5)
                        cancel_r = max(125.0, bullet.splash_radius * 1.15)
                        for ob in self.bullets[:]:
                            if ob is not bullet and math.hypot(ob.x - bullet.x, ob.y - bullet.y) <= cancel_r:
                                self.bullets.remove(ob)
                                self.spawn_particles(ob.x, ob.y, "water", 3)
                    elif btype_hit in ("mountain", "arctic"):
                        self.spawn_particles(bullet.x, bullet.y, "snow", 36)
                        self.carve_crater(bullet.x, 78.0 if bullet.kind == "bomb" else 34.0, 34.0 if bullet.kind == "bomb" else 14.0)
                        self.explode(bullet.x, bullet.y, big=True, bomb=(bullet.kind == "bomb"))
                    elif btype_hit in ("desert", "badlands"):
                        self.spawn_particles(bullet.x, bullet.y, "sand", 38)
                        self.carve_crater(bullet.x, 78.0 if bullet.kind == "bomb" else 34.0, 34.0 if bullet.kind == "bomb" else 14.0)
                        self.explode(bullet.x, bullet.y, big=True, bomb=(bullet.kind == "bomb"))
                    elif btype_hit in ("forest", "jungle"):
                        self.spawn_particles(bullet.x, bullet.y, "leaf", 32)
                        self.spawn_particles(bullet.x, bullet.y, "dirt", 18)
                        self.carve_crater(bullet.x, 76.0 if bullet.kind == "bomb" else 34.0, 32.0 if bullet.kind == "bomb" else 14.0)
                        self.explode(bullet.x, bullet.y, big=True, bomb=(bullet.kind == "bomb"))
                    else:
                        self.spawn_particles(bullet.x, bullet.y, "dirt", 18)
                        self.carve_crater(bullet.x, 78.0 if bullet.kind == "bomb" else 34.0, 34.0 if bullet.kind == "bomb" else 14.0)
                        self.explode(bullet.x, bullet.y, big=True, bomb=(bullet.kind == "bomb"))
                    self.apply_splash_damage(bullet.x, bullet.y, bullet.splash_radius, bullet.damage, bullet.owner)
                else:
                    hit_pk = "water" if btype_hit == "sea" else ("snow" if btype_hit == "mountain" else ("sand" if btype_hit == "desert" else ("leaf" if btype_hit == "forest" else "dirt")))
                    self.spawn_particles(bullet.x, bullet.y, hit_pk, 4)
                    if btype_hit != "sea":
                        self.bullet_marks.append((bullet.x, self.terrain_y_at(bullet.x), btype_hit))
                        if len(self.bullet_marks) > 140:
                            self.bullet_marks.pop(0)
                if bullet in self.bullets:
                    self.bullets.remove(bullet)
                continue

            hit_done = False
            if bullet.owner == "player":
                for target in self.enemies[:]:
                    ty = target.center_y if hasattr(target, "center_y") else target.y
                    r = 34 if isinstance(target, Plane) else 30
                    if math.hypot(bullet.x - target.x, bullet.y - ty) < r:
                        hit_done = True
                        self.bullets.remove(bullet)
                        if bullet.kind in ("bomb", "missile"):
                            self.explode(bullet.x, bullet.y, big=True)
                            self.apply_splash_damage(bullet.x, bullet.y, bullet.splash_radius, bullet.damage, "player")
                        else:
                            target.hp -= bullet.damage
                            self.explode(bullet.x, bullet.y, big=False)
                            if target.hp <= 0:
                                self.handle_target_destroyed(target)
                        break

                if not hit_done:
                    for fd in self.fuel_depots:
                        if fd.alive and math.hypot(bullet.x - fd.x, bullet.y - fd.center_y) < 32:
                            hit_done = True
                            self.bullets.remove(bullet)
                            if bullet.kind in ("bomb", "missile"):
                                self.destroy_fuel_depot(fd)
                            else:
                                fd.hp -= bullet.damage
                                self.explode(bullet.x, bullet.y, big=False)
                                if fd.hp <= 0:
                                    self.destroy_fuel_depot(fd)
                            break

                if not hit_done:
                    for rd in self.radars:
                        if rd.alive and math.hypot(bullet.x - rd.x, bullet.y - rd.center_y) < 32:
                            hit_done = True
                            self.bullets.remove(bullet)
                            rd.hp -= bullet.damage
                            self.explode(bullet.x, bullet.y, big=(rd.hp <= 0))
                            if rd.hp <= 0:
                                rd.alive = False
                                self.score += 180
                                self.credits += 60
                                self.level_kills += 1
                            break

                if not hit_done:
                    for tr in self.trains:
                        for car in tr.cars:
                            if car.alive and abs(bullet.x - car.x) < car.w * 0.52 and abs(bullet.y - car.center_y) < car.h * 0.72:
                                hit_done = True
                                self.bullets.remove(bullet)
                                if bullet.kind in ("bomb", "missile"):
                                    self.explode(bullet.x, bullet.y, big=True)
                                    self.apply_splash_damage(bullet.x, bullet.y, bullet.splash_radius, bullet.damage, "player")
                                else:
                                    car.hp -= bullet.damage
                                    self.explode(bullet.x, bullet.y, big=False)
                                    if car.hp <= 0:
                                        self.destroy_train_car(car)
                                break
                        if hit_done:
                            break

                if not hit_done:
                    for tk in self.trucks:
                        if tk.alive and abs(bullet.x - tk.x) < 30 and abs(bullet.y - tk.center_y) < 20:
                            hit_done = True
                            self.bullets.remove(bullet)
                            if bullet.kind in ("bomb", "missile"):
                                self.explode(bullet.x, bullet.y, big=True)
                                self.apply_splash_damage(bullet.x, bullet.y, bullet.splash_radius, bullet.damage, "player")
                            else:
                                tk.hp -= bullet.damage
                                self.explode(bullet.x, bullet.y, big=False)
                                if tk.hp <= 0:
                                    tk.alive = False
                                    self.score += 130
                                    self.credits += 40
                                    self.level_kills += 1
                                    self.explode(tk.x, tk.center_y, big=True)
                            break

                if not hit_done:
                    for ws in self.warships:
                        if ws.alive and abs(bullet.x - ws.x) < ws.w * 0.52 and abs(bullet.y - ws.center_y) < ws.h * 0.85:
                            hit_done = True
                            self.bullets.remove(bullet)
                            if bullet.kind in ("bomb", "missile"):
                                self.explode(bullet.x, bullet.y, big=True)
                                self.apply_splash_damage(bullet.x, bullet.y, bullet.splash_radius, bullet.damage, "player")
                            else:
                                ws.hp -= bullet.damage
                                self.explode(bullet.x, bullet.y, big=False)
                                if ws.hp <= 0:
                                    self.destroy_warship(ws)
                            break
                if not hit_done:
                    for ss in self.sam_sites:
                        if ss.alive and math.hypot(bullet.x - ss.x, bullet.y - ss.center_y) < 34:
                            hit_done = True
                            self.bullets.remove(bullet)
                            if bullet.kind in ("bomb", "missile"):
                                self.explode(bullet.x, bullet.y, big=True, bomb=(bullet.kind == "bomb"))
                                self.apply_splash_damage(bullet.x, bullet.y, bullet.splash_radius, bullet.damage, "player")
                            else:
                                ss.hp -= bullet.damage
                                self.explode(bullet.x, bullet.y, big=(ss.hp <= 0))
                                if ss.hp <= 0:
                                    ss.alive = False
                                    self.score += 220
                                    self.credits += 75
                                    self.level_kills += 1
                            break
                if not hit_done:
                    for bk in self.bunkers:
                        if bk.alive and abs(bullet.x - bk.x) < 42 and abs(bullet.y - bk.center_y) < 26:
                            hit_done = True
                            self.bullets.remove(bullet)
                            if bullet.kind in ("bomb", "missile"):
                                self.explode(bullet.x, bullet.y, big=True, bomb=(bullet.kind == "bomb"))
                                self.apply_splash_damage(bullet.x, bullet.y, bullet.splash_radius, bullet.damage, "player")
                            else:
                                bk.hp -= bullet.damage
                                self.explode(bullet.x, bullet.y, big=(bk.hp <= 0))
                                if bk.hp <= 0:
                                    bk.alive = False
                                    self.score += 260
                                    self.credits += 85
                                    self.level_kills += 1
                            break
                if not hit_done:
                    for hg in self.hangars:
                        if hg.alive and abs(bullet.x - hg.x) < 56 and abs(bullet.y - hg.center_y) < 34:
                            hit_done = True
                            self.bullets.remove(bullet)
                            if bullet.kind in ("bomb", "missile"):
                                self.explode(bullet.x, bullet.y, bomb=True)
                                self.apply_splash_damage(bullet.x, bullet.y, bullet.splash_radius, bullet.damage, "player")
                            else:
                                hg.hp -= bullet.damage
                                self.explode(bullet.x, bullet.y, big=(hg.hp <= 0))
                                if hg.hp <= 0:
                                    hg.alive = False
                                    self.score += 240
                                    self.credits += 80
                                    self.level_kills += 1
                            break
                if not hit_done:
                    for rig in self.oil_rigs:
                        if rig.alive and abs(bullet.x - rig.x) < 48 and abs(bullet.y - rig.center_y) < 60:
                            hit_done = True
                            self.bullets.remove(bullet)
                            if bullet.kind in ("bomb", "missile"):
                                rig.hp = 0
                            else:
                                rig.hp -= bullet.damage
                            self.explode(bullet.x, bullet.y, bomb=(rig.hp <= 0))
                            if rig.hp <= 0:
                                rig.alive = False
                                self.score += 300
                                self.credits += 110
                                self.level_kills += 1
                                self.apply_splash_damage(rig.x, rig.center_y, rig.splash_radius, 140, "player")
                            break
                if not hit_done:
                    for ac in self.ammo_crates:
                        if ac.alive and math.hypot(bullet.x - ac.x, bullet.y - ac.center_y) < 28:
                            hit_done = True
                            self.bullets.remove(bullet)
                            ac.alive = False
                            if self.player:
                                self.player.bombs = min(self.player.max_bombs, self.player.bombs + 3)
                                self.player.missiles = min(self.player.max_missiles, self.player.missiles + 2)
                                self.player.hp = min(self.player.max_hp, self.player.hp + 30)
                                self.sfx.play("win", self.sfx_enabled)
                                self.show_toast("RESUPPLIED: +3 BOMBS  +2 MSL  +30 HP", duration=100)
                            break
            else:
                if self.player:
                    ty = self.player.center_y if hasattr(self.player, "center_y") else self.player.y
                    r = 34 if isinstance(self.player, Plane) else 30
                    if math.hypot(bullet.x - self.player.x, bullet.y - ty) < r:
                        self.bullets.remove(bullet)
                        if bullet.kind == "bomb":
                            self.explode(bullet.x, bullet.y, big=True)
                            self.apply_splash_damage(bullet.x, bullet.y, bullet.splash_radius, bullet.damage, "enemy")
                        else:
                            self.player.hp -= bullet.damage
                            self.explode(bullet.x, bullet.y, big=False)
                            if self.player.hp <= 0:
                                self.handle_target_destroyed(self.player)

        for particle in self.particles[:]:
            particle.update()
            if particle.life <= 0:
                self.particles.remove(particle)
        # Keep particle count bounded for steady 60 FPS
        if len(self.particles) > 360:
            self.particles = self.particles[-360:]

    # -----------------------------------------------------------------------
    # Drawing Helpers
    # -----------------------------------------------------------------------

    def draw_ridge(self, points: List[Tuple[int, int]], color, parallax: float):
        if not points:
            return
        use_aa = AA_LEVELS[self.aa_idx] >= 2
        if self.infinite_world:
            # Seamless infinite procedural ridge across the whole screen
            step = 40
            base_x = int((self.camera_x * parallax) // step) * step
            poly = []
            for sx_off in range(-step, WIDTH + step * 2, step):
                wx = base_x + sx_off
                h_off = math.sin(wx * 0.0045 + parallax * 7.0) * 44.0 + math.sin(wx * 0.011 + parallax * 3.0) * 18.0
                ry = int((HEIGHT - 245 if parallax < 0.2 else HEIGHT - 195) - h_off)
                poly.append((sx_off - int((self.camera_x * parallax) % step), ry))
        else:
            offset = -(self.camera_x * parallax)
            poly = [(int(x + offset), y) for x, y in points if -80 <= x + offset <= WIDTH + 80]
        if len(poly) < 2:
            return
        full_poly = poly + [(poly[-1][0], HEIGHT), (poly[0][0], HEIGHT)]
        aa_polygon(self.canvas, color, full_poly, aa=use_aa)
        if self.graphics_mode in ("HIGH", "HDR"):
            aa_lines(self.canvas, lighten(color, 1.24), poly, width=2, aa=use_aa)

    def draw_bg_skyline(self):
        btype = self.current_theme.get("biome_type", "town")
        if btype in ("sea", "forest"):
            return
        offset = -(self.camera_x * 0.24)
        col = darken(self.current_theme["mid_ridge"], 0.90)
        rim = lighten(col, 1.22)
        win_col = self.current_theme.get("window_col", YELLOW)
        blink = int(self.wave_phase * 1.4) % 2 == 0
        for idx, (bx, bw, bh) in enumerate(self.bg_skyline):
            sx = int(bx + offset)
            if sx + bw < -40 or sx > WIDTH + 40:
                continue
            base_y = HEIGHT - 155
            top_y = base_y - bh
            if btype == "desert":
                pygame.draw.polygon(self.canvas, col, [(sx - 12, base_y + 18), (sx + 6, top_y + 22), (sx + bw - 6, top_y + 22), (sx + bw + 12, base_y + 18)])
                if idx % 5 == 0:
                    px = sx + bw // 2
                    arm_tilt = math.sin(self.wave_phase * 1.6 + idx) * 8
                    pygame.draw.line(self.canvas, darken(col, 0.7), (px, base_y), (px, base_y - 26), 2)
                    pygame.draw.line(self.canvas, darken(col, 0.7), (px - 14, base_y - 26 - arm_tilt), (px + 14, base_y - 26 + arm_tilt), 3)
            elif btype == "mountain":
                if idx % 3 == 0:
                    tx = sx + bw // 2
                    ty = base_y - min(bh, 70)
                    pygame.draw.line(self.canvas, (220, 232, 242), (tx, base_y + 12), (tx, ty), 3)
                    for k in range(3):
                        ang = self.wave_phase * 1.8 + idx + k * (2 * math.pi / 3)
                        pygame.draw.line(self.canvas, WHITE, (tx, ty), (int(tx + math.cos(ang) * 20), int(ty + math.sin(ang) * 20)), 2)
                    pygame.draw.circle(self.canvas, STEEL_LIGHT, (tx, ty), 3)
            else:
                pygame.draw.rect(self.canvas, col, (sx, top_y, bw, bh + 18))
                pygame.draw.line(self.canvas, rim, (sx, top_y), (sx + bw, top_y), 2)
                if bh > 55:
                    for wy in range(top_y + 10, base_y - 10, 14):
                        for wx in range(sx + 6, sx + bw - 8, 12):
                            if (wx + wy + idx) % 3 == 0:
                                pygame.draw.rect(self.canvas, win_col, (wx, wy, 5, 6))
                if idx % 4 == 0 and bh > 80:
                    ax = sx + bw // 2
                    pygame.draw.line(self.canvas, STEEL_LIGHT, (ax, top_y), (ax, top_y - 18), 1)
                    if blink:
                        pygame.draw.circle(self.canvas, RED, (ax, top_y - 19), 2)
                elif idx % 7 == 0 and bh > 60:
                    cx = sx + bw // 2
                    sway = math.sin(self.wave_phase * 0.6 + idx) * 8
                    pygame.draw.line(self.canvas, darken(col, 0.72), (cx, top_y), (cx, top_y - 34), 2)
                    pygame.draw.line(self.canvas, darken(col, 0.72), (cx - 12, top_y - 30), (cx + 28, top_y - 30), 2)
                    pygame.draw.line(self.canvas, STEEL_LIGHT, (cx + 22, top_y - 30), (cx + 22 + sway, top_y - 14), 1)

    def draw_live_biome_bg(self):
        btype = self.current_theme.get("biome_type", "town")
        is_night = self.current_theme.get("night", False)

        if not is_night:
            bird_col = WHITE if btype == "sea" else (48, 58, 70)
            for bx, by, _, flap in self.birds:
                wf = math.sin(flap) * 4.5
                ix, iy = int(bx), int(by)
                pygame.draw.line(self.canvas, bird_col, (ix - 7, int(iy - wf)), (ix, iy), 1)
                pygame.draw.line(self.canvas, bird_col, (ix, iy), (ix + 7, int(iy - wf)), 1)

        if btype == "sea":
            for sh_x, _, sh_w in self.bg_ships:
                ix, iy = int(sh_x), HEIGHT - 156
                hw = int(sh_w // 2)
                pygame.draw.polygon(self.canvas, (52, 82, 108), [(ix - hw, iy), (ix + hw, iy), (ix + hw - 4, iy - 7), (ix - hw + 4, iy - 7)])
                pygame.draw.rect(self.canvas, (68, 100, 126), (ix - 5, iy - 13, 10, 6))
            lh_x = int(140 - (self.camera_x * 0.08) % 240)
            lh_y = HEIGHT - 152
            pygame.draw.polygon(self.canvas, (68, 86, 98), [(lh_x - 36, lh_y + 8), (lh_x + 36, lh_y + 8), (lh_x + 14, lh_y - 10), (lh_x - 16, lh_y - 10)])
            pygame.draw.rect(self.canvas, OFF_WHITE, (lh_x - 4, lh_y - 36, 8, 26))
            pygame.draw.rect(self.canvas, RED, (lh_x - 4, lh_y - 26, 8, 6))
            sweep = math.sin(self.wave_phase * 0.8) * 95
            self._lighthouse_surf.fill((0, 0, 0, 0))
            pygame.draw.polygon(self._lighthouse_surf, (255, 248, 200, 28),
                                [(lh_x, lh_y - 36), (int(lh_x + sweep + 65), lh_y - 95), (int(lh_x + sweep - 15), lh_y - 115)])
            self.canvas.blit(self._lighthouse_surf, (0, 0))
        elif btype == "desert" and self.weather_enabled:
            for sw_x, sw_y, sw_w, _ in self.sand_wisps:
                pygame.draw.line(self.canvas, (242, 208, 152), (int(sw_x), int(sw_y)), (int(sw_x + sw_w), int(sw_y)), 1)
        elif btype == "mountain" and self.weather_enabled:
            for fx, fy, fs, _ in self.snow_flakes:
                pygame.draw.circle(self.canvas, (240, 248, 255), (int(fx), int(fy)), max(1, int(fs)))
        elif btype == "town":
            bx, by = int(self.bg_blimp_x), 118
            pygame.draw.ellipse(self.canvas, (108, 122, 138), (bx - 28, by - 9, 56, 18))
            pygame.draw.ellipse(self.canvas, OUTLINE, (bx - 28, by - 9, 56, 18), 1)
            pygame.draw.rect(self.canvas, (64, 74, 86), (bx - 8, by + 9, 16, 4))
            pygame.draw.circle(self.canvas, ORANGE if int(self.wave_phase * 2) % 2 == 0 else RED, (bx - 26, by), 2)

    def draw_extraction_zone(self):
        gate_x = int((self.world_width - 150) - self.camera_x)
        if gate_x < -140 or gate_x > WIDTH + 140:
            return
        ground_y = int(self.terrain_y_at(self.world_width - 150))
        self.canvas.blit(self._extract_beam, (gate_x - 39, 0), area=pygame.Rect(0, 0, 78, ground_y))
        pygame.draw.line(self.canvas, GREEN, (gate_x, 0), (gate_x, ground_y), 3)
        pygame.draw.rect(self.canvas, GREEN_DARK, (gate_x - 60, ground_y - 6, 120, 14), border_radius=2)
        pygame.draw.rect(self.canvas, GREEN, (gate_x - 54, ground_y - 8, 108, 8), border_radius=2)
        self.draw_text("EXTRACT", self.med, GREEN, (gate_x, 96), shadow=True)

    def draw_night_searchlights(self):
        if not self.current_theme.get("night"):
            return
        self._searchlight_surf.fill((0, 0, 0, 0))
        for bx in (260, 740, 1120):
            ang = -math.pi / 2 + math.sin(self.searchlight_ang + bx * 0.01) * 0.55
            tip_x = bx + math.cos(ang) * 520
            tip_y = HEIGHT - 140 + math.sin(ang) * 520
            perp_x = -math.sin(ang) * 48
            perp_y = math.cos(ang) * 48
            pygame.draw.polygon(
                self._searchlight_surf, (255, 244, 198, 22),
                [(bx - 8, HEIGHT - 140), (bx + 8, HEIGHT - 140),
                 (int(tip_x + perp_x), int(tip_y + perp_y)), (int(tip_x - perp_x), int(tip_y - perp_y))]
            )
        self.canvas.blit(self._searchlight_surf, (0, 0))

    def draw_world(self):
        self.canvas.blit(self.background, (0, 0))

        is_high = self.graphics_mode in ("HIGH", "HDR")
        is_hdr = self.graphics_mode == "HDR"
        is_night = self.current_theme.get("night", False)
        btype = self.current_theme.get("biome_type", "town")

        if is_night:
            for sx, sy, sr in self.stars:
                pygame.draw.circle(self.canvas, (238, 242, 255), (sx, sy), sr)

        use_aa = AA_LEVELS[self.aa_idx] >= 2
        # Soft anti-aliased glowing sun / crescent moon
        if is_high:
            sun_x = int(WIDTH * 0.78 - (self.camera_x * 0.015) % 90)
            sun_y = 122
            sun_spr = self.get_sun_sprite(btype, is_night, self.current_theme["sky_top"])
            self.canvas.blit(sun_spr, sun_spr.get_rect(center=(sun_x, sun_y)))

        # Supersampled volumetric 2.5D clouds (zero jagged edges)
        cloud_col = self.current_theme["cloud"]
        for cx, cy, cw, _ in self.clouds:
            cspr = self.get_cloud_sprite(cw, cloud_col)
            self.canvas.blit(cspr, (int(cx), int(cy) - cspr.get_height() // 3))

        self.draw_ridge(self.far_ridge, self.current_theme["far_ridge"], 0.14)
        if is_high:
            self.canvas.blit(self.get_mist(self.current_theme["sky_bottom"]), (0, HEIGHT - 335))
        self.draw_bg_skyline()
        self.draw_ridge(self.mid_ridge, self.current_theme["mid_ridge"], 0.32)
        self.draw_live_biome_bg()
        self.draw_night_searchlights()

        for b in self.buildings:
            b.draw(self.canvas, self.camera_x)

        # Infinite analytic terrain in AA mode; precomputed segment in PILOT/STRIKE
        if self.infinite_world:
            start_wx = int(self.camera_x // 20) * 20 - 40
            vis_terrain = [(wx, int(self.terrain_y_at(wx))) for wx in range(start_wx, start_wx + WIDTH + 120, 20)]
        else:
            start_i = max(0, int(self.camera_x // 20) - 2)
            end_i = min(len(self.terrain), int((self.camera_x + WIDTH) // 20) + 4)
            vis_terrain = self.terrain[start_i:end_i]

        if len(vis_terrain) >= 2:
            body_pts = [(int(x - self.camera_x), y) for x, y in vis_terrain]
            body_pts.extend([(body_pts[-1][0] + 20, HEIGHT), (body_pts[0][0] - 20, HEIGHT)])
            aa_polygon(self.canvas, self.current_theme["ground_body"], body_pts, aa=use_aa)

            if is_high:
                strata_pts = [(int(x - self.camera_x), y + 14) for x, y in vis_terrain]
                strata_pts.extend([(int(x - self.camera_x), y + 38) for x, y in reversed(vis_terrain)])
                aa_polygon(self.canvas, darken(self.current_theme["ground_body"], 1.34), strata_pts, aa=use_aa)

            top_pts = [(int(x - self.camera_x), y) for x, y in vis_terrain]
            top_pts.extend([(int(x - self.camera_x), y + 14) for x, y in reversed(vis_terrain)])
            aa_polygon(self.canvas, self.current_theme["ground_top"], top_pts, aa=use_aa)
            rim_pts = [(int(x - self.camera_x), y) for x, y in vis_terrain]
            aa_lines(self.canvas, lighten(self.current_theme["ground_top"], 1.38), rim_pts, width=2, aa=use_aa)

        # ---- Redesigned Biome-Specific Surface Details ----
        if btype == "arctic" and len(vis_terrain) >= 2:
            # Polar aurora ribbon across upper sky
            for k in range(3):
                pts_a = [(sx, int(68 + k * 22 + math.sin(sx * 0.008 + self.wave_phase * 0.6 + k) * 16)) for sx in range(0, WIDTH + 40, 40)]
                aa_lines(self.canvas, (94, 242, 206) if k == 0 else (126, 212, 255), pts_a, width=2, aa=use_aa)
            # Floating icebergs & sea ice floes in water behind ship
            base_floe = int(self.camera_x // 340) * 340
            for fx_w in range(base_floe - 340, base_floe + WIDTH + 680, 340):
                fsx = int(fx_w - self.camera_x)
                fy = int(self.terrain_y_at(fx_w) + math.sin(self.wave_phase * 1.4 + fx_w) * 2.5)
                if -120 <= fsx <= WIDTH + 120:
                    floe_pts = [(fsx - 36, fy + 2), (fsx - 22, fy - 18), (fsx + 4, fy - 28), (fsx + 28, fy - 12), (fsx + 40, fy + 2)]
                    draw_sharp_poly(self.canvas, (226, 248, 255), floe_pts, (88, 148, 186), 2, aa=use_aa)
                    draw_sharp_poly(self.canvas, (158, 212, 238), [(fsx + 4, fy - 28), (fsx + 28, fy - 12), (fsx + 40, fy + 2), (fsx + 6, fy + 2)], None, 0, aa=use_aa)
            foam_pts = [(int(x - self.camera_x), int(y + math.sin(x * 0.03 + self.wave_phase * 2.0) * 3)) for x, y in vis_terrain]
            pygame.draw.lines(self.canvas, (222, 248, 255), False, foam_pts, 3)

        if is_high and btype in ("sea", "arctic"):
            glint_x = int(WIDTH * 0.78 - (self.camera_x * 0.02) % 80)
            for row in range(6):
                gy = HEIGHT - 122 + row * 18
                gw = 46 + row * 24 + int(math.sin(self.wave_phase * 2.5 + row) * 14)
                pygame.draw.line(self.canvas, (224, 244, 255), (glint_x - gw // 2, gy), (glint_x + gw // 2, gy), 2)

        if btype == "volcano" and len(vis_terrain) >= 2:
            # Glowing lava fissures beneath volcanic rock ridge
            base_lv = int(self.camera_x // 220) * 220
            for lx_w in range(base_lv - 220, base_lv + WIDTH + 440, 220):
                lsx = int(lx_w - self.camera_x)
                ly = int(self.terrain_y_at(lx_w)) + 26
                if -90 <= lsx <= WIDTH + 90:
                    pygame.draw.ellipse(self.canvas, (255, 92, 28), (lsx - 38, ly, 76, 12))
                    pygame.draw.ellipse(self.canvas, YELLOW, (lsx - 18, ly + 3, 36, 5))

        if btype == "wasteland" and len(vis_terrain) >= 2:
            # Bubbling toxic acid pools
            base_tx = int(self.camera_x // 260) * 260
            for tx_w in range(base_tx - 260, base_tx + WIDTH + 520, 260):
                tsx = int(tx_w - self.camera_x)
                ty = int(self.terrain_y_at(tx_w)) + 22
                if -90 <= tsx <= WIDTH + 90:
                    pygame.draw.ellipse(self.canvas, (138, 228, 48), (tsx - 40, ty, 80, 12))
                    pygame.draw.ellipse(self.canvas, (218, 255, 134), (tsx - 16, ty + 3, 32, 4))

        if btype in ("town", "cyber") and self.infinite_world and len(vis_terrain) >= 2:
            # Crisp infinite highway road + dashed lane markings under AA truck
            road_pts = [(int(x - self.camera_x), y + 4) for x, y in vis_terrain]
            pygame.draw.lines(self.canvas, (34, 38, 46) if btype == "town" else (24, 20, 48), False, road_pts, 12)
            dash_col = YELLOW if btype == "town" else (76, 248, 255)
            base_d = int(self.camera_x // 64) * 64
            for dx_w in range(base_d - 64, base_d + WIDTH + 128, 64):
                dsx = int(dx_w - self.camera_x)
                dy = int(self.terrain_y_at(dx_w)) + 4
                pygame.draw.line(self.canvas, dash_col, (dsx, dy), (dsx + 28, dy), 2)

        if self.trains and len(vis_terrain) >= 2:
            rail_pts = [(int(x - self.camera_x), y + 2) for x, y in vis_terrain if (self.infinite_world or 560 <= x <= self.world_width - 480)]
            if len(rail_pts) >= 2:
                # Railroad ties + crisp twin steel rails
                base_tie = int(self.camera_x // 28) * 28
                for tx_w in range(base_tie - 28, base_tie + WIDTH + 56, 28):
                    if not self.infinite_world and not (560 <= tx_w <= self.world_width - 480):
                        continue
                    tsx = int(tx_w - self.camera_x)
                    ty = int(self.terrain_y_at(tx_w))
                    pygame.draw.rect(self.canvas, (78, 52, 34), (tsx - 3, ty + 1, 6, 6))
                pygame.draw.lines(self.canvas, STEEL_LIGHT, False, rail_pts, 3)

        if btype == "sea" and len(vis_terrain) >= 2:
            foam_pts = [
                (int(x - self.camera_x), int(y + math.sin(x * 0.03 + self.wave_phase * 2.2) * 4))
                for x, y in vis_terrain
            ]
            pygame.draw.lines(self.canvas, (226, 248, 255), False, foam_pts, 4)
        elif btype == "arctic":
            pass  # Ocean icebergs already rendered above
        else:
            tcol = self.current_theme["tree_color"]
            thi = self.current_theme["tree_hi"]
            base_tree = self.get_tree_sprite(btype, tcol, thi)
            tw, th = base_tree.get_size()
            for x, y, h in self.trees:
                sx = int(x - self.camera_x)
                if -44 <= sx <= WIDTH + 44:
                    self.canvas.blit(base_tree, (sx - tw // 2, y - th + 6))

        for fd in self.fuel_depots:
            fd.draw(self.canvas, self.camera_x)
        for hg in self.hangars:
            hg.draw(self.canvas, self.camera_x)
        for tb in self.turbines:
            tb.draw(self.canvas, self.camera_x)
        for wt in self.watchtowers:
            wt.draw(self.canvas, self.camera_x)
        for rig in self.oil_rigs:
            rig.draw(self.canvas, self.camera_x)
        for bk in self.bunkers:
            bk.draw(self.canvas, self.camera_x)
        for ss in self.sam_sites:
            ss.draw(self.canvas, self.camera_x)
        for ac in self.ammo_crates:
            ac.draw(self.canvas, self.camera_x)
        for rd in self.radars:
            rd.draw(self.canvas, self.camera_x)
        for tr in self.trains:
            tr.draw(self.canvas, self.camera_x)
        for mx_b, my_b, mb in self.bullet_marks:
            smx = int(mx_b - self.camera_x)
            if -16 <= smx <= WIDTH + 16:
                mcol = (28, 34, 42) if mb == "mountain" else ((104, 72, 40) if mb == "desert" else (18, 16, 16))
                pygame.draw.ellipse(self.canvas, mcol, (smx - 6, int(my_b) - 2, 12, 5))
                pygame.draw.circle(self.canvas, (52, 48, 44), (smx, int(my_b)), 2)
        for cx, cy, cr in self.craters:
            scx = int(cx - self.camera_x)
            if -80 <= scx <= WIDTH + 80:
                pygame.draw.ellipse(self.canvas, (18, 16, 18), (scx - int(cr * 0.72), int(cy) - 5, int(cr * 1.44), 12))
                pygame.draw.ellipse(self.canvas, (44, 38, 34), (scx - int(cr * 0.55), int(cy) - 3, int(cr * 1.1), 8))
        for tk in self.trucks:
            tk.draw(self.canvas, self.camera_x)
        for ws in self.warships:
            ws.draw(self.canvas, self.camera_x, self.wave_phase)

        if self.state in ("PLAY_PILOT", "LEVEL_COMPLETE", "CAMPAIGN_WIN"):
            self.draw_extraction_zone()

        if isinstance(self.player, Plane):
            self.player.draw_shadow(self.canvas, self.camera_x, self.terrain_y_at(self.player.x))
        for ally in self.allies:
            ally.draw_shadow(self.canvas, self.camera_x, self.terrain_y_at(ally.x))
        for enemy in self.enemies:
            if isinstance(enemy, Plane):
                enemy.draw_shadow(self.canvas, self.camera_x, self.terrain_y_at(enemy.x))

        if self.state in ("PLAY_PILOT", "PLAY_STRIKE") and self.player and self.player.missiles > 0:
            lock = self.find_missile_target()
            if lock:
                lx = int(lock.x - self.camera_x)
                ly = int(lock.center_y if hasattr(lock, "center_y") else lock.y)
                if 0 <= lx <= WIDTH:
                    d = 28
                    pygame.draw.polygon(self.canvas, CYAN, [(lx, ly - d), (lx + d, ly), (lx, ly + d), (lx - d, ly)], 2)
                    self.draw_text("LOCK", self.small, CYAN, (lx, ly - d - 10), shadow=True)

        if self.player:
            self.player.draw(self.canvas, self.camera_x)
        for ally in self.allies:
            ally.draw(self.canvas, self.camera_x)
        for crate in self.crates:
            crate.draw(self.canvas, self.camera_x)
        for enemy in self.enemies:
            enemy.draw(self.canvas, self.camera_x)
        for bullet in self.bullets:
            bullet.draw(self.canvas, self.camera_x)
        for particle in self.particles:
            if is_high and particle.kind == "fire" and particle.life > particle.max_life * 0.55:
                px = int(particle.x - self.camera_x)
                py = int(particle.y)
                if -60 <= px <= WIDTH + 60:
                    self.canvas.blit(self._glow_fire, (px - 28, py - 28), special_flags=pygame.BLEND_RGB_ADD)
            particle.draw(self.canvas, self.camera_x)

        if is_hdr:
            if is_night:
                grade = self.get_grade("night", (12, 26, 48, 20))
            elif btype == "desert":
                grade = self.get_grade("desert", (46, 22, 6, 16))
            elif btype == "sea":
                grade = self.get_grade("sea", (8, 28, 44, 14))
            else:
                grade = self.get_grade("day", (10, 22, 36, 14))
            self.canvas.blit(grade, (0, 0))
            for bullet in self.bullets:
                bx, by = int(bullet.x - self.camera_x), int(bullet.y)
                if -30 <= bx <= WIDTH + 30 and bullet.kind == "shell":
                    px, py = int(bullet.prev_x - self.camera_x), int(bullet.prev_y)
                    pygame.draw.line(self.canvas, WHITE, (px, py), (bx, by), 1)
            self.canvas.blit(self.vignette_surf, (0, 0))
            pygame.draw.rect(self.canvas, (8, 10, 14), (0, 0, WIDTH, 12))
            pygame.draw.rect(self.canvas, (8, 10, 14), (0, HEIGHT - 12, WIDTH, 12))

        if self.weather_enabled and self.current_theme.get("rain"):
            for rx, ry, rlen in self.rain_drops:
                pygame.draw.line(self.canvas, (186, 208, 228), (int(rx), int(ry)), (int(rx - 4), int(ry + rlen)), 1)

        # ---- Crisp Tactical HUD ----
        hud_h = 134 if self.state in ("PLAY_PILOT", "PLAY_STRIKE") else 116
        self.canvas.blit(self.get_panel(348, hud_h), (14, 12))
        pygame.draw.rect(self.canvas, PANEL_BORDER, (14, 12, 348, hud_h), 1, border_radius=6)
        self.canvas.blit(self.render_text_cached(f"SCORE {self.score:06d}    $ {self.credits}", self.small, WHITE), (26, 20))
        if self.state == "PLAY_PILOT":
            spec = LEVEL_SPECS[min(self.level - 1, len(LEVEL_SPECS) - 1)]
            self.canvas.blit(self.render_text_cached(f"LVL {self.level}/{len(LEVEL_SPECS)} {spec['name']}  ({spec['biome']})", self.small, CYAN), (26, 40))
            if self.player:
                pygame.draw.rect(self.canvas, (48, 56, 66), (26, 63, 220, 14), border_radius=3)
                hp_ratio = clamp(self.player.hp / max(1, self.player.max_hp), 0, 1)
                hp_color = GREEN if hp_ratio > 0.5 else (ORANGE if hp_ratio > 0.25 else RED)
                pygame.draw.rect(self.canvas, hp_color, (26, 63, int(220 * hp_ratio), 14), border_radius=3)
                pygame.draw.rect(self.canvas, OUTLINE, (26, 63, 220, 14), 1, border_radius=3)
                self.canvas.blit(self.render_text_cached("HULL", self.small, WHITE), (254, 61))
                k_b = pygame.key.name(self.keybinds["bomb"]).upper()
                k_m = pygame.key.name(self.keybinds["missile"]).upper()
                k_c = pygame.key.name(self.keybinds["flares"]).upper()
                k_v = pygame.key.name(self.keybinds["repair"]).upper()
                w_text = f"[{k_b}]BMB:{self.player.bombs} [{k_m}]MSL:{self.player.missiles} [{k_c}]FLR:{self.player.flares} [{k_v}]REP:{self.player.repair_kits}"
                self.canvas.blit(self.render_text_cached(w_text, self.small, YELLOW), (26, 88))
                # Boost bar (moved here from update() bug)
                pygame.draw.rect(self.canvas, (48, 56, 66), (26, 114, 180, 9), border_radius=3)
                pygame.draw.rect(self.canvas, ORANGE if self.player.boosting else CYAN, (26, 114, int(180 * self.player.boost_fuel / 100.0), 9), border_radius=3)
                pygame.draw.rect(self.canvas, OUTLINE, (26, 114, 180, 9), 1, border_radius=3)
                self.canvas.blit(self.render_text_cached("BOOST", self.small, CYAN), (214, 109))
        elif self.state == "PLAY_STRIKE":
            self.canvas.blit(self.render_text_cached(f"DOGFIGHT WAVE {self.wave}  AIR:{self.strike_air_kills} GND:{self.strike_ground_kills}", self.small, CYAN), (26, 40))
            if self.player:
                pygame.draw.rect(self.canvas, (48, 56, 66), (26, 63, 220, 14), border_radius=3)
                hp_ratio = clamp(self.player.hp / max(1, self.player.max_hp), 0, 1)
                hp_color = GREEN if hp_ratio > 0.5 else (ORANGE if hp_ratio > 0.25 else RED)
                pygame.draw.rect(self.canvas, hp_color, (26, 63, int(220 * hp_ratio), 14), border_radius=3)
                pygame.draw.rect(self.canvas, OUTLINE, (26, 63, 220, 14), 1, border_radius=3)
                self.canvas.blit(self.render_text_cached("HULL", self.small, WHITE), (254, 61))
                k_b = pygame.key.name(self.keybinds["bomb"]).upper()
                k_m = pygame.key.name(self.keybinds["missile"]).upper()
                k_c = pygame.key.name(self.keybinds["flares"]).upper()
                k_v = pygame.key.name(self.keybinds["repair"]).upper()
                w_text = f"[{k_b}]BMB:{self.player.bombs} [{k_m}]MSL:{self.player.missiles} [{k_c}]FLR:{self.player.flares} [{k_v}]REP:{self.player.repair_kits}"
                self.canvas.blit(self.render_text_cached(w_text, self.small, YELLOW), (26, 88))
                pygame.draw.rect(self.canvas, (48, 56, 66), (26, 114, 180, 9), border_radius=3)
                pygame.draw.rect(self.canvas, ORANGE if self.player.boosting else CYAN, (26, 114, int(180 * self.player.boost_fuel / 100.0), 9), border_radius=3)
                pygame.draw.rect(self.canvas, OUTLINE, (26, 114, 180, 9), 1, border_radius=3)
                self.canvas.blit(self.render_text_cached("BOOST", self.small, CYAN), (214, 109))
        else:
            self.canvas.blit(self.render_text_cached(f"WAVE {self.wave}   ENEMY: {len(self.enemies)}   ALLY: {len(self.allies)}", self.small, OFF_WHITE), (26, 40))
            if self.player:
                pygame.draw.rect(self.canvas, (48, 56, 66), (26, 63, 220, 14), border_radius=3)
                hp_ratio = clamp(self.player.hp / max(1, self.player.max_hp), 0, 1)
                hp_color = GREEN if hp_ratio > 0.5 else (ORANGE if hp_ratio > 0.25 else RED)
                pygame.draw.rect(self.canvas, hp_color, (26, 63, int(220 * hp_ratio), 14), border_radius=3)
                pygame.draw.rect(self.canvas, OUTLINE, (26, 63, 220, 14), 1, border_radius=3)
                aa_lbl = AA_BIOMES[self.selected_aa_biome_idx]["hud_label"]
                self.canvas.blit(self.render_text_cached(aa_lbl, self.small, WHITE), (254, 61))
                sup = "[F] SUPPORT: READY" if self.support_cooldown <= 0 else f"[F] SUPPORT: {self.support_cooldown // 60 + 1}s"
                dist_m = int(abs(self.player.x) / 25)
                self.canvas.blit(self.render_text_cached(f"{sup}   [A/D] {dist_m}m", self.small, GREEN if self.support_cooldown <= 0 else MUTED), (26, 88))

        # Boss Health Bar (fixed: now renders on top of world!)
        bosses = [e for e in self.enemies if isinstance(e, Plane) and e.enemy_type == "boss"]
        if bosses:
            boss = bosses[0]
            bw, bh = 420, 18
            bx = (WIDTH - bw) // 2
            by = 20
            pygame.draw.rect(self.canvas, INK, (bx - 4, by - 4, bw + 8, bh + 8), border_radius=6)
            pygame.draw.rect(self.canvas, (52, 22, 26), (bx, by, bw, bh), border_radius=4)
            pygame.draw.rect(self.canvas, RED, (bx, by, int(bw * clamp(boss.hp / max(1, boss.max_hp), 0, 1)), bh), border_radius=4)
            self.draw_text(f"BOSS DREADNOUGHT  {max(0, int(boss.hp))}/{boss.max_hp}", self.small, YELLOW, (WIDTH // 2, by + bh + 14), shadow=True)

        if self.state == "PLAY_PILOT" and self.player:
            bar_w = 310
            bar_x = WIDTH - bar_w - 22
            self.canvas.blit(self.get_panel(bar_w + 16, 46), (bar_x - 8, 12))
            pygame.draw.rect(self.canvas, PANEL_BORDER, (bar_x - 8, 12, bar_w + 16, 46), 1, border_radius=6)
            prog = clamp(self.player.x / max(1, self.world_width - 150), 0.0, 1.0)
            rem_m = max(0, int((self.world_width - 150 - self.player.x) / 100))
            self.canvas.blit(self.render_text_cached(f"TO EXTRACT: {rem_m}m  ({int(prog * 100)}%)", self.small, OFF_WHITE), (bar_x, 18))
            pygame.draw.rect(self.canvas, (52, 60, 72), (bar_x, 38, bar_w, 10), border_radius=4)
            pygame.draw.rect(self.canvas, GREEN, (bar_x, 38, int(bar_w * prog), 10), border_radius=4)
            pygame.draw.circle(self.canvas, WHITE, (int(bar_x + bar_w * prog), 43), 6)

        if self.banner_timer > 0:
            if self.state == "PLAY_PILOT":
                spec = LEVEL_SPECS[min(self.level - 1, len(LEVEL_SPECS) - 1)]
                self.draw_text(f"SECTOR {self.level}: {spec['name']}", self.big, self.current_theme["hud_title_color"], (WIDTH // 2, 145))
            else:
                self.draw_text(f"WAVE {self.wave}", self.big, INK, (WIDTH // 2, 145))

        if self.state == "PLAY_AA":
            mx, my = self.window_to_canvas(pygame.mouse.get_pos())
            mx, my = int(mx), int(my)
            pygame.draw.circle(self.canvas, RED, (mx, my), 13, 2)
            pygame.draw.line(self.canvas, RED, (mx - 20, my), (mx - 6, my), 2)
            pygame.draw.line(self.canvas, RED, (mx + 6, my), (mx + 20, my), 2)
            pygame.draw.line(self.canvas, RED, (mx, my - 20), (mx, my - 6), 2)
            pygame.draw.line(self.canvas, RED, (mx, my + 6), (mx, my + 20), 2)
            pygame.draw.circle(self.canvas, WHITE, (mx, my), 2)

        if self.show_fps:
            fps_val = int(self.clock.get_fps())
            rw, rh = self.screen.get_size()
            fps_txt = f"{self.graphics_mode} | AA:{AA_LABELS[AA_LEVELS[self.aa_idx]]} | {rw}x{rh} | FPS {fps_val}"
            self.canvas.blit(self.get_panel(326, 26), (WIDTH - 340, HEIGHT - 36))
            self.canvas.blit(self.render_text_cached(fps_txt, self.small, YELLOW), (WIDTH - 330, HEIGHT - 31))

    # -----------------------------------------------------------------------
    # Menus & Screens
    # -----------------------------------------------------------------------

    def draw_level_select(self):
        self.clickable_rects.clear()
        self.canvas.blit(self.get_gradient((26, 40, 58), (64, 88, 114)), (0, 0))
        max_page = (len(LEVEL_SPECS) - 1) // LEVELS_PER_PAGE
        start_idx = self.level_page * LEVELS_PER_PAGE
        page_specs = LEVEL_SPECS[start_idx : start_idx + LEVELS_PER_PAGE]

        self.draw_text("SECTOR NAVIGATION MAP", self.big, WHITE, (WIDTH // 2, 68), shadow=True)
        self.draw_text(
            f"50 PROCEDURAL SECTORS  —  PAGE {self.level_page + 1} / {max_page + 1}  (SECTORS {start_idx + 1}-{min(len(LEVEL_SPECS), start_idx + LEVELS_PER_PAGE)})",
            self.med, CYAN, (WIDTH // 2, 116)
        )

        card_w, card_h, gap = 216, 290, 26
        total_w = 5 * card_w + 4 * gap
        start_x = (WIDTH - total_w) // 2
        card_y = 190
        line_y = card_y + card_h // 2
        pygame.draw.line(self.canvas, (94, 122, 152), (start_x + 40, line_y), (start_x + total_w - 40, line_y), 4)

        for local_i, spec in enumerate(page_specs):
            global_i = start_idx + local_i
            cx = start_x + local_i * (card_w + gap)
            rect = pygame.Rect(cx, card_y, card_w, card_h)
            self.clickable_rects.append((rect, f"lvl:{global_i}"))

            is_sel = global_i == self.selected_level_idx
            cleared = (global_i + 1) in self.cleared_levels
            unlocked = self.is_level_unlocked(global_i + 1)

            self.canvas.blit(self.get_panel(card_w, card_h, (16, 22, 30, 232) if is_sel else ((14, 18, 24, 218) if not unlocked else (22, 30, 40, 206))), (cx, card_y))
            border_col = RED_DARK if not unlocked else (YELLOW if is_sel else (GREEN if cleared else (86, 108, 134)))
            pygame.draw.rect(self.canvas, border_col, rect, 3 if is_sel else 2, border_radius=10)

            px, py, pw, ph = cx + 10, card_y + 12, card_w - 20, 64
            pygame.draw.rect(self.canvas, spec["sky_top"], (px, py, pw, ph // 2))
            pygame.draw.rect(self.canvas, spec["sky_bottom"], (px, py + ph // 2, pw, ph // 2))
            pygame.draw.rect(self.canvas, spec["ground_top"], (px, py + 50, pw, 14))
            pygame.draw.rect(self.canvas, spec["mid_ridge"], (px + 16, py + 26, 22, 26))
            pygame.draw.rect(self.canvas, spec["mid_ridge"], (px + 52, py + 18, 28, 34))
            pygame.draw.rect(self.canvas, RED, (px + 124, py + 38, 18, 14))
            pygame.draw.rect(self.canvas, OUTLINE, (px, py, pw, ph), 1)

            self.draw_text(f"{global_i + 1}. {spec['name']}", self.small, WHITE, (cx + card_w // 2, card_y + 98))
            self.draw_text(spec["biome"], self.small, CYAN, (cx + card_w // 2, card_y + 122))
            self.draw_text(f"AA GUNS: {spec['turrets']}  AIR: {spec['patrols']}", self.small, OFF_WHITE, (cx + card_w // 2, card_y + 156))
            extra_line = f"FLEET: {min(6, 2 + (global_i + 1) // 6)} SHIPS  DEPOTS: {spec['fuel_depots']}" if spec.get("biome_type") == "sea" else f"TRAINS: {spec['trains']}  DEPOTS: {spec['fuel_depots']}"
            self.draw_text(extra_line, self.small, OFF_WHITE, (cx + card_w // 2, card_y + 178))
            self.draw_text(f"REWARD: ${spec['reward']}", self.small, YELLOW, (cx + card_w // 2, card_y + 204))

            if not unlocked:
                # Crisp vector padlock badge
                lx, ly = cx + card_w // 2, card_y + 236
                pygame.draw.arc(self.canvas, RED, (lx - 9, ly - 17, 18, 18), 0, math.pi, 3)
                pygame.draw.rect(self.canvas, RED_DARK, (lx - 11, ly - 8, 22, 16), border_radius=3)
                pygame.draw.rect(self.canvas, RED, (lx - 11, ly - 8, 22, 16), 2, border_radius=3)
                self.draw_text(f"LOCKED (CLR #{global_i})", self.small, RED, (cx + card_w // 2, card_y + 264))
            else:
                status = "CLEARED" if cleared else ("READY" if is_sel else f"KEY {local_i + 1}")
                st_col = GREEN if cleared else (YELLOW if is_sel else OFF_WHITE)
                self.draw_text(status, self.med, st_col, (cx + card_w // 2, card_y + 252))

        prev_rect = pygame.Rect(start_x, 510, 150, 42)
        next_rect = pygame.Rect(start_x + total_w - 150, 510, 150, 42)
        self.clickable_rects.append((prev_rect, "page:prev"))
        self.clickable_rects.append((next_rect, "page:next"))
        pygame.draw.rect(self.canvas, (22, 30, 40) if self.level_page > 0 else (34, 42, 54), prev_rect, border_radius=8)
        pygame.draw.rect(self.canvas, CYAN if self.level_page > 0 else MUTED, prev_rect, 2, border_radius=8)
        self.draw_text("< PREV PAGE", self.small, WHITE if self.level_page > 0 else MUTED, prev_rect.center)
        pygame.draw.rect(self.canvas, (22, 30, 40) if self.level_page < max_page else (34, 42, 54), next_rect, border_radius=8)
        pygame.draw.rect(self.canvas, CYAN if self.level_page < max_page else MUTED, next_rect, 2, border_radius=8)
        self.draw_text("NEXT PAGE >", self.small, WHITE if self.level_page < max_page else MUTED, next_rect.center)

        sel = LEVEL_SPECS[self.selected_level_idx]
        self.draw_text(f"SECTOR {self.selected_level_idx + 1}/{TOTAL_LEVELS} — {sel['name']}  ({sel['length'] // 100}m)", self.font, WHITE, (WIDTH // 2, 531))
        self.draw_text("1-5 / ARROWS / UP-DOWN PAGE / CLICK    ENTER - LAUNCH    H - HANGAR    ESC - BACK", self.small, OFF_WHITE, (WIDTH // 2, 628))

    def draw_aa_biome_select(self):
        self.clickable_rects.clear()
        self.canvas.blit(self.get_gradient((26, 40, 58), (62, 86, 114)), (0, 0))
        self.draw_text("AA DEFENSE  —  SELECT BIOME", self.big, WHITE, (WIDTH // 2, 74), shadow=True)
        self.draw_text("EACH BIOME MOUNTS YOUR AA GUN ON A UNIQUE PLATFORM", self.med, CYAN, (WIDTH // 2, 124))

        card_w, card_h, gap_x, gap_y = 276, 198, 22, 22
        total_w = 4 * card_w + 3 * gap_x
        start_x = (WIDTH - total_w) // 2
        grid_y = 158

        for i, spec in enumerate(AA_BIOMES):
            col_i = i % 4
            row_i = i // 4
            cx = start_x + col_i * (card_w + gap_x)
            cy = grid_y + row_i * (card_h + gap_y)
            rect = pygame.Rect(cx, cy, card_w, card_h)
            self.clickable_rects.append((rect, f"aab:{i}"))
            is_sel = i == self.selected_aa_biome_idx
            pal = BIOME_PALETTES[spec["palette_idx"]]

            self.canvas.blit(self.get_panel(card_w, card_h, (16, 22, 30, 234) if is_sel else (22, 30, 40, 206)), (cx, cy))
            pygame.draw.rect(self.canvas, YELLOW if is_sel else (86, 110, 136), rect, 3 if is_sel else 2, border_radius=8)

            px, py, pw, ph = cx + 12, cy + 12, card_w - 24, 68
            pygame.draw.rect(self.canvas, pal["sky_top"], (px, py, pw, ph // 2))
            pygame.draw.rect(self.canvas, pal["sky_bottom"], (px, py + ph // 2, pw, ph // 2))
            pygame.draw.rect(self.canvas, pal["ground_top"], (px, py + 50, pw, 18))
            bid = spec["id"]
            if bid == "arctic":
                pygame.draw.line(self.canvas, (94, 242, 206), (px + 12, py + 16), (px + pw - 12, py + 12), 2)
                pygame.draw.polygon(self.canvas, (230, 248, 255), [(px + 178, py + 52), (px + 196, py + 28), (px + 220, py + 52)])
                pygame.draw.polygon(self.canvas, (64, 80, 96), [(px + 42, py + 54), (px + 132, py + 54), (px + 140, py + 42), (px + 48, py + 42)])
            elif bid == "sea":
                pygame.draw.line(self.canvas, (222, 248, 255), (px + 4, py + 52), (px + pw - 4, py + 52), 2)
                pygame.draw.polygon(self.canvas, (64, 80, 96), [(px + 68, py + 54), (px + 176, py + 54), (px + 186, py + 42), (px + 76, py + 42)])
            elif bid == "desert":
                pygame.draw.line(self.canvas, STEEL_LIGHT, (px, py + 52), (px + pw, py + 52), 2)
                pygame.draw.rect(self.canvas, (52, 66, 82), (px + 72, py + 36, 98, 16), border_radius=2)
            elif bid == "volcano":
                pygame.draw.polygon(self.canvas, (44, 24, 24), [(px + 150, py + 52), (px + 196, py + 18), (px + 236, py + 52)])
                pygame.draw.ellipse(self.canvas, (255, 92, 28), (px + 40, py + 56, 72, 8))
            elif bid == "wasteland":
                pygame.draw.ellipse(self.canvas, (148, 238, 52), (px + 128, py + 56, 72, 8))
                pygame.draw.rect(self.canvas, OLIVE, (px + 48, py + 38, 44, 14))
            elif bid == "cyber":
                for bx_i in (18, 56, 174, 206):
                    pygame.draw.rect(self.canvas, (28, 22, 56), (px + bx_i, py + 16, 26, 36))
                pygame.draw.line(self.canvas, (76, 248, 255), (px, py + 56), (px + pw, py + 56), 2)
            elif bid == "snow":
                pygame.draw.polygon(self.canvas, (226, 238, 248), [(px + 148, py + 52), (px + 196, py + 16), (px + 240, py + 52)])
                pygame.draw.rect(self.canvas, (218, 232, 242), (px + 54, py + 38, 46, 14))
            else:
                for bx_i in (18, 56, 174, 206):
                    pygame.draw.rect(self.canvas, (66, 86, 110), (px + bx_i, py + 18, 26, 34))
                pygame.draw.rect(self.canvas, OLIVE, (px + 98, py + 38, 46, 14))
            pygame.draw.rect(self.canvas, OUTLINE, (px, py, pw, ph), 2)

            self.draw_text(f"{i + 1}. {spec['name']}", self.small, WHITE, (cx + card_w // 2, cy + 100))
            self.draw_text(spec["platform"], self.small, CYAN, (cx + card_w // 2, cy + 124))
            self.draw_text("LAUNCH (ENTER)" if is_sel else f"KEY {i + 1}", self.med, YELLOW if is_sel else OFF_WHITE, (cx + card_w // 2, cy + 164))

        self.draw_text("1-8 / ARROWS / CLICK TO SELECT    ENTER  -  LAUNCH    ESC  -  BACK", self.small, OFF_WHITE, (WIDTH // 2, 628))

    def draw_shop(self):
        self.clickable_rects.clear()
        self.canvas.blit(self.get_gradient((136, 166, 198), (218, 230, 240)), (0, 0))
        self.draw_text("HANGAR & ARMORY", self.big, INK, (WIDTH // 2, 68))
        self.canvas.blit(self.get_panel(230, 38), (WIDTH - 260, 44))
        self.draw_text(f"CREDITS  $ {self.credits}", self.med, YELLOW, (WIDTH - 145, 63))

        card_w, card_h, gap_x, gap_y = 368, 152, 24, 16
        start_x = (WIDTH - (3 * card_w + 2 * gap_x)) // 2
        grid_y = 112

        for i, spec in enumerate(PLANE_SPECS):
            col_i = i % 3
            row_i = i // 3
            cx = start_x + col_i * (card_w + gap_x)
            cy = grid_y + row_i * (card_h + gap_y)
            rect = pygame.Rect(cx, cy, card_w, card_h)
            self.clickable_rects.append((rect, f"plane:{i}"))

            is_sel = i == self.selected_plane_idx
            is_eq = spec["id"] == self.equipped_plane_id
            owned = spec["id"] in self.owned_planes

            self.canvas.blit(self.get_panel(card_w, card_h, (16, 22, 30, 232) if is_sel else (24, 30, 40, 210)), (cx, cy))
            border_col = GREEN if is_eq else (YELLOW if is_sel else (86, 98, 112))
            pygame.draw.rect(self.canvas, border_col, rect, 3 if is_sel or is_eq else 1, border_radius=8)

            self.canvas.blit(self.get_panel(134, 62, (226, 234, 244, 244)), (cx + 12, cy + 44))
            spr_scaled = self.shop_plane_sprites[spec["id"]]
            self.canvas.blit(spr_scaled, spr_scaled.get_rect(center=(cx + 79, cy + 75)))

            self.draw_text(f"{i + 1}. {spec['name']}", self.med, WHITE, (cx + card_w // 2, cy + 22))
            info_x = cx + 258
            self.draw_text(spec["role"], self.small, OFF_WHITE, (info_x, cy + 54))
            self.draw_text(f"HP:{spec['hp']} SPD:{spec['speed']:.1f} DMG:{spec['cannon_dmg']}", self.small, OFF_WHITE, (info_x, cy + 76))
            self.draw_text(f"BMB:{spec['bombs']}  MSL:{spec['missiles']}", self.small, CYAN, (info_x, cy + 98))

            if is_eq:
                btn_text, btn_col = "EQUIPPED", GREEN
            elif owned:
                btn_text, btn_col = "SELECT (ENTER)", CYAN
            else:
                btn_text = f"BUY  $ {spec['cost']}"
                btn_col = YELLOW if self.credits >= spec["cost"] else RED
            self.draw_text(btn_text, self.med, btn_col, (cx + card_w // 2, cy + 128))

        self.draw_text("GLOBAL AIRCRAFT UPGRADES", self.med, INK, (WIDTH // 2, 460))
        upg_items = [
            ("armor", "Q  ARMOR (+25 HP)", GREEN),
            ("cannon", "E  CANNON (+DMG)", ORANGE),
            ("bombs", "R  BOMB BAY (+3 / +PWR)", YELLOW),
            ("missiles", "T  MISSILES (+2)", CYAN),
        ]
        u_w, u_h, gap = 278, 112, 22
        u_start_x = (WIDTH - (4 * u_w + 3 * gap)) // 2
        u_y = 486
        for i, (key, label, col) in enumerate(upg_items):
            ux = u_start_x + i * (u_w + gap)
            urect = pygame.Rect(ux, u_y, u_w, u_h)
            self.clickable_rects.append((urect, f"upg:{key}"))
            self.canvas.blit(self.get_panel(u_w, u_h), (ux, u_y))
            pygame.draw.rect(self.canvas, col, urect, 2, border_radius=8)

            lvl = self.upgrades[key]
            self.draw_text(label, self.small, WHITE, (ux + u_w // 2, u_y + 24))
            for p in range(self.max_upgrade_level):
                px = ux + 44 + p * 40
                pygame.draw.rect(self.canvas, col if p < lvl else (60, 68, 78), (px, u_y + 46, 30, 12), border_radius=3)
            if lvl >= self.max_upgrade_level:
                self.draw_text("MAX LEVEL", self.med, GREEN, (ux + u_w // 2, u_y + 88))
            else:
                cost = self.upgrade_cost(key)
                self.draw_text(f"UPGRADE  $ {cost}", self.med, YELLOW if self.credits >= cost else RED, (ux + u_w // 2, u_y + 88))

        if self.shop_feedback_timer > 0 and self.shop_feedback:
            self.draw_text(self.shop_feedback, self.med, INK, (WIDTH // 2, 608))
        self.draw_text("CLICK OR USE KEYS (1-6 / ENTER / Q-E-R-T)     ESC  -  BACK", self.small, INK, (WIDTH // 2, 668))

    def draw_settings(self):
        self.clickable_rects.clear()
        self.canvas.blit(self.get_gradient((24, 36, 52), (56, 76, 100)), (0, 0))
        self.draw_text("SETTINGS", self.big, WHITE, (WIDTH // 2, 64), shadow=True)

        diff_label = {1: "STANDARD", 2: "VETERAN", 3: "ACE"}[self.difficulty]
        gfx_col = {"NORMAL": OFF_WHITE, "HIGH": CYAN, "HDR": YELLOW}[self.graphics_mode]
        res_w, res_h = RESOLUTIONS[self.resolution_idx]
        res_label = f"{res_w} x {res_h}"

        bw, bh = 620, 42
        bx = (WIDTH - bw) // 2
        y0 = 104
        step = 47

        # Dedicated Resolution row with Decrease (-) and Increase (+) buttons
        res_rect = pygame.Rect(bx, y0, bw, bh)
        pygame.draw.rect(self.canvas, (16, 24, 34), res_rect, border_radius=8)
        pygame.draw.rect(self.canvas, CYAN, res_rect, 2, border_radius=8)
        self.canvas.blit(self.render_text_cached("RESOLUTION ( [ / ] )", self.med, WHITE), (bx + 22, y0 + 11))
        dec_rect = pygame.Rect(bx + bw - 236, y0 + 5, 40, 32)
        inc_rect = pygame.Rect(bx + bw - 54, y0 + 5, 40, 32)
        self.clickable_rects.append((dec_rect, "set:res_dec"))
        self.clickable_rects.append((inc_rect, "set:res_inc"))
        pygame.draw.rect(self.canvas, (30, 52, 74), dec_rect, border_radius=6)
        pygame.draw.rect(self.canvas, CYAN, dec_rect, 1, border_radius=6)
        self.draw_text("-", self.med, WHITE, dec_rect.center)
        self.draw_text(res_label, self.med, YELLOW, (bx + bw - 125, y0 + 21))
        pygame.draw.rect(self.canvas, (30, 52, 74), inc_rect, border_radius=6)
        pygame.draw.rect(self.canvas, CYAN, inc_rect, 1, border_radius=6)
        self.draw_text("+", self.med, WHITE, inc_rect.center)

        # Dedicated Anti-Aliasing row: OFF | 2X | 4X | 8X buttons
        aa_y = y0 + step
        aa_rect = pygame.Rect(bx, aa_y, bw, bh)
        pygame.draw.rect(self.canvas, (16, 24, 34), aa_rect, border_radius=8)
        pygame.draw.rect(self.canvas, YELLOW, aa_rect, 2, border_radius=8)
        self.canvas.blit(self.render_text_cached(f"AA: {AA_DESCS[AA_LEVELS[self.aa_idx]]} (A)", self.med, WHITE), (bx + 22, aa_y + 11))
        btn_w = 54
        gap = 8
        aa_start_x = bx + bw - (len(AA_LEVELS) * btn_w + (len(AA_LEVELS) - 1) * gap) - 14
        for idx, lvl in enumerate(AA_LEVELS):
            r = pygame.Rect(aa_start_x + idx * (btn_w + gap), aa_y + 5, btn_w, 32)
            self.clickable_rects.append((r, f"set:aa:{idx}"))
            active = (idx == self.aa_idx)
            pygame.draw.rect(self.canvas, (44, 72, 102) if active else (24, 34, 46), r, border_radius=6)
            pygame.draw.rect(self.canvas, YELLOW if active else (78, 100, 126), r, 2 if active else 1, border_radius=6)
            self.draw_text(AA_LABELS[lvl], self.small, YELLOW if active else OFF_WHITE, r.center)

        rows = [
            ("set:scale_filter", "SCALE FILTER", self.scale_filter, CYAN if self.scale_filter == "SMOOTH" else OFF_WHITE),
            ("set:graphics", "GRAPHICS QUALITY (G)", "CINEMA HDR" if self.graphics_mode == "HDR" else self.graphics_mode, gfx_col),
            ("set:fullscreen", "FULLSCREEN (F)", "ON" if self.fullscreen else "OFF", GREEN if self.fullscreen else OFF_WHITE),
            ("set:difficulty", "DIFFICULTY (+/-)", diff_label, YELLOW),
            ("set:shake", "SCREEN SHAKE", "ON" if self.screen_shake_enabled else "OFF", GREEN if self.screen_shake_enabled else RED),
            ("set:weather", "WEATHER / RAIN", "ON" if self.weather_enabled else "OFF", GREEN if self.weather_enabled else RED),
            ("set:fps", "SHOW FPS COUNTER", "ON" if self.show_fps else "OFF", GREEN if self.show_fps else OFF_WHITE),
            ("set:sfx", "SOUND FX TOGGLE", "ON" if self.sfx_enabled else "OFF", GREEN if self.sfx_enabled else OFF_WHITE),
        ]
        for i, (act, label, val, vcol) in enumerate(rows):
            by = y0 + (i + 2) * step
            rect = pygame.Rect(bx, by, bw, bh)
            self.clickable_rects.append((rect, act))
            pygame.draw.rect(self.canvas, (18, 26, 36), rect, border_radius=8)
            pygame.draw.rect(self.canvas, (92, 118, 148), rect, 2, border_radius=8)
            self.canvas.blit(self.render_text_cached(label, self.med, WHITE), (bx + 22, by + 11))
            self.draw_text(val, self.med, vcol, (bx + bw - 92, by + 21))

        kb_rect = pygame.Rect(bx, 586, 298, 48)
        bk_rect = pygame.Rect(bx + 322, 586, 298, 48)
        self.clickable_rects.append((kb_rect, "set:keybinds"))
        self.clickable_rects.append((bk_rect, "set:back"))
        pygame.draw.rect(self.canvas, (26, 52, 74), kb_rect, border_radius=8)
        pygame.draw.rect(self.canvas, CYAN, kb_rect, 2, border_radius=8)
        self.draw_text("KEY BINDINGS (K)", self.med, CYAN, kb_rect.center)
        pygame.draw.rect(self.canvas, (34, 42, 52), bk_rect, border_radius=8)
        pygame.draw.rect(self.canvas, OFF_WHITE, bk_rect, 2, border_radius=8)
        self.draw_text("BACK (ESC)", self.med, WHITE, bk_rect.center)
        self.draw_text("USE - / + OR [ / ] FOR RESOLUTION    CLICK TO TOGGLE    ESC - BACK", self.small, OFF_WHITE, (WIDTH // 2, 660))

    def draw_keybinds(self):
        self.clickable_rects.clear()
        self.canvas.blit(self.get_gradient((22, 32, 46), (50, 68, 92)), (0, 0))
        self.draw_text("KEY BINDINGS", self.big, WHITE, (WIDTH // 2, 68), shadow=True)
        self.draw_text("CLICK AN ACTION THEN PRESS ANY KEY TO REBIND", self.small, CYAN, (WIDTH // 2, 118))

        items = [
            ("thrust", "THRUST / SPEED UP"),
            ("dive", "DIVE / BRAKE"),
            ("pitch_up", "PITCH UP / LEFT"),
            ("pitch_down", "PITCH DOWN / RIGHT"),
            ("fire", "CANNON FIRE"),
            ("bomb", "DROP BOMB"),
            ("missile", "HOMING MISSILE"),
            ("boost", "AFTERBURNER BOOST"),
            ("flares", "DEFENSIVE FLARES"),
            ("repair", "REPAIR KIT (+45 HP)"),
            ("support", "AA AIR SUPPORT"),
            ("pause", "PAUSE GAME"),
        ]
        col_w, row_h = 460, 48
        gap_x = 48
        sx = (WIDTH - (2 * col_w + gap_x)) // 2
        for i, (key, label) in enumerate(items):
            col_i = i // 6
            row_i = i % 6
            x = sx + col_i * (col_w + gap_x)
            y = 160 + row_i * (row_h + 16)
            rect = pygame.Rect(x, y, col_w, row_h)
            self.clickable_rects.append((rect, f"kb:{key}"))
            waiting = self.rebinding_action == key
            pygame.draw.rect(self.canvas, (52, 42, 18) if waiting else (18, 26, 36), rect, border_radius=8)
            pygame.draw.rect(self.canvas, YELLOW if waiting else CYAN, rect, 2, border_radius=8)
            self.canvas.blit(self.render_text_cached(label, self.small, WHITE), (x + 20, y + 16))
            kname = "PRESS KEY..." if waiting else pygame.key.name(self.keybinds[key]).upper()
            self.draw_text(kname, self.med, YELLOW if waiting else GREEN, (x + col_w - 92, y + 24))

        rst_rect = pygame.Rect(WIDTH // 2 - 270, 586, 250, 48)
        bck_rect = pygame.Rect(WIDTH // 2 + 20, 586, 250, 48)
        self.clickable_rects.append((rst_rect, "kb:reset"))
        self.clickable_rects.append((bck_rect, "kb:back"))
        pygame.draw.rect(self.canvas, (58, 32, 32), rst_rect, border_radius=8)
        pygame.draw.rect(self.canvas, RED, rst_rect, 2, border_radius=8)
        self.draw_text("RESET DEFAULTS", self.med, WHITE, rst_rect.center)
        pygame.draw.rect(self.canvas, (26, 46, 62), bck_rect, border_radius=8)
        pygame.draw.rect(self.canvas, OFF_WHITE, bck_rect, 2, border_radius=8)
        self.draw_text("DONE (ESC)", self.med, WHITE, bck_rect.center)

    def draw_paused(self):
        self.clickable_rects.clear()
        self.canvas.blit(self._pause_shade, (0, 0))
        self.draw_text("PAUSED", self.big, YELLOW, (WIDTH // 2, 220), shadow=True)
        btns = [
            ("pause:resume", "RESUME GAME", GREEN),
            ("pause:settings", "SETTINGS & KEYBINDS", CYAN),
            ("pause:menu", "MAIN MENU", RED),
        ]
        for i, (act, label, col) in enumerate(btns):
            rect = pygame.Rect(WIDTH // 2 - 170, 300 + i * 74, 340, 54)
            self.clickable_rects.append((rect, act))
            pygame.draw.rect(self.canvas, (18, 24, 32), rect, border_radius=8)
            pygame.draw.rect(self.canvas, col, rect, 2, border_radius=8)
            self.draw_text(label, self.med, WHITE, rect.center)

    def draw_logo(self):
        self.canvas.fill((10, 14, 20))
        t = self.logo_timer
        if t < 45:
            alpha = int(255 * (t / 45.0))
        elif t > 130:
            alpha = int(255 * max(0.0, 1.0 - (t - 130) / 40.0))
        else:
            alpha = 255

        layer = make_alpha_surface(WIDTH, HEIGHT)
        cx, cy = WIDTH // 2, HEIGHT // 2 - 20
        pygame.draw.circle(layer, (34, 48, 66, alpha), (cx, cy - 36), 68)
        pygame.draw.circle(layer, (84, 206, 240, alpha), (cx, cy - 36), 68, 3)
        pygame.draw.circle(layer, (255, 224, 112, alpha), (cx, cy - 36), 58, 1)
        wb_txt = self.big.render("WB", True, WHITE).convert_alpha()
        wb_txt.set_alpha(alpha)
        layer.blit(wb_txt, wb_txt.get_rect(center=(cx, cy - 36)))
        made_txt = self.font.render("MADE BY WB", True, YELLOW).convert_alpha()
        made_txt.set_alpha(alpha)
        layer.blit(made_txt, made_txt.get_rect(center=(cx, cy + 68)))
        sub_txt = self.small.render("SILHOUETTE WAR  •  AIR & AA", True, (150, 174, 198)).convert_alpha()
        sub_txt.set_alpha(alpha)
        layer.blit(sub_txt, sub_txt.get_rect(center=(cx, cy + 104)))
        self.canvas.blit(layer, (0, 0))

    def draw_menu(self):
        self.canvas.blit(self.background, (0, 0))
        self.draw_ridge(self.far_ridge, self.current_theme["far_ridge"], 0.0)
        self.draw_bg_skyline()
        self.draw_ridge(self.mid_ridge, self.current_theme["mid_ridge"], 0.0)
        for b in self.buildings[:10]:
            b.draw(self.canvas, 0.0)
        points = [(x, y) for x, y in self.terrain if x <= WIDTH + 20]
        points.extend([(WIDTH + 20, HEIGHT), (-20, HEIGHT)])
        pygame.draw.polygon(self.canvas, self.current_theme["ground_body"], points)

        pygame.draw.rect(self.canvas, INK, (68, 68, WIDTH - 136, HEIGHT - 136), 2)
        self.draw_text("SILHOUETTE WAR", self.big, INK, (WIDTH // 2, 175))
        self.draw_text("2.5D CEL-SHADED AIR COMBAT  /  ANTI-AIR DEFENSE", self.font, MUTED, (WIDTH // 2, 228))
        self.draw_text("ENTER  -  START MISSION", self.font, INK, (WIDTH // 2, 326))
        self.draw_text("L  -  LEVEL MAP (50 SECTORS)", self.font, INK, (WIDTH // 2, 372))
        self.draw_text("H  -  HANGAR & SHOP", self.font, INK, (WIDTH // 2, 418))
        self.draw_text("S  -  SETTINGS", self.font, INK, (WIDTH // 2, 464))
        self.draw_text("F5  -  SAVE GAME     ESC  -  QUIT", self.small, MUTED, (WIDTH // 2, 512))

    def draw_overlay_card(self, title: str, title_col, line1: str, line2: str, line3: str):
        self.canvas.blit(self._overlay_shade, (0, 0))
        self.draw_text(title, self.big, title_col, (WIDTH // 2, HEIGHT // 2 - 68), shadow=True)
        self.draw_text(line1, self.font, WHITE, (WIDTH // 2, HEIGHT // 2 - 4))
        self.draw_text(line2, self.med, YELLOW, (WIDTH // 2, HEIGHT // 2 + 36))
        self.draw_text(line3, self.small, OFF_WHITE, (WIDTH // 2, HEIGHT // 2 + 88))

    def draw(self):
        if self.state == "LOGO":
            self.draw_logo()
        elif self.state.startswith("PLAY") or self.state in ("GAMEOVER", "LEVEL_COMPLETE", "CAMPAIGN_WIN"):
            self.draw_world()
        elif self.state == "LEVEL_SELECT":
            self.draw_level_select()
        elif self.state == "AA_BIOME_SELECT":
            self.draw_aa_biome_select()
        elif self.state == "SETTINGS":
            self.draw_settings()
        elif self.state == "KEYBINDS":
            self.draw_keybinds()
        elif self.state == "PAUSED":
            self.draw_world()
            self.draw_paused()
        elif self.state == "SHOP":
            self.draw_shop()
        elif self.state == "MENU":
            self.draw_menu()
        else:
            self.canvas.blit(self.background, (0, 0))
            self.draw_ridge(self.far_ridge, self.current_theme["far_ridge"], 0.0)
            if self.state == "MISSION_SELECT":
                eq_name = self.get_plane_spec(self.equipped_plane_id)["name"]
                self.draw_text("SELECT MISSION", self.big, INK, (WIDTH // 2, 165))
                self.draw_text("1  -  PILOT CAMPAIGN  (50 LEVELS + EXTRACTION)", self.font, INK, (WIDTH // 2, 276))
                self.draw_text("2  -  AA DEFENSE  (8 BIOMES: SNOW / DESERT / SEA / CITY / VOLCANO / ARCTIC / TOXIC / NEON)", self.small, INK, (WIDTH // 2, 332))
                self.draw_text("3  -  DOGFIGHT & STRIKE  (PLANES VS PLANES + BOMBING)", self.font, INK, (WIDTH // 2, 388))
                self.draw_text(f"H  -  HANGAR & SHOP  [EQUIPPED: {eq_name}]", self.font, INK, (WIDTH // 2, 444))
                self.draw_text("ESC  -  BACK", self.small, MUTED, (WIDTH // 2, 506))

        if self.state == "LEVEL_COMPLETE":
            self.draw_overlay_card(
                f"SECTOR {self.level} COMPLETE",
                GREEN,
                f"DESTROYED: {self.level_kills}    SCORE: {self.score:06d}",
                f"REWARD: +$ {self.level_reward_earned}    TOTAL: $ {self.credits}",
                "ENTER  -  NEXT     L  -  LEVEL MAP     H  -  SHOP     ESC  -  MENU",
            )
        elif self.state == "CAMPAIGN_WIN":
            self.draw_overlay_card(
                "CAMPAIGN COMPLETE",
                YELLOW,
                f"ALL 50 SECTORS CLEARED    FINAL SCORE: {self.score:06d}",
                f"CREDITS: $ {self.credits}",
                "ENTER  -  REPLAY     L  -  LEVEL MAP     H  -  SHOP     ESC  -  MENU",
            )
        elif self.state == "GAMEOVER":
            self.draw_overlay_card(
                "MISSION FAILED",
                RED,
                f"SCORE: {self.score:06d}    CREDITS: $ {self.credits}",
                f"SECTOR {self.level}" if self.last_mode == "PILOT" else f"WAVE {self.wave}",
                "ENTER  -  RETRY     L  -  LEVEL MAP     H  -  SHOP     ESC  -  MENU",
            )

        if self.toast_timer > 0 and self.toast_msg:
            self.canvas.blit(self.get_panel(250, 32, (14, 20, 28, 226)), (18, HEIGHT - 48))
            pygame.draw.rect(self.canvas, GREEN, (18, HEIGHT - 48, 250, 32), 2, border_radius=6)
            self.draw_text(self.toast_msg, self.small, GREEN, (143, HEIGHT - 32))

        ox = int(random.uniform(-self.shake, self.shake)) if (self.screen_shake_enabled and self.shake > 0.2) else 0
        oy = int((random.uniform(-self.shake, self.shake) if (self.screen_shake_enabled and self.shake > 0.2) else 0) - self.camera_y)

        present = self._present_rect()
        sw, sh = self.screen.get_size()
        bg_fill = self.current_theme["ground_body"] if self.camera_y > 0 else self.current_theme["sky_top"]
        if sw == WIDTH and sh == HEIGHT and ox == 0 and oy == 0:
            # 1:1 native blit: zero scaling overhead, maximum razor sharpness
            self.screen.blit(self.canvas, (0, 0))
        elif present.w == WIDTH and present.h == HEIGHT:
            self.screen.fill(bg_fill)
            self.screen.blit(self.canvas, (present.x + ox, present.y + oy))
        else:
            self.screen.fill((10, 14, 20) if (present.x > 0 or present.y > 0) else bg_fill)
            if self.scale_filter == "SHARP":
                scaled = pygame.transform.scale(self.canvas, (present.w, present.h))
            else:
                scaled = pygame.transform.smoothscale(self.canvas, (present.w, present.h))
            self.screen.blit(scaled, (present.x + ox, present.y + oy))
        pygame.display.flip()

    def run(self):
        while self.running:
            self.clock.tick(FPS)
            self.handle_events()
            self.update()
            self.draw()
        pygame.quit()


def main():
    game = Game()
    game.run()


if __name__ == "__main__":
    main()