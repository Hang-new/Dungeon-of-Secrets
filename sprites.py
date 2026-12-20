"""
sprites.py
Procedural layered Pygame sprite drawing for characters, enemies, 5 unique bosses,
dungeon rooms, and interactive props so every entity has a vivid, animated form.
"""

from collections import deque
import math
import os
import random
import pygame
from settings import (
    WHITE, BLACK, GRAY, DARK_GRAY, GOLD, RED, GREEN, BLUE, CYAN, PURPLE, ORANGE,
    P1_COLOR, P2_COLOR, LEVEL_THEMES,
)


def _clamp(val, lo=0, hi=255):
    return max(lo, min(hi, int(val)))


BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# Cached pre-rendered static background layers & pixel-art sprite sheets for 60+ FPS
_ROOM_BG_CACHE = {}
_MENU_BG_CACHE = {}
_SHEET_IMG_CACHE = {}
_TILE_RAW_CACHE = {}
_TILE_SCALED_CACHE = {}
_HERO_RAW_CACHE = {}
_HERO_FRAMES_CACHE = {}

DUNGEON_ATLAS = {
    # dungeon_tiles.jpeg (8 cols x 6 rows)
    "floor_1": ("dungeon_tiles", 0, 0),
    "floor_2": ("dungeon_tiles", 0, 1),
    "floor_cobble": ("dungeon_tiles", 0, 2),
    "floor_3": ("dungeon_tiles", 1, 1),
    "floor_moss": ("dungeon_tiles", 2, 3),
    "floor_moss2": ("dungeon_tiles", 3, 1),
    "wall": ("dungeon_tiles", 0, 4),
    "portal_locked": ("dungeon_tiles", 3, 5),
    "portal_open_1": ("dungeon_tiles", 3, 6),
    "portal_open_2": ("dungeon_tiles", 3, 7),
    "crate": ("dungeon_tiles", 4, 0),
    "crate_iron": ("dungeon_tiles", 5, 0),
    "pad_crystal": ("dungeon_tiles", 4, 4),
    "gold_key": ("dungeon_tiles", 4, 6),
    "spikes_off": ("dungeon_tiles", 5, 4),
    "spikes_warn": ("dungeon_tiles", 5, 5),
    "spikes_on": ("dungeon_tiles", 5, 6),
    "lava": ("dungeon_tiles", 5, 7),

    # dungeon_mechanisms.jpeg (8 cols x 6 rows)
    "sw_blue": ("dungeon_mechanisms", 0, 0),
    "sw_red": ("dungeon_mechanisms", 0, 1),
    "sw_green": ("dungeon_mechanisms", 0, 2),
    "sw_yellow": ("dungeon_mechanisms", 0, 3),
    "sw_purple": ("dungeon_mechanisms", 0, 4),
    "sw_gray": ("dungeon_mechanisms", 0, 6),

    "gate_blue": ("dungeon_mechanisms", 1, 0),
    "gate_red": ("dungeon_mechanisms", 1, 1),
    "gate_green": ("dungeon_mechanisms", 1, 2),
    "gate_yellow": ("dungeon_mechanisms", 1, 3),
    "gate_purple": ("dungeon_mechanisms", 1, 4),
    "gate_gray": ("dungeon_mechanisms", 1, 5),
    "gate_arch": ("dungeon_mechanisms", 1, 6),

    "tp_cyan": ("dungeon_mechanisms", 2, 0),
    "tp_purple": ("dungeon_mechanisms", 2, 1),
    "tp_orange": ("dungeon_mechanisms", 2, 2),
    "tp_yellow": ("dungeon_mechanisms", 2, 3),
    "rune_cyan": ("dungeon_mechanisms", 2, 4),
    "rune_purple": ("dungeon_mechanisms", 2, 5),

    "ice": ("dungeon_mechanisms", 3, 0),
    "gear": ("dungeon_mechanisms", 3, 3),
    "laser_h": ("dungeon_mechanisms", 4, 2),
    "laser_v": ("dungeon_mechanisms", 4, 3),
    "crystal_pedestal": ("dungeon_mechanisms", 4, 6),
    "key_blue": ("dungeon_mechanisms", 5, 0),
    "key_red": ("dungeon_mechanisms", 5, 1),
    "key_green": ("dungeon_mechanisms", 5, 2),
    "key_purple": ("dungeon_mechanisms", 5, 3),
    "chest": ("dungeon_mechanisms", 5, 5),
    "chest_open": ("dungeon_mechanisms", 5, 6),
}

# Full-bleed square floor/wall tiles that should NOT strip internal white or crop borders
_FULL_BLEED_TILES = {
    "floor_1", "floor_2", "floor_cobble", "floor_3", "floor_moss", "floor_moss2",
    "wall", "ice", "lava",
}

STAGE10_COLORS = [
    "red", "yellow", "green", "blue", "orange",
    "purple", "cyan", "pink", "white", "brown",
]

STAGE10_COLOR_RGB = {
    "red": (225, 60, 65),
    "yellow": (245, 205, 50),
    "green": (60, 210, 100),
    "blue": (60, 140, 240),
    "orange": (245, 135, 40),
    "purple": (165, 80, 225),
    "cyan": (75, 220, 235),
    "pink": (245, 110, 175),
    "white": (245, 248, 255),
    "brown": (165, 105, 55),
}


def _find_asset_path(base_name):
    for ext in (".png", ".jpg", ".jpeg"):
        p = os.path.join(BASE_DIR, "assets", f"{base_name}{ext}")
        if os.path.exists(p):
            return p
    return None


def _load_sheet_image(base_name):
    if base_name in _SHEET_IMG_CACHE:
        return _SHEET_IMG_CACHE[base_name]
    path = _find_asset_path(base_name)
    if not path:
        _SHEET_IMG_CACHE[base_name] = None
        return None
    try:
        raw = pygame.image.load(path)
        img = raw.convert_alpha() if pygame.display.get_surface() else raw
    except pygame.error:
        img = None
    _SHEET_IMG_CACHE[base_name] = img
    return img


def _flood_remove_outer_bg(surface, bg_threshold=228):
    """
    Remove white/near-white background connected to the outer border via flood-fill,
    preserving internal white highlights on helmets, eyes, blades, and gems!
    """
    surf = surface.copy()
    w, h = surf.get_size()
    if w <= 0 or h <= 0:
        return surf

    visited = bytearray(w * h)
    q = deque()

    def is_bg(px, py):
        r, g, b, a = surf.get_at((px, py))
        if a <= 16:
            return True
        # Near-white or light neutral JPEG background
        return (r >= bg_threshold and g >= bg_threshold and b >= bg_threshold) or (
            r >= 214 and g >= 214 and b >= 214 and max(r, g, b) - min(r, g, b) <= 14
        )

    for x in range(w):
        for y in (0, h - 1):
            idx = y * w + x
            if not visited[idx] and is_bg(x, y):
                visited[idx] = 1
                q.append((x, y))
    for y in range(h):
        for x in (0, w - 1):
            idx = y * w + x
            if not visited[idx] and is_bg(x, y):
                visited[idx] = 1
                q.append((x, y))

    while q:
        cx, cy = q.popleft()
        surf.set_at((cx, cy), (255, 255, 255, 0))
        if cx > 0:
            ni = cy * w + (cx - 1)
            if not visited[ni] and is_bg(cx - 1, cy):
                visited[ni] = 1
                q.append((cx - 1, cy))
        if cx + 1 < w:
            ni = cy * w + (cx + 1)
            if not visited[ni] and is_bg(cx + 1, cy):
                visited[ni] = 1
                q.append((cx + 1, cy))
        if cy > 0:
            ni = (cy - 1) * w + cx
            if not visited[ni] and is_bg(cx, cy - 1):
                visited[ni] = 1
                q.append((cx, cy - 1))
        if cy + 1 < h:
            ni = (cy + 1) * w + cx
            if not visited[ni] and is_bg(cx, cy + 1):
                visited[ni] = 1
                q.append((cx, cy + 1))

    # Soften 1-px bright JPEG fringe adjacent to transparent pixels
    for y in range(h):
        for x in range(w):
            r, g, b, a = surf.get_at((x, y))
            if a > 0 and r >= 220 and g >= 220 and b >= 220 and max(r, g, b) - min(r, g, b) <= 18:
                # Check if touching transparency
                if (
                    (x > 0 and surf.get_at((x - 1, y))[3] == 0)
                    or (x + 1 < w and surf.get_at((x + 1, y))[3] == 0)
                    or (y > 0 and surf.get_at((x, y - 1))[3] == 0)
                    or (y + 1 < h and surf.get_at((x, y + 1))[3] == 0)
                ):
                    surf.set_at((x, y), (r, g, b, 0))

    return surf


def _auto_crop_alpha(surface, min_alpha=16):
    bbox = surface.get_bounding_rect(min_alpha=min_alpha)
    if bbox.width > 0 and bbox.height > 0:
        return surface.subsurface(bbox).copy()
    return surface


def _extract_stage10_item(tile_name):
    """Extract a 10-color light bulb or switch sprite from stage10_bulbs_switches.png."""
    if tile_name.startswith("sw_"):
        ck = tile_name.split("_")[1]
        if ck in STAGE10_COLOR_RGB:
            surf = pygame.Surface((64, 64), pygame.SRCALPHA)
            rgb = STAGE10_COLOR_RGB[ck]
            dark = tuple(int(v * .55) for v in rgb)
            light = tuple(min(255, int(v * .65 + 90)) for v in rgb)
            pygame.draw.rect(surf, (70, 74, 85), (2, 2, 60, 60), border_radius=7)
            pygame.draw.rect(surf, (145, 150, 160), (2, 2, 60, 60), 3, border_radius=7)
            y = 13 if tile_name.endswith("_pressed") else 6
            pygame.draw.rect(surf, dark, (8, y+4, 48, 48-y), border_radius=7)
            pygame.draw.rect(surf, rgb, (8, y, 48, 42-y//2), border_radius=7)
            pygame.draw.rect(surf, light, (10, y+2, 44, 38-y//2), 2, border_radius=6)
            pygame.draw.polygon(surf, light, [(32,y+9),(43,y+19),(32,y+29),(21,y+19)])
            return surf
    parts = tile_name.split("_")
    if len(parts) < 2:
        return None
    if parts[0] == "bulb" and len(parts) >= 3:
        color_name = parts[1]
        band_idx = 0 if parts[2] == "on" else 1
    elif parts[0] == "sw":
        color_name = parts[1]
        is_pressed = (len(parts) >= 3 and parts[2] == "pressed")
        band_idx = 3 if is_pressed else 2
    else:
        return None
    if color_name not in STAGE10_COLORS:
        return None

    sheet = _load_sheet_image("stage10_bulbs_switches")
    if sheet is None:
        return None

    col_idx = STAGE10_COLORS.index(color_name)
    sw, sh = sheet.get_size()
    band_y_ranges = [(0.06, 0.27), (0.28, 0.49), (0.51, 0.74), (0.75, 0.98)]
    y0_r, y1_r = band_y_ranges[band_idx]
    by0, by1 = max(0, int(sh * y0_r)), min(sh, int(sh * y1_r))
    bh = max(16, by1 - by0)
    margin_x = int(sw * 0.025)
    usable_w = max(100, sw - margin_x * 2)
    cell_w = usable_w / 10.0
    cx = int(margin_x + (col_idx + 0.5) * cell_w)
    cy = int((by0 + by1) * 0.5)
    crop_w = int(cell_w * 0.88)
    crop_h = int(bh * 1.04)
    x0 = max(0, cx - crop_w // 2)
    y0 = max(0, cy - crop_h // 2)
    rect = pygame.Rect(x0, y0, min(sw - x0, crop_w), min(sh - y0, crop_h))
    if rect.w <= 4 or rect.h <= 4:
        return None

    sub = pygame.Surface((rect.w, rect.h), pygame.SRCALPHA)
    sub.blit(sheet, (0, 0), rect)
    # Downscale cell to 88x88 before flood-fill so large PNG extracts instantaneously!
    work = pygame.transform.smoothscale(sub, (88, 88))
    clean = _flood_remove_outer_bg(work, bg_threshold=228)
    return _auto_crop_alpha(clean, min_alpha=14)


def get_dungeon_tile(tile_name, size=(48, 48), keep_aspect=False):
    """Extract, clean, and cache a pixel-art dungeon tile or mechanism prop."""
    if tile_name.startswith("bulb_") or (
        tile_name.startswith("sw_") and tile_name.split("_")[1] in STAGE10_COLOR_RGB
    ):
        keep_aspect = True
    cache_key = (tile_name, size, keep_aspect)
    if cache_key in _TILE_SCALED_CACHE:
        return _TILE_SCALED_CACHE[cache_key]

    raw_cropped = _TILE_RAW_CACHE.get(tile_name)
    if raw_cropped is None and tile_name not in _TILE_RAW_CACHE:
        spec = None
        if tile_name.startswith("bulb_") or (
            tile_name.startswith("sw_") and tile_name.split("_")[1] in STAGE10_COLOR_RGB
        ):
            raw_cropped = _extract_stage10_item(tile_name)
            _TILE_RAW_CACHE[tile_name] = raw_cropped
        else:
            spec = DUNGEON_ATLAS.get(tile_name)
        if spec:
            sheet_name, row, col = spec
            sheet = _load_sheet_image(sheet_name)
            if sheet is not None:
                cell_w = sheet.get_width() // 8
                cell_h = sheet.get_height() // 6
                rect = pygame.Rect(col * cell_w, row * cell_h, cell_w, cell_h)
                sub = pygame.Surface((rect.w, rect.h), pygame.SRCALPHA)
                sub.blit(sheet, (0, 0), rect)
                work = pygame.transform.smoothscale(sub, (84, 84))
                clean = _flood_remove_outer_bg(work, bg_threshold=228)
                cropped = _auto_crop_alpha(clean, min_alpha=16)
                if tile_name in _FULL_BLEED_TILES and cropped.get_width() > 20 and cropped.get_height() > 20:
                    # Trim edge gutter so seamless floor/wall/ice tiling has zero white seams
                    cw, ch = cropped.get_size()
                    pad = 5 if tile_name == "ice" else 2
                    inset = pygame.Rect(pad, pad, max(1, cw - pad * 2), max(1, ch - pad * 2))
                    cropped = cropped.subsurface(inset).copy()
                elif tile_name.startswith(("gate_", "tp_")):
                    # Remove enclosed neutral white JPEG pockets between iron gate bars & swirl tendrils
                    cw, ch = cropped.get_size()
                    for py in range(ch):
                        for px in range(cw):
                            r, g, b, a = cropped.get_at((px, py))
                            if a > 0 and r >= 206 and g >= 206 and b >= 206 and (max(r, g, b) - min(r, g, b) <= 20):
                                cropped.set_at((px, py), (r, g, b, 0))
                raw_cropped = cropped
        _TILE_RAW_CACHE[tile_name] = raw_cropped

    if raw_cropped is None:
        return None

    if size is None:
        return raw_cropped

    tw, th = max(1, int(size[0])), max(1, int(size[1]))
    if keep_aspect:
        cw, ch = raw_cropped.get_size()
        ratio = min(tw / max(1, cw), th / max(1, ch))
        nw = max(1, int(round(cw * ratio)))
        nh = max(1, int(round(ch * ratio)))
        scaled = pygame.transform.smoothscale(raw_cropped, (nw, nh))
        out = pygame.Surface((tw, th), pygame.SRCALPHA)
        out.blit(scaled, ((tw - nw) // 2, (th - nh) // 2))
    else:
        out = pygame.transform.smoothscale(raw_cropped, (tw, th))

    _TILE_SCALED_CACHE[cache_key] = out
    return out


def _detect_hero_sheet_rows(sheet, bg_threshold=234):
    """Detect bounding boxes of all individual character poses grouped by row."""
    w, h = sheet.get_size()
    if w <= 0 or h <= 0:
        return []
    scale = min(1.0, 520.0 / float(w))
    sw = max(1, int(round(w * scale)))
    sh = max(1, int(round(h * scale)))
    work = pygame.transform.smoothscale(sheet, (sw, sh)) if scale < 1.0 else sheet

    non_bg = bytearray(sw * sh)
    for y in range(sh):
        row_off = y * sw
        for x in range(sw):
            r, g, b, a = work.get_at((x, y))
            if a > 20 and (r < bg_threshold or g < bg_threshold or b < bg_threshold):
                non_bg[row_off + x] = 1

    visited = bytearray(sw * sh)
    boxes = []
    min_box_w = max(4, int(14 * scale))
    min_box_h = max(6, int(22 * scale))
    inv = 1.0 / scale

    for y in range(sh):
        for x in range(sw):
            start = y * sw + x
            if not non_bg[start] or visited[start]:
                continue
            q = deque([(x, y)])
            visited[start] = 1
            min_x = max_x = x
            min_y = max_y = y
            area = 0
            while q:
                cx, cy = q.popleft()
                area += 1
                if cx < min_x:
                    min_x = cx
                elif cx > max_x:
                    max_x = cx
                if cy < min_y:
                    min_y = cy
                elif cy > max_y:
                    max_y = cy
                for nx, ny in ((cx - 1, cy), (cx + 1, cy), (cx, cy - 1), (cx, cy + 1)):
                    if 0 <= nx < sw and 0 <= ny < sh:
                        ni = ny * sw + nx
                        if not visited[ni] and non_bg[ni]:
                            visited[ni] = 1
                            q.append((nx, ny))
            bw = max_x - min_x + 1
            bh = max_y - min_y + 1
            if area >= 22 and bw >= min_box_w and bh >= min_box_h:
                rx = max(0, int(min_x * inv) - 2)
                ry = max(0, int(min_y * inv) - 2)
                rr = min(w, int((max_x + 1) * inv) + 2)
                rb = min(h, int((max_y + 1) * inv) + 2)
                boxes.append(pygame.Rect(rx, ry, max(1, rr - rx), max(1, rb - ry)))

    boxes.sort(key=lambda r: (r.centery, r.centerx))
    rows = []
    for rect in boxes:
        placed = False
        for row in rows:
            avg_cy = sum(item.centery for item in row) / len(row)
            if abs(rect.centery - avg_cy) <= max(28, rect.h * 0.55):
                row.append(rect)
                placed = True
                break
        if not placed:
            rows.append([rect])

    for row in rows:
        row.sort(key=lambda r: r.x)
    return rows


def _clean_hero_crop(sheet, rect):
    sub = pygame.Surface((rect.w, rect.h), pygame.SRCALPHA)
    sub.blit(sheet, (0, 0), rect)
    # Downscale giant 2000px sheet cells to crisp 116px height before flood-fill for instant startup
    max_dim = max(rect.w, rect.h)
    if max_dim > 116:
        sc = 116.0 / float(max_dim)
        sub = pygame.transform.smoothscale(sub, (max(1, int(round(rect.w * sc))), max(1, int(round(rect.h * sc)))))
    cleaned = _flood_remove_outer_bg(sub, bg_threshold=228)
    return _auto_crop_alpha(cleaned, min_alpha=16)


def _build_front_walk_frames(front_img):
    """Build a crisp 4-frame front-facing (downward) walk cycle with alternating stepping boots."""
    w, h = front_img.get_size()
    if w < 8 or h < 12:
        return [front_img]
    split_y = int(h * 0.76)
    leg_h = h - split_y
    mid_x = w // 2
    step_px = max(2, int(round(h * 0.035)))

    upper = front_img.subsurface((0, 0, w, split_y))
    left_leg = front_img.subsurface((0, split_y, mid_x, leg_h))
    right_leg = front_img.subsurface((mid_x, split_y, w - mid_x, leg_h))

    # Frame 1: Left foot lifts, torso dips 1px
    f_left = pygame.Surface((w, h), pygame.SRCALPHA)
    f_left.blit(left_leg, (0, split_y - step_px))
    f_left.blit(right_leg, (mid_x, split_y))
    f_left.blit(upper, (0, 1))

    # Frame 3: Right foot lifts, torso dips 1px
    f_right = pygame.Surface((w, h), pygame.SRCALPHA)
    f_right.blit(left_leg, (0, split_y))
    f_right.blit(right_leg, (mid_x, split_y - step_px))
    f_right.blit(upper, (0, 1))

    return [front_img, f_left, front_img, f_right]


def _get_hero_raw_animations(class_name):
    """Extract & cache raw transparent pixel-art animation strips for a hero class."""
    if class_name in _HERO_RAW_CACHE:
        return _HERO_RAW_CACHE[class_name]

    sheet = _load_sheet_image(f"{class_name.lower()}_sheet")
    if sheet is None:
        _HERO_RAW_CACHE[class_name] = None
        return None

    rows = _detect_hero_sheet_rows(sheet)
    if not rows:
        _HERO_RAW_CACHE[class_name] = None
        return None

    down_raw = []
    up_raw = []
    right_raw = []
    skill_raw = []
    atk_raw = []

    # Row 0: col 0 = front-facing hero; last 4 tall boxes = back-facing (up) walk cycle
    row0 = rows[0]
    if row0:
        front_idle = _clean_hero_crop(sheet, row0[0])
        down_raw.extend(_build_front_walk_frames(front_idle))
        ref_h = row0[0].h
        tall_tail = [r for r in row0[1:] if r.h >= ref_h * 0.72 and r.w <= ref_h * 1.35]
        for r_rect in tall_tail[-4:]:
            up_raw.append(_clean_hero_crop(sheet, r_rect))

    # Row 1: Right-facing walk cycle
    if len(rows) >= 2:
        walk_rects = rows[1][1:] if len(rows[1]) > 2 else rows[1]
        for r_rect in walk_rects:
            if r_rect.h >= 36:
                right_raw.append(_clean_hero_crop(sheet, r_rect))

    # Row 3: Shield block / spell cast / bow draw
    if len(rows) >= 4:
        for r_rect in rows[3]:
            if r_rect.h >= 36:
                skill_raw.append(_clean_hero_crop(sheet, r_rect))

    # Row 4 (or last row): Weapon swing / attack strip
    if len(rows) >= 5:
        for r_rect in rows[-1]:
            if r_rect.h >= 36:
                atk_raw.append(_clean_hero_crop(sheet, r_rect))
    elif len(rows) == 3:
        for r_rect in rows[2]:
            if r_rect.h >= 36:
                atk_raw.append(_clean_hero_crop(sheet, r_rect))

    if not right_raw and down_raw:
        right_raw = list(down_raw)
    if not down_raw and right_raw:
        down_raw = [right_raw[0]]
    if not up_raw:
        up_raw = list(right_raw)
    if not skill_raw:
        skill_raw = [right_raw[0]]
    if not atk_raw:
        atk_raw = list(right_raw)

    data = {
        "down": down_raw,
        "up": up_raw,
        "right": right_raw,
        "skill": skill_raw,
        "atk": atk_raw,
    }
    _HERO_RAW_CACHE[class_name] = data
    return data


def get_hero_pixel_frames(class_name, box_h=58):
    """
    Return scaled bottom-anchored pixel-art surfaces for a hero at target character height `box_h`.
    Attack swings with wide swords/hammers preserve proportional width without squashing the body!
    """
    box_h = max(20, int(box_h))
    key = (class_name, box_h)
    if key in _HERO_FRAMES_CACHE:
        return _HERO_FRAMES_CACHE[key]

    raw = _get_hero_raw_animations(class_name)
    if raw is None:
        return None

    # Use idle standing height as consistent character height scale across walk & wide sword swings
    base_frame = raw["down"][0]
    ref_h = max(1, base_frame.get_height())

    def _scale_strip(strip, max_w_mult=1.55):
        out = []
        for fr in strip:
            cw, ch = fr.get_size()
            # Scale relative to standing character height, clamped gently for tall overhead swings
            scale_f = (box_h / float(ref_h)) * min(1.12, max(0.86, ref_h / max(1.0, float(ch))))
            nh = max(1, int(round(ch * scale_f)))
            nw = max(1, int(round(cw * scale_f)))
            max_w = int(box_h * max_w_mult)
            if nw > max_w:
                shrink = max_w / float(nw)
                nw = max_w
                nh = max(1, int(round(nh * shrink)))
            out.append(pygame.transform.smoothscale(fr, (nw, nh)))
        return out

    down_s = _scale_strip(raw["down"], 1.25)
    up_s = _scale_strip(raw["up"], 1.25)
    right_s = _scale_strip(raw["right"], 1.35)
    left_s = [pygame.transform.flip(f, True, False) for f in right_s]
    skill_r = _scale_strip(raw["skill"], 1.55)
    skill_l = [pygame.transform.flip(f, True, False) for f in skill_r]
    atk_r = _scale_strip(raw["atk"], 1.75)
    atk_l = [pygame.transform.flip(f, True, False) for f in atk_r]

    res = {
        "down": down_s,
        "up": up_s,
        "right": right_s,
        "left": left_s,
        "skill_right": skill_r,
        "skill_left": skill_l,
        "atk_right": atk_r,
        "atk_left": atk_l,
    }
    _HERO_FRAMES_CACHE[key] = res
    return res

# Richer 5-biome palettes: (tile_dark, tile_light, wall_base, wall_hi, accent, glow_rgb)
_BIOME_PALETTES = {
    1: ((34, 40, 56), (41, 48, 66), (56, 64, 84), (84, 96, 122), (118, 174, 235), (255, 185, 95)),
    2: ((26, 46, 48), (32, 55, 57), (44, 72, 74), (72, 110, 110), (92, 214, 178), (110, 235, 200)),
    3: ((38, 32, 56), (46, 39, 66), (62, 50, 86), (94, 78, 126), (174, 132, 245), (195, 145, 255)),
    4: ((48, 30, 32), (57, 36, 38), (76, 46, 46), (112, 68, 64), (244, 132, 68), (255, 145, 65)),
    5: ((28, 24, 46), (36, 30, 58), (54, 44, 84), (88, 72, 132), (224, 168, 78), (210, 130, 255)),
}


_TORCH_GLOW_CACHE = {}


def _make_radial_glow(radius, color_rgb, peak_alpha=64):
    """Create a butter-smooth feathered radial light surface with zero hard edges."""
    size = radius * 2
    surf = pygame.Surface((size, size), pygame.SRCALPHA)
    steps = 36
    for i in range(steps, 0, -1):
        frac = i / steps
        r = max(1, int(radius * frac))
        a = _clamp(round(peak_alpha * ((1.0 - frac) ** 2.2)), 0, 255)
        if a > 0:
            pygame.draw.circle(surf, (*color_rgb, a), (radius, radius), r)
    return surf


def draw_menu_backdrop(surface, time_sec, theme_level=0):
    """
    Draw an atmospheric, serene twilight-castle gradient backdrop for Title,
    Hero Select, Floor Map, and End screens (cached gradient + subtle starlight).
    """
    w, h = surface.get_size()
    key = (w, h, theme_level)
    base = _MENU_BG_CACHE.get(key)
    if base is None:
        base = pygame.Surface((w, h))
        # Biome-tinted twilight vertical gradient
        tints = {
            0: ((12, 15, 28), (22, 27, 48), (32, 28, 52)),
            1: ((12, 17, 30), (22, 32, 54), (28, 38, 60)),
            2: ((10, 22, 26), (18, 38, 44), (24, 48, 52)),
            3: ((16, 14, 30), (28, 22, 50), (38, 28, 62)),
            4: ((24, 14, 18), (42, 22, 28), (54, 28, 30)),
            5: ((14, 12, 28), (28, 20, 52), (44, 28, 68)),
        }
        top_c, mid_c, bot_c = tints.get(theme_level, tints[0])
        for y in range(h):
            t = y / max(1, h - 1)
            if t < 0.55:
                u = t / 0.55
                rc = int(top_c[0] + (mid_c[0] - top_c[0]) * u)
                gc = int(top_c[1] + (mid_c[1] - top_c[1]) * u)
                bc = int(top_c[2] + (mid_c[2] - top_c[2]) * u)
            else:
                u = (t - 0.55) / 0.45
                rc = int(mid_c[0] + (bot_c[0] - mid_c[0]) * u)
                gc = int(mid_c[1] + (bot_c[1] - mid_c[1]) * u)
                bc = int(mid_c[2] + (bot_c[2] - mid_c[2]) * u)
            pygame.draw.line(base, (rc, gc, bc), (0, y), (w, y))

        # Soft moonlight / arcane crown glow at top-center
        moon_glow = _make_radial_glow(380, (120, 155, 235) if theme_level != 4 else (235, 130, 85), peak_alpha=44)
        base.blit(moon_glow, (w // 2 - 380, -180))

        # Distant layered castle & mountain silhouettes along bottom horizon
        rng = random.Random(42 + theme_level)
        mtn_col1 = (_clamp(bot_c[0] - 8), _clamp(bot_c[1] - 8), _clamp(bot_c[2] - 6))
        mtn_col2 = (_clamp(bot_c[0] - 14), _clamp(bot_c[1] - 14), _clamp(bot_c[2] - 12))
        pts1 = [(0, h), (0, h - 150)]
        for x in range(0, w + 120, 120):
            pts1.append((x, h - 135 - rng.randint(0, 55)))
        pts1.append((w, h))
        pygame.draw.polygon(base, mtn_col1, pts1)

        # Subtle gothic stone pillars framing far left & right edges
        for px in (0, w - 34):
            pygame.draw.rect(base, mtn_col2, (px, 0, 34, h))
            for by in range(0, h, 46):
                pygame.draw.line(base, (_clamp(mtn_col2[0] + 10), _clamp(mtn_col2[1] + 10), _clamp(mtn_col2[2] + 14)),
                                 (px, by), (px + 34, by), 1)

        # Pre-baked faint stars
        for _ in range(36):
            sx = rng.randint(50, w - 50)
            sy = rng.randint(24, int(h * 0.68))
            sc = rng.randint(55, 115)
            pygame.draw.circle(base, (sc, sc + 10, min(255, sc + 35)), (sx, sy), 1)

        _MENU_BG_CACHE[key] = base

    surface.blit(base, (0, 0))
    # Gentle, serene slow twinkle on 8 distant stars
    for i in range(8):
        sx = 130 + (i * 137) % (w - 260)
        sy = 38 + (i * 89) % 210
        tw = 0.5 + 0.5 * math.sin(time_sec * 2.2 + i * 1.7)
        a = int(35 + tw * 95)
        star = pygame.Surface((6, 6), pygame.SRCALPHA)
        pygame.draw.circle(star, (210, 228, 255, a), (3, 3), 2)
        surface.blit(star, (sx - 3, sy - 3))


def _draw_boss_arena_art(bg, ax, ay, aw, ah, cx, cy, level, t_lava, rng):
    """Render 5 radically distinct, memorable Boss Arena spectacles (Levels 1-5)."""
    clip_rect = pygame.Rect(ax, ay, aw, ah)
    bg.set_clip(clip_rect)

    if level == 1:
        # FLOOR 1 BOSS: Ancient Golem Colosseum (Sunken Runic Stone Ring & Cyan Core)
        pygame.draw.circle(bg, (30, 38, 54), (cx, cy), 214)
        pygame.draw.circle(bg, (74, 96, 132), (cx, cy), 214, 5)
        pygame.draw.circle(bg, (40, 50, 70), (cx, cy), 162)
        pygame.draw.circle(bg, (88, 198, 232), (cx, cy), 162, 2)
        for deg in range(0, 360, 30):
            rad = math.radians(deg)
            x1, y1 = cx + int(math.cos(rad) * 68), cy + int(math.sin(rad) * 68)
            x2, y2 = cx + int(math.cos(rad) * 210), cy + int(math.sin(rad) * 210)
            pygame.draw.line(bg, (64, 128, 168), (x1, y1), (x2, y2), 2)
        # Glowing cyan golem heart emblem in center
        diamond = [(cx, cy - 58), (cx + 58, cy), (cx, cy + 58), (cx - 58, cy)]
        pygame.draw.polygon(bg, (28, 72, 96), diamond)
        pygame.draw.polygon(bg, (96, 226, 245), diamond, 3)

    elif level == 2:
        # FLOOR 2 BOSS: Crypt Warden's Soul Sanctum (Spectral Moat + Necromantic Hexagram)
        for sx in (ax + 12, ax + aw - 68):
            moat = pygame.Rect(sx, ay + 48, 56, ah - 96)
            pygame.draw.rect(bg, (16, 58, 62), moat, border_radius=12)
            pygame.draw.rect(bg, (72, 218, 196), moat, 2, border_radius=12)
            for wy in range(moat.top + 18, moat.bottom - 14, 34):
                pygame.draw.arc(bg, (112, 245, 222), (moat.x + 10, wy, 36, 14), 0.2, 2.9, 2)

        # Giant glowing 6-pointed Soul Hexagram in center
        pygame.draw.circle(bg, (20, 44, 48), (cx, cy), 178)
        pygame.draw.circle(bg, (76, 224, 198), (cx, cy), 178, 3)
        pygame.draw.circle(bg, (54, 156, 142), (cx, cy), 132, 2)
        for offset_deg in (0, 60):
            tri = []
            for k in range(3):
                rad = math.radians(offset_deg + k * 120 - 90)
                tri.append((cx + int(math.cos(rad) * 172), cy + int(math.sin(rad) * 172)))
            pygame.draw.polygon(bg, (78, 226, 198), tri, 2)
        rune_c = get_dungeon_tile("rune_cyan", (128, 128), keep_aspect=True)
        if rune_c is not None:
            bg.blit(rune_c, rune_c.get_rect(center=(cx, cy)))

    elif level == 3:
        # FLOOR 3 BOSS: Venom Spider Queen's Webbed Lair (Giant Silver Cobweb + Bubbling Acid Pools)
        for px, py in [
            (ax + 86, ay + 82), (ax + aw - 86, ay + 82),
            (ax + 86, ay + ah - 82), (ax + aw - 86, ay + ah - 82),
        ]:
            pygame.draw.ellipse(bg, (32, 82, 38), (px - 58, py - 36, 116, 72))
            pygame.draw.ellipse(bg, (84, 186, 62), (px - 44, py - 26, 88, 52))
            pygame.draw.ellipse(bg, (158, 246, 88), (px - 58, py - 36, 116, 72), 2)
            pygame.draw.circle(bg, (196, 255, 132), (px - 14, py - 6), 6, 2)
            pygame.draw.circle(bg, (196, 255, 132), (px + 18, py + 8), 4, 1)

        # Giant 12-spoke glistening spiderweb across center cavern
        spokes = 12
        max_r = 224
        for s_i in range(spokes):
            rad = math.radians(s_i * (360 // spokes))
            pygame.draw.line(bg, (118, 112, 146), (cx, cy),
                             (cx + int(math.cos(rad) * max_r), cy + int(math.sin(rad) * max_r)), 2)
        for ring_r in (44, 86, 130, 176, 220):
            pts = []
            for s_i in range(spokes):
                rad = math.radians(s_i * (360 // spokes))
                pts.append((cx + int(math.cos(rad) * ring_r), cy + int(math.sin(rad) * ring_r)))
            pygame.draw.polygon(bg, (144, 138, 174), pts, 1)

    elif level == 4:
        # FLOOR 4 BOSS: Abyssal Warlord's Magma Forge (Twin Pixel-Art Lava Rivers + Infernal Sun Seal)
        for lx in (ax + 10, ax + aw - 74):
            lava_ch = pygame.Rect(lx, ay + 36, 64, ah - 72)
            pygame.draw.rect(bg, (118, 32, 18), lava_ch, border_radius=10)
            if t_lava is not None:
                bg.set_clip(lava_ch)
                for ly in range(lava_ch.top, lava_ch.bottom, 52):
                    for lxx in range(lava_ch.left, lava_ch.right, 52):
                        bg.blit(t_lava, (lxx, ly))
                bg.set_clip(clip_rect)
            pygame.draw.rect(bg, (255, 148, 52), lava_ch, 3, border_radius=10)
            # Iron grate bridge mid-channel
            br = pygame.Rect(lx - 4, cy - 34, 72, 68)
            pygame.draw.rect(bg, (58, 46, 48), br, border_radius=6)
            pygame.draw.rect(bg, (176, 124, 78), br, 2, border_radius=6)

        # Blazing 8-pointed Infernal Forge Seal in center
        pygame.draw.circle(bg, (64, 24, 22), (cx, cy), 176)
        pygame.draw.circle(bg, (238, 112, 46), (cx, cy), 176, 3)
        pygame.draw.circle(bg, (246, 184, 68), (cx, cy), 124, 2)
        for off in (0, 45):
            sq = []
            for k in range(4):
                rad = math.radians(off + k * 90)
                sq.append((cx + int(math.cos(rad) * 168), cy + int(math.sin(rad) * 168)))
            pygame.draw.polygon(bg, (236, 116, 48), sq, 2)

    else:
        # FLOOR 5 FINAL BOSS: Shadow Dragon's Astral Void Throne (Starlit Cosmic Abyss + Floating Citadel)
        # Fill outer void chasm with deep starry cosmos, then carve floating platform + bridges!
        plat = pygame.Rect(ax + 78, ay + 44, aw - 156, ah - 88)
        north_bridge = pygame.Rect(cx - 86, ay, 172, 56)
        south_bridge = pygame.Rect(cx - 96, ay + ah - 56, 192, 56)

        # Paint cosmic void around the floating platform
        void_strips = [
            pygame.Rect(ax, ay, 78, ah),
            pygame.Rect(ax + aw - 78, ay, 78, ah),
            pygame.Rect(ax + 78, ay, cx - 86 - (ax + 78), 44),
            pygame.Rect(cx + 86, ay, (ax + aw - 78) - (cx + 86), 44),
            pygame.Rect(ax + 78, ay + ah - 44, cx - 96 - (ax + 78), 44),
            pygame.Rect(cx + 96, ay + ah - 44, (ax + aw - 78) - (cx + 96), 44),
        ]
        for vs in void_strips:
            if vs.w > 0 and vs.h > 0:
                pygame.draw.rect(bg, (8, 7, 20), vs)
                for _ in range(max(4, (vs.w * vs.h) // 1800)):
                    sx = rng.randint(vs.left + 3, max(vs.left + 3, vs.right - 4))
                    sy = rng.randint(vs.top + 3, max(vs.top + 3, vs.bottom - 4))
                    sc = rng.choice([(195, 145, 255), (120, 220, 255), (255, 215, 110), (140, 130, 200)])
                    pygame.draw.circle(bg, sc, (sx, sy), rng.choice([1, 1, 2]))

        # Golden-amethyst astral trim around the floating throne platform & bridges
        pygame.draw.rect(bg, (168, 106, 245), plat, 4, border_radius=18)
        pygame.draw.rect(bg, (238, 188, 78), plat.inflate(-10, -10), 2, border_radius=14)
        pygame.draw.line(bg, (238, 188, 78), north_bridge.topleft, north_bridge.bottomleft, 3)
        pygame.draw.line(bg, (238, 188, 78), north_bridge.topright, north_bridge.bottomright, 3)
        pygame.draw.line(bg, (238, 188, 78), south_bridge.topleft, south_bridge.bottomleft, 3)
        pygame.draw.line(bg, (238, 188, 78), south_bridge.topright, south_bridge.bottomright, 3)

        # Royal Dragon Carpet & Dual Arcane Rune Seals
        rug = pygame.Rect(cx - 72, ay + 48, 144, ah - 80)
        pygame.draw.rect(bg, (52, 22, 82), rug, border_radius=10)
        pygame.draw.rect(bg, (236, 186, 76), rug, 3, border_radius=10)
        pygame.draw.circle(bg, (186, 114, 255), (cx, cy), 148, 3)
        rune_p = get_dungeon_tile("rune_purple", (134, 134), keep_aspect=True)
        if rune_p is not None:
            bg.blit(rune_p, rune_p.get_rect(center=(cx, cy)))

    bg.set_clip(None)
def _tint_tile(tile_surf, mult_rgb, add_rgb=(0, 0, 0)):
    """Create a biome-tinted copy of a pixel-art tile while keeping crisp stone texture."""
    out = tile_surf.copy()
    tint = pygame.Surface(out.get_size(), pygame.SRCALPHA)
    tint.fill((*mult_rgb, 255))
    out.blit(tint, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    if any(add_rgb):
        add_s = pygame.Surface(out.get_size(), pygame.SRCALPHA)
        add_s.fill((*add_rgb, 0))
        out.blit(add_s, (0, 0), special_flags=pygame.BLEND_RGB_ADD)
    return out


def _draw_boss_arena_art_entry(bg, ax, ay, aw, ah, cx, cy, level, t_lava, rng):
    _draw_boss_arena_art(bg, ax, ay, aw, ah, cx, cy, level, t_lava, rng)


def _build_static_room_bg(arena_rect, level, room_type):
    """Pre-render pixel-art 3D stone brick walls, textured dungeon tiles, and biome details."""
    ax, ay, aw, ah = arena_rect
    surf_w = ax * 2 + aw
    surf_h = ay + ah + 60
    bg = pygame.Surface((surf_w, surf_h))
    bg.fill((12, 13, 20))

    floor_a, floor_b, wall_base, wall_hi, accent, glow_rgb = _BIOME_PALETTES.get(level, _BIOME_PALETTES[1])
    rng = random.Random(level * 1000 + hash(room_type) % 997)

    # Biome multipliers for pixel-art tiles so all 5 floors keep distinct atmosphere + high readability
    biome_mults = {
        1: ((188, 198, 222), (8, 10, 16)),    # Floor 1: Classic Blue-Slate Stone Dungeon
        2: ((162, 214, 198), (6, 14, 12)),    # Floor 2: Emerald Moss Crypt
        3: ((196, 174, 232), (12, 8, 18)),    # Floor 3: Arcane Amethyst Ruins
        4: ((226, 172, 156), (18, 8, 6)),     # Floor 4: Volcanic Magma Forge
        5: ((178, 164, 224), (10, 8, 18)),    # Floor 5: Shadow Throne Citadel
    }
    mult_rgb, add_rgb = biome_mults.get(level, biome_mults[1])

    # 1. Pixel-Art 3D Stone Brick Outer Wall Frame
    wall_pad_x = 28
    wall_pad_y = 24
    wall_outer = pygame.Rect(ax - wall_pad_x, ay - wall_pad_y, aw + wall_pad_x * 2, ah + wall_pad_y * 2)
    pygame.draw.rect(bg, wall_base, wall_outer, border_radius=12)

    wall_tile_raw = get_dungeon_tile("wall", (48, 48), keep_aspect=False)
    if wall_tile_raw is not None:
        wall_tile = _tint_tile(wall_tile_raw, (_clamp(mult_rgb[0] + 18), _clamp(mult_rgb[1] + 18), _clamp(mult_rgb[2] + 18)), add_rgb)
        bg.set_clip(wall_outer)
        for wy in range(wall_outer.top, wall_outer.bottom, 48):
            for wx in range(wall_outer.left, wall_outer.right, 48):
                bg.blit(wall_tile, (wx, wy))
        bg.set_clip(None)
    else:
        brick_w = 48
        for bx in range(wall_outer.left + 8, wall_outer.right - 16, brick_w):
            for wy in (wall_outer.top + 2, wall_outer.bottom - 12):
                bw = min(brick_w - 3, wall_outer.right - 8 - bx)
                if bw > 6:
                    pygame.draw.rect(bg, wall_hi, (bx, wy, bw, 10), border_radius=3)

    # Outer accent trim + inner arena stone curb + corner carved pillars
    pygame.draw.rect(bg, accent, wall_outer, 2, border_radius=12)
    for px, py in [
        (wall_outer.left, wall_outer.top),
        (wall_outer.right - 28, wall_outer.top),
        (wall_outer.left, wall_outer.bottom - 28),
        (wall_outer.right - 28, wall_outer.bottom - 28),
    ]:
        pil = pygame.Rect(px, py, 28, 28)
        if wall_tile_raw is not None:
            pil_t = pygame.transform.smoothscale(wall_tile, (28, 28))
            bg.blit(pil_t, (px, py))
        else:
            pygame.draw.rect(bg, wall_hi, pil, border_radius=6)
        pygame.draw.rect(bg, accent, pil, 2, border_radius=6)

    # 2. Pixel-Art Textured Flagstone Dungeon Floor
    tile = 52
    clip_rect = pygame.Rect(ax, ay, aw, ah)
    pygame.draw.rect(bg, floor_a, clip_rect)

    t_f1 = get_dungeon_tile("floor_1", (tile, tile), keep_aspect=False)
    t_f2 = get_dungeon_tile("floor_2", (tile, tile), keep_aspect=False)
    t_f3 = get_dungeon_tile("floor_3", (tile, tile), keep_aspect=False)
    t_cob = get_dungeon_tile("floor_cobble", (tile, tile), keep_aspect=False)
    t_moss = get_dungeon_tile("floor_moss", (tile, tile), keep_aspect=False)
    t_lava = get_dungeon_tile("lava", (tile, tile), keep_aspect=False)

    if t_f1 is not None:
        # Darken floor slightly (~62% brightness) so glowing bullets, coins, and pixel heroes pop crisply!
        fl_mult = (_clamp(mult_rgb[0] * 0.62), _clamp(mult_rgb[1] * 0.62), _clamp(mult_rgb[2] * 0.64))
        fl_mult_b = (_clamp(mult_rgb[0] * 0.57), _clamp(mult_rgb[1] * 0.57), _clamp(mult_rgb[2] * 0.59))
        p_f1 = _tint_tile(t_f1, fl_mult, add_rgb)
        p_f2 = _tint_tile(t_f2 or t_f1, fl_mult_b, add_rgb)
        p_f3 = _tint_tile(t_f3 or t_f1, fl_mult, add_rgb)
        p_cob = _tint_tile(t_cob or t_f1, fl_mult_b, add_rgb)
        p_moss = _tint_tile(t_moss or t_f1, (_clamp(fl_mult[0] * 0.92), _clamp(fl_mult[1] * 1.12), _clamp(fl_mult[2] * 0.95)), add_rgb)

        bg.set_clip(clip_rect)
        cols = aw // tile + 2
        rows = ah // tile + 2
        for r in range(rows):
            for c in range(cols):
                tx = ax + c * tile
                ty = ay + r * tile
                roll = rng.random()
                if level == 2 and roll < 0.28:
                    chosen = p_moss
                elif roll < 0.16:
                    chosen = p_cob
                elif roll < 0.34:
                    chosen = p_f3
                elif (r + c) % 2 == 0:
                    chosen = p_f1
                else:
                    chosen = p_f2
                bg.blit(chosen, (tx, ty))

                # Subtle Volcanic ember border tiles on Floor 4 corners
                if level == 4 and t_lava is not None and (
                    (r == 0 and c in (0, cols - 2)) or (r == rows - 2 and c in (0, cols - 2))
                ):
                    lava_dim = _tint_tile(t_lava, (185, 165, 160))
                    bg.blit(lava_dim, (tx, ty))

                # Crisp subtle grid mortar line
                pygame.draw.rect(bg, (16, 18, 28), (tx, ty, tile, tile), 1)
        bg.set_clip(None)
    else:
        cols = aw // tile + 2
        rows = ah // tile + 2
        for r in range(rows):
            for c in range(cols):
                tx = ax + c * tile
                ty = ay + r * tile
                tw = min(tile, ax + aw - tx)
                th = min(tile, ay + ah - ty)
                if tw <= 0 or th <= 0:
                    continue
                base_c = floor_a if (r + c) % 2 == 0 else floor_b
                jit = rng.randint(-3, 3)
                col = (_clamp(base_c[0] + jit), _clamp(base_c[1] + jit), _clamp(base_c[2] + jit))
                pygame.draw.rect(bg, col, (tx, ty, tw, th))

    # Crisp inner stone arena border frame
    pygame.draw.rect(bg, (_clamp(accent[0] * 0.72), _clamp(accent[1] * 0.72), _clamp(accent[2] * 0.72)), clip_rect, 2)

    # 3. Room-Type & Biome Center Floor Art (subtle, readable contrast!)
    cx = ax + aw // 2
    cy = ay + ah // 2

    if room_type == "BOSS":
        _draw_boss_arena_art(bg, ax, ay, aw, ah, cx, cy, level, t_lava, rng)
    elif room_type == "REST":
        # Cozy sanctuary stone mosaic circle
        pygame.draw.circle(bg, (_clamp(floor_b[0] + 12), _clamp(floor_b[1] + 22), _clamp(floor_b[2] + 16)), (cx, cy), 135)
        pygame.draw.circle(bg, (74, 152, 114), (cx, cy), 135, 3)
        pygame.draw.circle(bg, (58, 118, 92), (cx, cy), 110, 1)
    elif room_type in ("MERCHANT", "VENDING"):
        # Ornate merchant tapestry rug under shopkeeper
        rug = pygame.Rect(cx - 120, cy - 82, 240, 164)
        pygame.draw.rect(bg, (66, 36, 54), rug, border_radius=10)
        pygame.draw.rect(bg, (186, 142, 66), rug, 3, border_radius=10)
        pygame.draw.rect(bg, (124, 88, 54), rug.inflate(-14, -14), 1, border_radius=6)
    else:
        # Subtle compass / arcane floor medallion in center
        ring_col = (_clamp(floor_b[0] + 16), _clamp(floor_b[1] + 18), _clamp(floor_b[2] + 24))
        pygame.draw.circle(bg, ring_col, (cx, cy), 104, 2)
        pygame.draw.circle(bg, ring_col, (cx, cy), 74, 1)
        for a_deg in range(0, 360, 45):
            rad = math.radians(a_deg)
            x1 = cx + int(math.cos(rad) * 74)
            y1 = cy + int(math.sin(rad) * 74)
            x2 = cx + int(math.cos(rad) * 104)
            y2 = cy + int(math.sin(rad) * 104)
            pygame.draw.line(bg, ring_col, (x1, y1), (x2, y2), 1)

    # Ornate inlaid corner floor borders tucked neatly inside the 4 corners
    inlay_c = (_clamp(accent[0] // 2 + floor_b[0] // 2),
               _clamp(accent[1] // 2 + floor_b[1] // 2),
               _clamp(accent[2] // 2 + floor_b[2] // 2))
    for cx_sign, cy_sign, corner_x, corner_y in [
        (1, 1, ax + 18, ay + 18),
        (-1, 1, ax + aw - 18, ay + 18),
        (1, -1, ax + 18, ay + ah - 18),
        (-1, -1, ax + aw - 18, ay + ah - 18),
    ]:
        pygame.draw.line(bg, inlay_c, (corner_x, corner_y), (corner_x + cx_sign * 34, corner_y), 2)
        pygame.draw.line(bg, inlay_c, (corner_x, corner_y), (corner_x, corner_y + cy_sign * 34), 2)
        pygame.draw.rect(bg, inlay_c, (min(corner_x, corner_x + cx_sign * 12),
                                       min(corner_y, corner_y + cy_sign * 12), 12, 12), 1)

    # 4. Soft Ambient Center Light + Deep Inner Wall Drop-Shadow Vignette
    center_light = _make_radial_glow(int(aw * 0.46), glow_rgb, peak_alpha=26)
    bg.blit(center_light, (cx - center_light.get_width() // 2, cy - center_light.get_height() // 2))

    # Multi-step inner wall shadow along all 4 walls for rich 3D depth
    for i in range(16):
        alpha = int(110 * ((1.0 - i / 16.0) ** 1.8))
        sh = pygame.Surface((aw - i * 2, ah - i * 2), pygame.SRCALPHA)
        pygame.draw.rect(sh, (6, 7, 12, alpha), sh.get_rect(), 1)
        bg.blit(sh, (ax + i, ay + i))

    # South entrance stone threshold step
    step = pygame.Rect(cx - 64, ay + ah - 8, 128, 12)
    pygame.draw.rect(bg, wall_hi, step, border_radius=4)
    pygame.draw.rect(bg, accent, step, 1, border_radius=4)

    return bg


def draw_dungeon_background(surface, arena_rect, level, room_type, time_sec):
    """Blit cached high-detail stone room + soft feathered flickering wall sconces."""
    key = (arena_rect, level, room_type, "new_floor")
    bg = _ROOM_BG_CACHE.get(key)
    ax, ay, aw, ah = arena_rect
    if bg is None:
        bg=pygame.Surface((ax*2+aw,ay+ah+60)); bg.fill((10,12,18))
        t1=get_dungeon_tile("floor_1",(48,48)); t2=get_dungeon_tile("floor_2",(48,48)) or t1; tm=get_dungeon_tile("floor_moss",(48,48)) or t1
        rng=random.Random(level*100+sum(map(ord,room_type)))
        if t1 is not None:
            bg.set_clip(pygame.Rect(ax,ay,aw,ah))
            for y in range(ay,ay+ah,48):
                for x in range(ax,ax+aw,48):
                    r=rng.random(); bg.blit(tm if r<.18 else t2 if r<.55 else t1,(x,y))
            bg.set_clip(None)
        shade=pygame.Surface((aw,ah),pygame.SRCALPHA); shade.fill((10,12,18,85)); bg.blit(shade,(ax,ay))
        _ROOM_BG_CACHE[key]=bg
    surface.blit(bg,(0,0))


def draw_character_figure(surface, cx, cy, class_name, facing=(1, 0), walk_phase=0.0,
                          attack_anim=0.0, scale=1.0, hurt=False, downed=False,
                          shield_block=False, team_shield=False, taunt=False,
                          player_index=None, time_sec=0.0, moving=True):
    """
    Draw animated pixel-art hero sprites (Knight, Mage, Archer, Tank) loaded from
    assets/<class>_sheet.jpg with directional walk, skill block, and attack animations
    (with procedural fallback if assets are absent).
    """
    cx = int(cx)
    cy = int(cy)
    fx, fy = facing
    dir_x = 1 if fx >= 0 else -1
    angle = math.atan2(fy, fx)

    # Walking bob and leg stride
    bob = int(math.sin(walk_phase * 2.0) * 2.0 * scale) if (moving and not downed) else 0
    stride = int(math.sin(walk_phase) * 5.0 * scale) if (moving and not downed) else 0

    # Ground shadow
    sh_w = int(36 * scale)
    sh_h = int(13 * scale)
    shadow = pygame.Surface((sh_w, sh_h), pygame.SRCALPHA)
    pygame.draw.ellipse(shadow, (0, 0, 0, 118), (0, 0, sh_w, sh_h))
    surface.blit(shadow, (cx - sh_w // 2, cy + int(15 * scale)))

    # Player identification ring (P1 cyan, P2 gold)
    if player_index is not None:
        ring_col = P1_COLOR if player_index == 0 else P2_COLOR
        ring_r = int(23 * scale)
        pygame.draw.ellipse(
            surface, ring_col,
            (cx - ring_r, cy + int(11 * scale), ring_r * 2, int(13 * scale)), 2
        )

    # Taunt shockwave aura
    if taunt:
        pulse = (time_sec * 3.0) % 1.0
        r = int((26 + pulse * 38) * scale)
        alpha = int((1.0 - pulse) * 180)
        aura = pygame.Surface((r * 2 + 4, r * 2 + 4), pygame.SRCALPHA)
        pygame.draw.circle(aura, (255, 80, 70, alpha), (r + 2, r + 2), r, 3)
        surface.blit(aura, (cx - r - 2, cy - r - 2))

    # Downed / Defeated state
    if downed:
        # Fallen silhouette + pulsing golden revival halo
        pulse_r = int((28 + math.sin(time_sec * 5.0) * 4) * scale)
        halo = pygame.Surface((pulse_r * 2 + 6, pulse_r * 2 + 6), pygame.SRCALPHA)
        pygame.draw.circle(halo, (255, 215, 80, 140), (pulse_r + 3, pulse_r + 3), pulse_r, 3)
        surface.blit(halo, (cx - pulse_r - 3, cy - pulse_r - 3))

        px_frames = get_hero_pixel_frames(class_name, int(round(58 * scale)))
        if px_frames is not None:
            fallen = pygame.transform.rotate(px_frames["right"][0], 90)
            dim = fallen.copy()
            dim.fill((170, 150, 150, 215), special_flags=pygame.BLEND_RGBA_MULT)
            surface.blit(dim, (cx - dim.get_width() // 2, cy - dim.get_height() // 2 + int(4 * scale)))
            return

        # Procedural fallback fallen body
        pygame.draw.ellipse(surface, (85, 88, 105), (cx - int(18 * scale), cy - int(4 * scale), int(36 * scale), int(16 * scale)))
        pygame.draw.circle(surface, (185, 165, 150), (cx - int(14 * scale), cy + int(2 * scale)), int(9 * scale))
        ex, ey = cx - int(14 * scale), cy + int(1 * scale)
        pygame.draw.line(surface, RED, (ex - 4, ey - 3), (ex - 1, ey + 1), 2)
        pygame.draw.line(surface, RED, (ex - 1, ey - 3), (ex - 4, ey + 1), 2)
        pygame.draw.line(surface, RED, (ex + 1, ey - 3), (ex + 4, ey + 1), 2)
        pygame.draw.line(surface, RED, (ex + 4, ey - 3), (ex + 1, ey + 1), 2)
        return

    s = scale
    by = cy - bob

    # Render pixel-art hero sheet frame when available!
    px_frames = get_hero_pixel_frames(class_name, int(round(58 * scale)))
    if px_frames is not None:
        if attack_anim > 0.05:
            strip = px_frames["atk_right" if dir_x > 0 else "atk_left"]
            prog = max(0.0, min(0.999, 1.0 - attack_anim))
            frame = strip[min(len(strip) - 1, int(prog * len(strip)))]
        elif shield_block:
            strip = px_frames["skill_right" if dir_x > 0 else "skill_left"]
            frame = strip[min(len(strip) - 1, int(time_sec * 8.0) % len(strip))]
        elif not moving:
            if fy < -0.5 and abs(fy) > abs(fx):
                frame = px_frames["up"][0]
            elif fy > 0.5 and abs(fy) > abs(fx):
                frame = px_frames["down"][0]
            else:
                frame = px_frames["right" if dir_x > 0 else "left"][0]
        else:
            if fy < -0.5 and abs(fy) > abs(fx):
                strip = px_frames["up"]
            elif fy > 0.5 and abs(fy) > abs(fx):
                strip = px_frames["down"]
            else:
                strip = px_frames["right" if dir_x > 0 else "left"]
            frame = strip[int(walk_phase * 1.35) % len(strip)]

        if hurt:
            flashed = frame.copy()
            flashed.fill((120, 20, 20, 0), special_flags=pygame.BLEND_RGB_ADD)
            frame = flashed

        foot_y = cy + int(22 * scale) - (bob // 2)
        surface.blit(frame, (cx - frame.get_width() // 2, foot_y - frame.get_height()))

        # Active Shield Block bubble (Knight Skill 1)
        if shield_block:
            r = int(30 * s)
            bub = pygame.Surface((r * 2 + 4, r * 2 + 4), pygame.SRCALPHA)
            pygame.draw.circle(bub, (80, 225, 255, 65), (r + 2, r + 2), r)
            pygame.draw.circle(bub, (120, 240, 255, 210), (r + 2, r + 2), r, 3)
            surface.blit(bub, (cx - r - 2, cy - r - 2))

        # Active Team Shield barrier (Tank Skill 2)
        if team_shield:
            r = int(33 * s)
            bub = pygame.Surface((r * 2 + 4, r * 2 + 4), pygame.SRCALPHA)
            pygame.draw.circle(bub, (255, 215, 75, 45), (r + 2, r + 2), r)
            pygame.draw.circle(bub, (255, 224, 110, 200), (r + 2, r + 2), r, 2)
            surface.blit(bub, (cx - r - 2, cy - r - 2))
        return

    # Animated feet / boots
    boot_col = (56, 42, 34) if class_name != "Tank" else (64, 70, 82)
    pygame.draw.ellipse(surface, boot_col, (cx - int(10 * s) + stride, cy + int(11 * s), int(9 * s), int(7 * s)))
    pygame.draw.ellipse(surface, boot_col, (cx + int(1 * s) - stride, cy + int(11 * s), int(9 * s), int(7 * s)))

    # Hurt tint helper
    def c(rgb):
        if hurt:
            return (_clamp(rgb[0] + 120), _clamp(rgb[1] - 40), _clamp(rgb[2] - 40))
        return rgb

    if class_name == "Knight":
        # Flowing red cape behind
        cape_pts = [
            (cx - int(8 * s * dir_x), by - int(6 * s)),
            (cx - int(18 * s * dir_x), by + int(13 * s)),
            (cx - int(2 * s * dir_x), by + int(12 * s)),
        ]
        pygame.draw.polygon(surface, c((184, 44, 58)), cape_pts)

        # Steel torso + royal blue tabard
        body = pygame.Rect(cx - int(11 * s), by - int(8 * s), int(22 * s), int(22 * s))
        pygame.draw.rect(surface, c((175, 186, 204)), body, border_radius=int(5 * s))
        tabard = pygame.Rect(cx - int(6 * s), by - int(5 * s), int(12 * s), int(18 * s))
        pygame.draw.rect(surface, c((56, 114, 212)), tabard, border_radius=int(2 * s))
        # Gold cross emblem
        pygame.draw.line(surface, GOLD, (cx, by - int(3 * s)), (cx, by + int(9 * s)), max(1, int(2 * s)))
        pygame.draw.line(surface, GOLD, (cx - int(4 * s), by + int(2 * s)), (cx + int(4 * s), by + int(2 * s)), max(1, int(2 * s)))

        # Visored steel helmet
        head_y = by - int(15 * s)
        pygame.draw.circle(surface, c((198, 208, 224)), (cx, head_y), int(11 * s))
        pygame.draw.circle(surface, (90, 100, 120), (cx, head_y), int(11 * s), max(1, int(2 * s)))
        # Helmet visor slit
        vx = cx + int(3 * s * dir_x)
        pygame.draw.rect(surface, (28, 34, 48), (vx - int(5 * s), head_y - int(2 * s), int(10 * s), int(4 * s)), border_radius=2)
        # Red plume crest
        plume = [
            (cx - int(2 * s * dir_x), head_y - int(10 * s)),
            (cx - int(12 * s * dir_x), head_y - int(18 * s)),
            (cx + int(4 * s * dir_x), head_y - int(15 * s)),
        ]
        pygame.draw.polygon(surface, c((226, 56, 68)), plume)

        # Kite shield on off-hand
        sh_x = cx - int(13 * s * dir_x)
        sh_y = by + int(2 * s)
        shield_pts = [
            (sh_x - int(6 * s), sh_y - int(8 * s)),
            (sh_x + int(6 * s), sh_y - int(8 * s)),
            (sh_x + int(5 * s), sh_y + int(3 * s)),
            (sh_x, sh_y + int(10 * s)),
            (sh_x - int(5 * s), sh_y + int(3 * s)),
        ]
        sh_col = (110, 236, 255) if shield_block else c((78, 134, 222))
        pygame.draw.polygon(surface, sh_col, shield_pts)
        pygame.draw.polygon(surface, GOLD, shield_pts, max(1, int(2 * s)))

        # Broadsword (swings visibly during attack_anim!)
        swing_offset = math.sin(attack_anim * math.pi) * 1.35 * dir_x
        sw_angle = angle - 0.55 * dir_x + swing_offset
        hand_x = cx + int(10 * s * dir_x)
        hand_y = by + int(1 * s)
        tip_x = hand_x + int(math.cos(sw_angle) * 28 * s)
        tip_y = hand_y + int(math.sin(sw_angle) * 28 * s)
        pygame.draw.line(surface, (232, 240, 252), (hand_x, hand_y), (tip_x, tip_y), max(2, int(4 * s)))
        # Crossguard
        gx = hand_x + int(math.cos(sw_angle) * 6 * s)
        gy = hand_y + int(math.sin(sw_angle) * 6 * s)
        px, py = -math.sin(sw_angle) * 6 * s, math.cos(sw_angle) * 6 * s
        pygame.draw.line(surface, GOLD, (gx - px, gy - py), (gx + px, gy + py), max(2, int(3 * s)))

    elif class_name == "Mage":
        # Flowing royal purple robe
        robe_pts = [
            (cx - int(9 * s), by - int(8 * s)),
            (cx + int(9 * s), by - int(8 * s)),
            (cx + int(14 * s), by + int(15 * s)),
            (cx - int(14 * s), by + int(15 * s)),
        ]
        pygame.draw.polygon(surface, c((102, 54, 174)), robe_pts)
        pygame.draw.polygon(surface, GOLD, robe_pts, max(1, int(1.5 * s)))
        # Inner tunic strip
        pygame.draw.line(surface, GOLD, (cx, by - int(6 * s)), (cx, by + int(14 * s)), max(1, int(2 * s)))

        # Face under wizard hat
        head_y = by - int(14 * s)
        pygame.draw.circle(surface, c((236, 206, 178)), (cx, head_y), int(9 * s))
        # Glowing arcane eyes
        ex = cx + int(3 * s * dir_x)
        pygame.draw.circle(surface, CYAN, (ex - int(2 * s), head_y), max(1, int(2 * s)))
        pygame.draw.circle(surface, CYAN, (ex + int(3 * s), head_y), max(1, int(2 * s)))

        # Pointed wizard hat + gold band
        brim = pygame.Rect(cx - int(15 * s), head_y - int(9 * s), int(30 * s), int(6 * s))
        pygame.draw.ellipse(surface, c((76, 38, 146)), brim)
        hat_pts = [
            (cx - int(11 * s), head_y - int(6 * s)),
            (cx + int(11 * s), head_y - int(6 * s)),
            (cx - int(4 * s * dir_x), head_y - int(27 * s)),
        ]
        pygame.draw.polygon(surface, c((92, 46, 168)), hat_pts)
        pygame.draw.line(surface, GOLD, (cx - int(9 * s), head_y - int(8 * s)), (cx + int(9 * s), head_y - int(8 * s)), max(2, int(2.5 * s)))

        # Glowing Crystal Staff
        cast_push = int(math.sin(attack_anim * math.pi) * 8 * s)
        st_x = cx + int((13 + cast_push) * s * dir_x)
        pygame.draw.line(surface, (124, 82, 46), (st_x, by + int(14 * s)), (st_x, by - int(16 * s)), max(2, int(3.5 * s)))
        orb_r = int((5.5 + math.sin(time_sec * 7.0) * 1.2 + attack_anim * 3.0) * s)
        pygame.draw.circle(surface, (200, 125, 255), (st_x, by - int(18 * s)), orb_r)
        pygame.draw.circle(surface, WHITE, (st_x, by - int(18 * s)), max(1, int(orb_r * 0.45)))

    elif class_name == "Archer":
        # Quiver of arrows on back
        qx = cx - int(10 * s * dir_x)
        pygame.draw.rect(surface, (126, 78, 42), (qx - int(3 * s), by - int(10 * s), int(6 * s), int(15 * s)), border_radius=2)
        pygame.draw.line(surface, WHITE, (qx - int(2 * s), by - int(10 * s)), (qx - int(5 * s), by - int(15 * s)), max(1, int(2 * s)))
        pygame.draw.line(surface, WHITE, (qx + int(1 * s), by - int(10 * s)), (qx + int(2 * s), by - int(15 * s)), max(1, int(2 * s)))

        # Ranger green cloak & leather tunic
        cloak_pts = [
            (cx - int(10 * s), by - int(9 * s)),
            (cx + int(10 * s), by - int(9 * s)),
            (cx + int(12 * s), by + int(12 * s)),
            (cx - int(12 * s), by + int(12 * s)),
        ]
        pygame.draw.polygon(surface, c((46, 134, 82)), cloak_pts)
        # Leather chest strap
        pygame.draw.line(surface, (112, 72, 40), (cx - int(8 * s), by - int(7 * s)), (cx + int(8 * s), by + int(9 * s)), max(2, int(3 * s)))

        # Head + Hooded Ranger Cap + Feather
        head_y = by - int(14 * s)
        pygame.draw.circle(surface, c((238, 204, 174)), (cx, head_y), int(9 * s))
        # Eyes
        ex = cx + int(3 * s * dir_x)
        pygame.draw.circle(surface, (30, 35, 40), (ex - int(2 * s), head_y), max(1, int(1.6 * s)))
        pygame.draw.circle(surface, (30, 35, 40), (ex + int(3 * s), head_y), max(1, int(1.6 * s)))
        # Green hood/cap
        hood_pts = [
            (cx - int(11 * s), head_y - int(3 * s)),
            (cx + int(11 * s), head_y - int(3 * s)),
            (cx + int(5 * s * dir_x), head_y - int(13 * s)),
            (cx - int(10 * s * dir_x), head_y - int(12 * s)),
        ]
        pygame.draw.polygon(surface, c((36, 114, 68)), hood_pts)
        # Bright red/gold feather
        pygame.draw.line(surface, GOLD, (cx - int(6 * s * dir_x), head_y - int(9 * s)), (cx - int(14 * s * dir_x), head_y - int(18 * s)), max(2, int(2.5 * s)))

        # Curved Recurve Bow aimed along facing angle
        bow_cx = cx + int(math.cos(angle) * 12 * s)
        bow_cy = by + int(math.sin(angle) * 12 * s)
        perp_x, perp_y = -math.sin(angle), math.cos(angle)
        top_x = bow_cx + int(perp_x * 13 * s - math.cos(angle) * 5 * s)
        top_y = bow_cy + int(perp_y * 13 * s - math.sin(angle) * 5 * s)
        bot_x = bow_cx - int(perp_x * 13 * s + math.cos(angle) * 5 * s)
        bot_y = bow_cy - int(perp_y * 13 * s + math.sin(angle) * 5 * s)
        mid_x = bow_cx + int(math.cos(angle) * 4 * s)
        mid_y = bow_cy + int(math.sin(angle) * 4 * s)
        pygame.draw.lines(surface, (168, 112, 56), False, [(top_x, top_y), (mid_x, mid_y), (bot_x, bot_y)], max(2, int(3 * s)))
        # Bowstring
        pull = int(attack_anim * 6 * s)
        str_x = bow_cx - int(math.cos(angle) * (4 + pull) * s)
        str_y = bow_cy - int(math.sin(angle) * (4 + pull) * s)
        pygame.draw.lines(surface, (225, 225, 235), False, [(top_x, top_y), (str_x, str_y), (bot_x, bot_y)], 1)
        # Notched arrow
        arr_tip_x = bow_cx + int(math.cos(angle) * 14 * s)
        arr_tip_y = bow_cy + int(math.sin(angle) * 14 * s)
        pygame.draw.line(surface, GOLD, (str_x, str_y), (arr_tip_x, arr_tip_y), max(1, int(2 * s)))

    elif class_name == "Tank":
        # Massive bulky armor torso + wide shoulder pauldrons
        body = pygame.Rect(cx - int(15 * s), by - int(10 * s), int(30 * s), int(25 * s))
        pygame.draw.rect(surface, c((108, 116, 134)), body, border_radius=int(6 * s))
        pygame.draw.rect(surface, c((212, 152, 62)), body, max(2, int(2 * s)), border_radius=int(6 * s))
        # Pauldrons
        pygame.draw.circle(surface, c((134, 144, 164)), (cx - int(14 * s), by - int(6 * s)), int(7 * s))
        pygame.draw.circle(surface, c((134, 144, 164)), (cx + int(14 * s), by - int(6 * s)), int(7 * s))

        # Horned Iron Greathelm
        head_y = by - int(17 * s)
        helm = pygame.Rect(cx - int(11 * s), head_y - int(10 * s), int(22 * s), int(20 * s))
        pygame.draw.rect(surface, c((128, 136, 156)), helm, border_radius=int(5 * s))
        pygame.draw.rect(surface, (42, 46, 58), (cx - int(7 * s), head_y - int(2 * s), int(14 * s), int(4 * s)))
        # Viking horns
        pygame.draw.polygon(surface, (230, 220, 198), [
            (cx - int(10 * s), head_y - int(6 * s)),
            (cx - int(19 * s), head_y - int(16 * s)),
            (cx - int(8 * s), head_y - int(10 * s)),
        ])
        pygame.draw.polygon(surface, (230, 220, 198), [
            (cx + int(10 * s), head_y - int(6 * s)),
            (cx + int(19 * s), head_y - int(16 * s)),
            (cx + int(8 * s), head_y - int(10 * s)),
        ])

        # Heavy Warhammer
        swing = math.sin(attack_anim * math.pi) * 1.2 * dir_x
        wa = angle - 0.5 * dir_x + swing
        hx = cx - int(12 * s * dir_x)
        hy = by
        tx = hx + int(math.cos(wa) * 24 * s)
        ty = hy + int(math.sin(wa) * 24 * s)
        pygame.draw.line(surface, (118, 78, 42), (hx, hy), (tx, ty), max(2, int(3.5 * s)))
        pygame.draw.circle(surface, (176, 184, 200), (tx, ty), int(6 * s))

        # Oversized Tower Shield in front
        sh_x = cx + int(14 * s * dir_x)
        sh_rect = pygame.Rect(sh_x - int(7 * s), by - int(11 * s), int(14 * s), int(26 * s))
        pygame.draw.rect(surface, c((186, 126, 48)), sh_rect, border_radius=int(3 * s))
        pygame.draw.rect(surface, GOLD, sh_rect, max(2, int(2 * s)), border_radius=int(3 * s))
        pygame.draw.circle(surface, (236, 204, 118), sh_rect.center, int(3.5 * s))

    # Active Shield Block bubble (Knight Skill 1)
    if shield_block:
        r = int(28 * s)
        bub = pygame.Surface((r * 2 + 4, r * 2 + 4), pygame.SRCALPHA)
        pygame.draw.circle(bub, (80, 225, 255, 65), (r + 2, r + 2), r)
        pygame.draw.circle(bub, (120, 240, 255, 210), (r + 2, r + 2), r, 3)
        surface.blit(bub, (cx - r - 2, by - r - 2))

    # Active Team Shield barrier (Tank Skill 2)
    if team_shield:
        r = int(31 * s)
        bub = pygame.Surface((r * 2 + 4, r * 2 + 4), pygame.SRCALPHA)
        pygame.draw.circle(bub, (255, 215, 75, 45), (r + 2, r + 2), r)
        pygame.draw.circle(bub, (255, 224, 110, 200), (r + 2, r + 2), r, 2)
        surface.blit(bub, (cx - r - 2, by - r - 2))


def draw_enemy_figure(surface, enemy, time_sec):
    """Draw detailed animated forms for regular dungeon enemies."""
    cx, cy = int(enemy.x), int(enemy.y)
    r = int(enemy.radius)
    bob = int(math.sin(time_sec * 8.0 + enemy.anim_seed) * 2.5)
    dir_x = 1 if enemy.facing[0] >= 0 else -1
    hurt = enemy.hurt_flash > 0

    def c(rgb):
        if hurt:
            return (_clamp(rgb[0] + 120), _clamp(rgb[1] - 30), _clamp(rgb[2] - 30))
        return rgb

    # Shadow
    sh = pygame.Surface((r * 2 + 6, 12), pygame.SRCALPHA)
    pygame.draw.ellipse(sh, (0, 0, 0, 100), (0, 0, r * 2 + 6, 12))
    surface.blit(sh, (cx - r - 3, cy + r - 4))

    kind = enemy.kind
    by = cy - bob

    if kind == "goblin":
        # Ragged body
        pygame.draw.rect(surface, c((114, 78, 48)), (cx - 10, by - 4, 20, 18), border_radius=4)
        # Green head + pointy ears
        pygame.draw.polygon(surface, c((86, 168, 72)), [(cx - 10, by - 12), (cx - 21, by - 17), (cx - 8, by - 6)])
        pygame.draw.polygon(surface, c((86, 168, 72)), [(cx + 10, by - 12), (cx + 21, by - 17), (cx + 8, by - 6)])
        pygame.draw.circle(surface, c((94, 182, 78)), (cx, by - 11), 11)
        # Glowing yellow eyes
        pygame.draw.circle(surface, GOLD, (cx + 3 * dir_x - 3, by - 12), 2)
        pygame.draw.circle(surface, GOLD, (cx + 3 * dir_x + 3, by - 12), 2)
        # Jagged dagger
        dx = cx + 12 * dir_x
        pygame.draw.line(surface, (215, 222, 232), (dx, by + 2), (dx + 10 * dir_x, by - 8), 3)

    elif kind == "skeleton":
        # Ribcage
        pygame.draw.rect(surface, c((216, 216, 224)), (cx - 8, by - 4, 16, 16), border_radius=3)
        for ry in (-1, 3, 7):
            pygame.draw.line(surface, (42, 44, 56), (cx - 6, by + ry), (cx + 6, by + ry), 2)
        # Skull
        pygame.draw.circle(surface, c((236, 236, 242)), (cx, by - 13), 10)
        pygame.draw.circle(surface, (24, 24, 34), (cx - 3 + dir_x, by - 13), 2)
        pygame.draw.circle(surface, (24, 24, 34), (cx + 3 + dir_x, by - 13), 2)
        # Bone bow
        bx = cx + 11 * dir_x
        pygame.draw.arc(surface, (218, 206, 180), (bx - 7, by - 11, 14, 22), -1.3 if dir_x > 0 else 1.8, 1.3 if dir_x > 0 else 4.4, 3)

    elif kind == "slime":
        squash = math.sin(time_sec * 7.0 + enemy.anim_seed) * 3
        w = int(r * 2 + squash)
        h = int(r * 1.7 - squash * 0.7)
        slime_rect = pygame.Rect(cx - w // 2, cy - h // 2 + 4, w, h)
        pygame.draw.ellipse(surface, c((76, 204, 134)), slime_rect)
        pygame.draw.ellipse(surface, c((138, 242, 178)), (slime_rect.x + 5, slime_rect.y + 4, w // 2, h // 3))
        pygame.draw.circle(surface, (20, 42, 28), (cx - 5, cy), 3)
        pygame.draw.circle(surface, (20, 42, 28), (cx + 5, cy), 3)

    elif kind == "magma_mage":
        # Obsidian fire robe + crimson flame wizard hat + molten ember orb staff!
        pygame.draw.polygon(surface, c((128, 36, 42)), [(cx - 12, by + 15), (cx + 12, by + 15), (cx + 8, by - 5), (cx - 8, by - 5)])
        pygame.draw.line(surface, GOLD, (cx, by - 3), (cx, by + 14), 2)
        pygame.draw.circle(surface, c((62, 54, 68)), (cx, by - 12), 10)
        pygame.draw.circle(surface, ORANGE, (cx - 3 + dir_x, by - 12), 2)
        pygame.draw.circle(surface, ORANGE, (cx + 3 + dir_x, by - 12), 2)
        # Pointed crimson mage hat with gold brim
        pygame.draw.line(surface, GOLD, (cx - 13, by - 18), (cx + 13, by - 18), 3)
        pygame.draw.polygon(surface, c((196, 48, 44)), [(cx - 10, by - 18), (cx + 10, by - 18), (cx - 2 * dir_x, by - 33)])
        # Ember staff
        sx = cx + 13 * dir_x
        pygame.draw.line(surface, (112, 74, 44), (sx, by + 13), (sx, by - 15), 3)
        pygame.draw.circle(surface, ORANGE, (sx, by - 18), 5)
        pygame.draw.circle(surface, GOLD, (sx, by - 18), 2)

    else:  # shadow_knight
        pygame.draw.rect(surface, c((56, 46, 78)), (cx - 13, by - 8, 26, 24), border_radius=5)
        pygame.draw.circle(surface, c((72, 58, 102)), (cx, by - 16), 12)
        # Glowing crimson visor
        pygame.draw.rect(surface, RED, (cx - 6 + 2 * dir_x, by - 18, 12, 3))
        # Dark horns
        pygame.draw.polygon(surface, (164, 96, 232), [(cx - 9, by - 22), (cx - 15, by - 31), (cx - 4, by - 25)])
        pygame.draw.polygon(surface, (164, 96, 232), [(cx + 9, by - 22), (cx + 15, by - 31), (cx + 4, by - 25)])
        # Greatsword
        pygame.draw.line(surface, (208, 124, 248), (cx + 13 * dir_x, by + 4), (cx + 22 * dir_x, by - 20), 4)

    # Regular monster Skill Windup Telegraph Ring & "!" Charge Spark!
    windup = getattr(enemy, "skill_windup", 0.0)
    if windup > 0:
        skill_col = getattr(enemy, "skill_color", GOLD)
        pulse_r = r + 7 + int(math.sin(time_sec * 24.0) * 3)
        pygame.draw.circle(surface, skill_col, (cx, cy), pulse_r, 2)
        # Exclamation charge indicator above HP bar
        ey_top = cy - r - 28
        pygame.draw.circle(surface, skill_col, (cx, ey_top), 6)
        pygame.draw.circle(surface, WHITE, (cx, ey_top), 3)
    elif getattr(enemy, "lunge_timer", 0.0) > 0:
        pygame.draw.circle(surface, GOLD, (cx, cy), r + 5, 2)

    # Mini HP bar above enemy
    bar_w = 34
    bar_h = 5
    bx = cx - bar_w // 2
    by_bar = cy - r - 18
    ratio = max(0.0, enemy.hp / max(1, enemy.max_hp))
    pygame.draw.rect(surface, (28, 28, 36), (bx - 1, by_bar - 1, bar_w + 2, bar_h + 2))
    pygame.draw.rect(surface, RED, (bx, by_bar, int(bar_w * ratio), bar_h))


def draw_boss_figure(surface, boss, time_sec):
    """Draw 5 distinct, imposing Boss forms matching each dungeon level."""
    cx, cy = int(boss.x), int(boss.y)
    r = int(boss.radius)
    bob = int(math.sin(time_sec * 4.5) * 4.0)
    hurt = boss.hurt_flash > 0
    enraged = boss.phase == 2

    def c(rgb):
        if hurt:
            return (_clamp(rgb[0] + 110), _clamp(rgb[1] - 30), _clamp(rgb[2] - 30))
        return rgb

    # Enraged Phase 2 pulsing aura
    if enraged:
        pr = r + 14 + int(math.sin(time_sec * 10.0) * 5)
        aura = pygame.Surface((pr * 2 + 6, pr * 2 + 6), pygame.SRCALPHA)
        pygame.draw.circle(aura, (255, 64, 82, 75), (pr + 3, pr + 3), pr)
        pygame.draw.circle(aura, (255, 110, 80, 180), (pr + 3, pr + 3), pr, 3)
        surface.blit(aura, (cx - pr - 3, cy - pr - 3))

    # Shadow
    sh = pygame.Surface((r * 2 + 24, 22), pygame.SRCALPHA)
    pygame.draw.ellipse(sh, (0, 0, 0, 125), (0, 0, r * 2 + 24, 22))
    surface.blit(sh, (cx - r - 12, cy + r - 6))

    by = cy - bob
    lvl = boss.level

    if lvl == 1:
        # Stone Golem Guardian
        pygame.draw.rect(surface, c((118, 124, 136)), (cx - 34, by - 26, 68, 56), border_radius=12)
        pygame.draw.rect(surface, (74, 80, 92), (cx - 34, by - 26, 68, 56), 3, border_radius=12)
        # Floating boulder fists
        fist_off = int(math.sin(time_sec * 6.0) * 6)
        pygame.draw.circle(surface, c((134, 140, 152)), (cx - 46, by + fist_off), 15)
        pygame.draw.circle(surface, c((134, 140, 152)), (cx + 46, by - fist_off), 15)
        # Glowing cyan core & rune eyes
        core_col = RED if enraged else CYAN
        pygame.draw.polygon(surface, core_col, [(cx, by - 6), (cx + 10, by + 6), (cx, by + 18), (cx - 10, by + 6)])
        pygame.draw.circle(surface, core_col, (cx - 12, by - 14), 5)
        pygame.draw.circle(surface, core_col, (cx + 12, by - 14), 5)

    elif lvl == 2:
        # Crypt Warden (Crowned Skeletal Lord with Scythe)
        pygame.draw.polygon(surface, c((76, 44, 118)), [(cx - 30, by - 18), (cx + 30, by - 18), (cx + 38, by + 34), (cx - 38, by + 34)])
        pygame.draw.circle(surface, c((232, 232, 240)), (cx, by - 26), 20)
        # Jagged gold crown
        crown = [(cx - 18, by - 40), (cx - 12, by - 54), (cx - 4, by - 44), (cx, by - 58), (cx + 4, by - 44), (cx + 12, by - 54), (cx + 18, by - 40)]
        pygame.draw.polygon(surface, GOLD, crown)
        eye_col = RED if enraged else GREEN
        pygame.draw.circle(surface, eye_col, (cx - 7, by - 26), 4)
        pygame.draw.circle(surface, eye_col, (cx + 7, by - 26), 4)
        # Giant Scythe
        pygame.draw.line(surface, (140, 126, 114), (cx + 28, by + 32), (cx + 38, by - 36), 5)
        pygame.draw.arc(surface, (215, 224, 240), (cx + 14, by - 46, 44, 30), 0.2, 2.7, 6)

    elif lvl == 3:
        # Venom Spider Queen
        for side in (-1, 1):
            for i in range(4):
                ang = (i - 1.5) * 0.45 + math.sin(time_sec * 8.0 + i) * 0.12
                lx1 = cx + side * 24
                ly1 = by + (i - 1.5) * 9
                lx2 = cx + side * int(48 + math.cos(ang) * 10)
                ly2 = by + (i - 1.5) * 15 - 6
                lx3 = cx + side * 56
                ly3 = by + (i - 1.5) * 18 + 12
                pygame.draw.lines(surface, c((74, 48, 92)), False, [(lx1, ly1), (lx2, ly2), (lx3, ly3)], 4)
        pygame.draw.ellipse(surface, c((92, 54, 124)), (cx - 32, by - 28, 64, 52))
        pygame.draw.circle(surface, c((136, 224, 72)), (cx, by - 8), 14)
        # Multiple glowing venom eyes
        for ex in (-12, -5, 5, 12):
            pygame.draw.circle(surface, (166, 255, 84) if not enraged else RED, (cx + ex, by + 10), 3)

    elif lvl == 4:
        # Abyssal Warlord (Horned Demon General)
        wing_flap = int(math.sin(time_sec * 7.0) * 10)
        pygame.draw.polygon(surface, c((132, 34, 46)), [(cx - 18, by - 12), (cx - 64, by - 34 + wing_flap), (cx - 48, by + 18)])
        pygame.draw.polygon(surface, c((132, 34, 46)), [(cx + 18, by - 12), (cx + 64, by - 34 + wing_flap), (cx + 48, by + 18)])
        pygame.draw.rect(surface, c((168, 46, 52)), (cx - 28, by - 22, 56, 52), border_radius=10)
        pygame.draw.circle(surface, c((196, 58, 56)), (cx, by - 30), 19)
        # Obsidian horns
        pygame.draw.polygon(surface, (42, 34, 44), [(cx - 14, by - 40), (cx - 34, by - 60), (cx - 6, by - 46)])
        pygame.draw.polygon(surface, (42, 34, 44), [(cx + 14, by - 40), (cx + 34, by - 60), (cx + 6, by - 46)])
        pygame.draw.circle(surface, GOLD, (cx - 7, by - 30), 4)
        pygame.draw.circle(surface, GOLD, (cx + 7, by - 30), 4)
        # Flame blade
        pygame.draw.line(surface, ORANGE, (cx + 30, by + 20), (cx + 48, by - 28), 6)
        pygame.draw.line(surface, GOLD, (cx + 30, by + 20), (cx + 48, by - 28), 2)

    else:
        # Level 5 Final Boss: Shadow Dragon Overlord
        flap = int(math.sin(time_sec * 6.5) * 16)
        # Massive dragon wings
        pygame.draw.polygon(surface, c((78, 38, 126)), [
            (cx - 20, by - 8), (cx - 82, by - 42 + flap), (cx - 72, by + 12 + flap // 2), (cx - 36, by + 20)
        ])
        pygame.draw.polygon(surface, c((78, 38, 126)), [
            (cx + 20, by - 8), (cx + 82, by - 42 + flap), (cx + 72, by + 12 + flap // 2), (cx + 36, by + 20)
        ])
        pygame.draw.polygon(surface, PURPLE, [
            (cx - 20, by - 8), (cx - 82, by - 42 + flap), (cx - 72, by + 12 + flap // 2), (cx - 36, by + 20)
        ], 2)
        pygame.draw.polygon(surface, PURPLE, [
            (cx + 20, by - 8), (cx + 82, by - 42 + flap), (cx + 72, by + 12 + flap // 2), (cx + 36, by + 20)
        ], 2)
        # Dragon body & scales
        pygame.draw.ellipse(surface, c((56, 30, 92)), (cx - 32, by - 24, 64, 58))
        pygame.draw.ellipse(surface, c((128, 72, 184)), (cx - 16, by - 10, 32, 36))
        # Dragon head + horns + fiery eyes
        pygame.draw.polygon(surface, c((68, 36, 112)), [(cx - 22, by - 36), (cx + 22, by - 36), (cx + 14, by - 12), (cx - 14, by - 12)])
        pygame.draw.polygon(surface, GOLD, [(cx - 18, by - 36), (cx - 36, by - 62), (cx - 8, by - 38)])
        pygame.draw.polygon(surface, GOLD, [(cx + 18, by - 36), (cx + 36, by - 62), (cx + 8, by - 38)])
        eye_c = RED if enraged else ORANGE
        pygame.draw.circle(surface, eye_c, (cx - 8, by - 26), 4)
        pygame.draw.circle(surface, eye_c, (cx + 8, by - 26), 4)


def draw_exit_door(surface, rect, unlocked, label, font, time_sec):
    """Draw the pixel-art stone archway portal at top-center of the arena + readable badge."""
    tile_key = ("portal_open_1" if int(time_sec * 4.5) % 2 == 0 else "portal_open_2") if unlocked else "portal_locked"
    portal_img = get_dungeon_tile(tile_key, (62, 54), keep_aspect=True)

    if portal_img is not None:
        if unlocked:
            glow = _make_radial_glow(44, (80, 235, 220), peak_alpha=68)
            surface.blit(glow, (rect.centerx - 44, rect.centery - 38))
        surface.blit(portal_img, (rect.centerx - portal_img.get_width() // 2, rect.top - 12))
        # Clean compact label pill neatly below archway
        badge_txt = label if unlocked else "LOCKED"
        txt_col = (18, 24, 32) if unlocked else (186, 188, 204)
        txt = font.render(badge_txt, True, txt_col)
        bw = max(84, txt.get_width() + 18)
        bh = max(20, txt.get_height() + 4)
        pill = pygame.Rect(rect.centerx - bw // 2, rect.bottom - 10, bw, bh)
        if unlocked:
            pulse = int(math.sin(time_sec * 6.0) * 18)
            pygame.draw.rect(surface, (74, _clamp(212 + pulse), 154), pill, border_radius=8)
            pygame.draw.rect(surface, WHITE, pill, 1, border_radius=8)
        else:
            pygame.draw.rect(surface, (36, 36, 48), pill, border_radius=8)
            pygame.draw.rect(surface, (112, 108, 132), pill, 1, border_radius=8)
        surface.blit(txt, txt.get_rect(center=pill.center))
        return

    if unlocked:
        pulse = int(math.sin(time_sec * 6.0) * 20)
        col = (70, _clamp(200 + pulse), 130)
        pygame.draw.rect(surface, col, rect, border_radius=8)
        pygame.draw.rect(surface, WHITE, rect, 2, border_radius=8)
        txt = font.render(label, True, BLACK)
    else:
        pygame.draw.rect(surface, (62, 54, 66), rect, border_radius=8)
        pygame.draw.rect(surface, (116, 102, 126), rect, 2, border_radius=8)
        txt = font.render("LOCKED", True, GRAY)
    surface.blit(txt, txt.get_rect(center=rect.center))


def draw_vending_machine(surface, rect, time_sec):
    """Draw a glowing retro dungeon vending machine."""
    pygame.draw.rect(surface, (42, 114, 138), rect, border_radius=8)
    pygame.draw.rect(surface, CYAN, rect, 2, border_radius=8)
    # Glass display window
    glass = pygame.Rect(rect.x + 8, rect.y + 8, rect.w - 16, rect.h // 2)
    pygame.draw.rect(surface, (24, 48, 66), glass, border_radius=4)
    # Mini colorful potion icons inside
    cols = [RED, BLUE, GOLD, GREEN]
    for i, col in enumerate(cols):
        ix = glass.x + 8 + i * 12
        if ix + 8 < glass.right:
            pygame.draw.circle(surface, col, (ix + 4, glass.centery), 4)
    # Dispenser slot
    slot = pygame.Rect(rect.x + 10, rect.bottom - 20, rect.w - 20, 12)
    pygame.draw.rect(surface, (18, 22, 30), slot, border_radius=3)
    # Blinking LED
    led_col = GREEN if int(time_sec * 3) % 2 == 0 else GOLD
    pygame.draw.circle(surface, led_col, (rect.right - 10, rect.y + 10), 3)


def draw_merchant_npc(surface, cx, cy, time_sec):
    """Draw a hooded Mysterious Merchant beside a lantern-lit table."""
    bob = int(math.sin(time_sec * 3.0) * 2)
    # Table with glowing relics
    table = pygame.Rect(cx - 44, cy + 12, 88, 22)
    pygame.draw.rect(surface, (98, 64, 38), table, border_radius=5)
    pygame.draw.rect(surface, GOLD, table, 2, border_radius=5)
    pygame.draw.circle(surface, RED, (cx - 22, cy + 22), 5)
    pygame.draw.circle(surface, PURPLE, (cx, cy + 22), 5)
    pygame.draw.circle(surface, GOLD, (cx + 22, cy + 22), 5)

    # Hooded cloak
    pygame.draw.polygon(surface, (66, 38, 86), [
        (cx - 22, cy + 14), (cx + 22, cy + 14), (cx + 15, cy - 22 + bob), (cx - 15, cy - 22 + bob)
    ])
    pygame.draw.circle(surface, (42, 24, 58), (cx, cy - 22 + bob), 14)
    # Glowing mysterious eyes under hood
    pygame.draw.circle(surface, GOLD, (cx - 5, cy - 22 + bob), 2)
    pygame.draw.circle(surface, GOLD, (cx + 5, cy - 22 + bob), 2)


def draw_healing_fountain(surface, cx, cy, used, time_sec):
    """Draw a safe Rest Room healing fountain/campfire."""
    pygame.draw.circle(surface, (96, 108, 126), (cx, cy), 34)
    water_col = (56, 78, 92) if used else (62, 206, 224)
    pygame.draw.circle(surface, water_col, (cx, cy), 26)
    if not used:
        ripple = int(8 + (time_sec * 18) % 16)
        pygame.draw.circle(surface, WHITE, (cx, cy), ripple, 2)
        pygame.draw.circle(surface, (180, 250, 255), (cx, cy), 8)


def draw_treasure_chest(surface, cx, cy, opened, hit_flash, time_sec):
    """Draw a smashable pixel-art golden dungeon treasure chest."""
    cx, cy = int(cx), int(cy)
    tile_name = "chest_open" if opened else "chest"
    img = get_dungeon_tile(tile_name, (48, 44), keep_aspect=True)
    if img is not None:
        bob = 0 if opened else int(math.sin(time_sec * 4.5 + cx) * 1.5)
        if not opened:
            aura = pygame.Surface((56, 40), pygame.SRCALPHA)
            pygame.draw.ellipse(aura, (255, 210, 80, 48), (0, 0, 56, 40))
            surface.blit(aura, (cx - 28, cy - 16 + bob))
        draw_img = img
        if hit_flash > 0:
            draw_img = img.copy()
            draw_img.fill((95, 75, 45, 0), special_flags=pygame.BLEND_RGB_ADD)
        surface.blit(draw_img, (cx - draw_img.get_width() // 2, cy - draw_img.get_height() // 2 + bob))
        return

    wood = (235, 195, 120) if hit_flash > 0 else (146, 92, 42)
    trim = WHITE if hit_flash > 0 else GOLD
    rect = pygame.Rect(cx - 20, cy - 14, 40, 28)
    if opened:
        pygame.draw.rect(surface, (82, 52, 26), (cx - 20, cy - 4, 40, 18), border_radius=4)
        pygame.draw.rect(surface, (168, 134, 58), (cx - 20, cy - 4, 40, 18), 2, border_radius=4)
        return
    bob = int(math.sin(time_sec * 4.5 + cx) * 1.5)
    r = rect.move(0, bob)
    pygame.draw.rect(surface, wood, r, border_radius=6)
    pygame.draw.rect(surface, trim, r, 2, border_radius=6)
    pygame.draw.line(surface, trim, (r.left + 2, r.centery - 2), (r.right - 2, r.centery - 2), 2)
    pygame.draw.rect(surface, trim, (cx - 4, r.centery - 5, 8, 9), border_radius=2)


def draw_explosive_barrel(surface, cx, cy, fuse_timer, time_sec):
    """Draw a volatile red powder barrel that flashes rapidly when its fuse is lit."""
    cx, cy = int(cx), int(cy)
    lit = fuse_timer > 0
    flash = lit and (int(time_sec * 24) % 2 == 0)
    if lit:
        # Expanding danger ring
        warn_r = 112
        ring = pygame.Surface((warn_r * 2 + 4, warn_r * 2 + 4), pygame.SRCALPHA)
        pygame.draw.circle(ring, (255, 70, 50, 48), (warn_r + 2, warn_r + 2), warn_r)
        pygame.draw.circle(ring, (255, 120, 60, 185), (warn_r + 2, warn_r + 2), warn_r, 2)
        surface.blit(ring, (cx - warn_r - 2, cy - warn_r - 2))

    shake = random.randint(-2, 2) if lit else 0
    bx, by = cx + shake, cy
    body = pygame.Rect(bx - 16, by - 19, 32, 38)
    col = (255, 235, 190) if flash else (196, 46, 52)
    pygame.draw.rect(surface, col, body, border_radius=7)
    pygame.draw.rect(surface, GOLD if lit else (72, 24, 28), body, 2, border_radius=7)
    # Iron hoops + hazard diamond
    pygame.draw.line(surface, (58, 62, 74), (body.left + 2, by - 9), (body.right - 2, by - 9), 3)
    pygame.draw.line(surface, (58, 62, 74), (body.left + 2, by + 9), (body.right - 2, by + 9), 3)
    pts = [(bx, by - 6), (bx + 6, by), (bx, by + 6), (bx - 6, by)]
    pygame.draw.polygon(surface, GOLD, pts)
    # Sparking top fuse
    spark_r = 5 if flash else 3
    pygame.draw.circle(surface, ORANGE, (bx, body.top - 3), spark_r)


def draw_aim_reticle(surface, player, target, is_ranged, time_sec):
    """Draw a clean, minimal 4-corner lock-on marker around the targeted enemy/prop."""
    col = P1_COLOR if player.player_index == 0 else P2_COLOR
    tx, ty = int(target.x), int(target.y)
    tr = getattr(target, "radius", 18) + (5 if player.player_index == 0 else 2)
    r = tr + int(math.sin(time_sec * 8.0 + player.player_index) * 1.5)

    blen = max(5, min(10, r // 2))
    corners = [
        ((tx - r, ty - r + blen), (tx - r, ty - r), (tx - r + blen, ty - r)),
        ((tx + r - blen, ty - r), (tx + r, ty - r), (tx + r, ty - r + blen)),
        ((tx - r, ty + r - blen), (tx - r, ty + r), (tx - r + blen, ty + r)),
        ((tx + r - blen, ty + r), (tx + r, ty + r), (tx + r, ty + r - blen)),
    ]
    for pts in corners:
        pygame.draw.lines(surface, col, False, pts, 2)


def draw_speed_pad(surface, rect, time_sec):
    """Draw an animated neon turbo chevron pad on the dungeon floor."""
    pygame.draw.rect(surface, (28, 52, 68), rect, border_radius=8)
    pygame.draw.rect(surface, CYAN, rect, 2, border_radius=8)
    shift = int((time_sec * 26) % 14) - 7
    cx, cy = rect.centerx + shift // 2, rect.centery
    for off in (-9, 3):
        pts = [(cx + off - 5, cy - 8), (cx + off + 4, cy), (cx + off - 5, cy + 8)]
        pygame.draw.lines(surface, GOLD if off > 0 else CYAN, False, pts, 3)


def draw_room_icon(surface, cx, cy, room_type, revealed, accent, time_sec, locked=False):
    """Draw clean graphical emblem icons for Floor Map room nodes (replaces giant text letters)."""
    cx, cy = int(cx), int(cy)
    bob = int(math.sin(time_sec * 3.5 + cx * 0.02) * 2)
    cy += bob

    if not revealed:
        pygame.draw.circle(surface, (42, 46, 66), (cx, cy), 24)
        pygame.draw.circle(surface, GOLD, (cx, cy), 24, 2)
        # Question rune curve + dot
        pygame.draw.arc(surface, GOLD, (cx - 8, cy - 13, 16, 14), -0.4, 3.3, 3)
        pygame.draw.line(surface, GOLD, (cx + 1, cy - 1), (cx + 1, cy + 4), 3)
        pygame.draw.circle(surface, GOLD, (cx + 1, cy + 10), 2)
        return

    # Subtle glowing backdrop disc
    disc = pygame.Surface((58, 58), pygame.SRCALPHA)
    pygame.draw.circle(disc, (*accent, 40), (29, 29), 26)
    surface.blit(disc, (cx - 29, cy - 29))

    if room_type == "MONSTER":
        # Crossed battle blades
        pygame.draw.line(surface, WHITE, (cx - 16, cy + 15), (cx + 16, cy - 15), 4)
        pygame.draw.line(surface, WHITE, (cx + 16, cy + 15), (cx - 16, cy - 15), 4)
        pygame.draw.line(surface, GOLD, (cx - 15, cy + 6), (cx - 6, cy + 15), 3)
        pygame.draw.line(surface, GOLD, (cx + 15, cy + 6), (cx + 6, cy + 15), 3)
    elif room_type == "PUZZLE":
        # Glowing rune diamond crystal
        pts = [(cx, cy - 20), (cx + 16, cy), (cx, cy + 20), (cx - 16, cy)]
        pygame.draw.polygon(surface, CYAN, pts)
        pygame.draw.polygon(surface, WHITE, pts, 2)
        pygame.draw.circle(surface, WHITE, (cx, cy), 4)
    elif room_type == "BOSS":
        # Horned boss crown / skull emblem
        crown = [
            (cx - 18, cy + 10), (cx - 20, cy - 10), (cx - 9, cy - 2),
            (cx, cy - 16), (cx + 9, cy - 2), (cx + 20, cy - 10), (cx + 18, cy + 10)
        ]
        col = GRAY if locked else PURPLE
        pygame.draw.polygon(surface, col, crown)
        pygame.draw.polygon(surface, GOLD if not locked else GRAY, crown, 2)
        pygame.draw.circle(surface, RED if not locked else DARK_GRAY, (cx - 6, cy + 3), 3)
        pygame.draw.circle(surface, RED if not locked else DARK_GRAY, (cx + 6, cy + 3), 3)
    elif room_type == "REST":
        # Healing emerald cross + aura
        pygame.draw.rect(surface, GREEN, (cx - 5, cy - 16, 10, 32), border_radius=3)
        pygame.draw.rect(surface, GREEN, (cx - 16, cy - 5, 32, 10), border_radius=3)
    elif room_type == "MERCHANT":
        # Golden relic coin sack / gem
        pygame.draw.circle(surface, ORANGE, (cx, cy + 3), 15)
        pygame.draw.polygon(surface, GOLD, [(cx - 7, cy - 14), (cx + 7, cy - 14), (cx + 4, cy - 7), (cx - 4, cy - 7)])
        pygame.draw.circle(surface, WHITE, (cx - 4, cy), 3)
    elif room_type == "VENDING":
        # Mini glowing potion machine
        pygame.draw.rect(surface, (48, 148, 172), (cx - 13, cy - 17, 26, 34), border_radius=5)
        pygame.draw.rect(surface, CYAN, (cx - 13, cy - 17, 26, 34), 2, border_radius=5)
        pygame.draw.circle(surface, RED, (cx - 4, cy - 5), 3)
        pygame.draw.circle(surface, GOLD, (cx + 4, cy - 5), 3)
    elif room_type == "MAZE":
        # Golden dungeon key icon
        pygame.draw.circle(surface, GOLD, (cx - 7, cy - 5), 8, 3)
        pygame.draw.line(surface, GOLD, (cx, cy), (cx + 15, cy + 12), 4)
        pygame.draw.line(surface, GOLD, (cx + 9, cy + 7), (cx + 5, cy + 12), 3)
        pygame.draw.line(surface, GOLD, (cx + 14, cy + 11), (cx + 10, cy + 16), 3)
    elif room_type == "TREASURE":
        # Golden treasure chest icon
        r = pygame.Rect(cx - 16, cy - 11, 32, 22)
        pygame.draw.rect(surface, (168, 106, 46), r, border_radius=5)
        pygame.draw.rect(surface, GOLD, r, 2, border_radius=5)
        pygame.draw.line(surface, GOLD, (r.left, cy - 1), (r.right, cy - 1), 2)
        pygame.draw.rect(surface, WHITE, (cx - 3, cy - 4, 6, 7), border_radius=2)
    elif room_type == "SHRINE":
        # Glowing arcane star shrine icon
        pts = [(cx, cy - 18), (cx + 6, cy - 6), (cx + 18, cy), (cx + 6, cy + 6),
               (cx, cy + 18), (cx - 6, cy + 6), (cx - 18, cy), (cx - 6, cy - 6)]
        pygame.draw.polygon(surface, PURPLE, pts)
        pygame.draw.polygon(surface, WHITE, pts, 2)
    elif room_type == "MINIGAME":
        # Retro arcade gamepad / star-controller emblem!
        pad = pygame.Rect(cx - 18, cy - 11, 36, 22)
        pygame.draw.rect(surface, (214, 88, 182), pad, border_radius=8)
        pygame.draw.rect(surface, WHITE, pad, 2, border_radius=8)
        # D-pad cross on left
        pygame.draw.line(surface, WHITE, (cx - 12, cy), (cx - 4, cy), 3)
        pygame.draw.line(surface, WHITE, (cx - 8, cy - 4), (cx - 8, cy + 4), 3)
        # Action buttons on right
        pygame.draw.circle(surface, GOLD, (cx + 6, cy + 2), 3)
        pygame.draw.circle(surface, CYAN, (cx + 11, cy - 3), 3)


def draw_golden_key(surface, cx, cy, time_sec, key_color="gold"):
    """Draw a bobbing, glowing pixel-art Key pickup inside Maze & Gate rooms."""
    cx = int(cx)
    cy = int(cy + math.sin(time_sec * 5.2 + cx * 0.05) * 4)

    aura_cols = {
        "gold": (255, 215, 80),
        "blue": (80, 180, 255),
        "red": (255, 95, 105),
        "green": (90, 235, 145),
        "purple": (195, 120, 255),
    }
    ac = aura_cols.get(key_color, (255, 215, 80))
    aura = pygame.Surface((48, 48), pygame.SRCALPHA)
    pygame.draw.circle(aura, (*ac, 62), (24, 24), 20)
    surface.blit(aura, (cx - 24, cy - 24))

    tile_map = {
        "gold": "gold_key",
        "blue": "key_blue",
        "red": "key_red",
        "green": "key_green",
        "purple": "key_purple",
    }
    img = get_dungeon_tile(tile_map.get(key_color, "gold_key"), (38, 38), keep_aspect=True)
    if img is not None:
        surface.blit(img, (cx - img.get_width() // 2, cy - img.get_height() // 2))
        return

    pygame.draw.circle(surface, (196, 138, 28), (cx - 8, cy), 8)
    pygame.draw.circle(surface, ac, (cx - 8, cy), 8, 3)
    pygame.draw.circle(surface, (28, 32, 46), (cx - 8, cy), 3)
    pygame.draw.line(surface, ac, (cx - 1, cy), (cx + 15, cy), 4)
    pygame.draw.line(surface, ac, (cx + 8, cy), (cx + 8, cy + 7), 3)
    pygame.draw.line(surface, ac, (cx + 14, cy), (cx + 14, cy + 7), 3)
    pygame.draw.circle(surface, WHITE, (cx - 10, cy - 3), 2)


def draw_maze_wall(surface, rect, level):
    """Draw a pixel-art 3D stone brick wall block matching the current floor's biome."""
    _, _, wall_base, wall_hi, accent, _ = _BIOME_PALETTES.get(level, _BIOME_PALETTES[1])
    sh = pygame.Surface((rect.w + 6, rect.h + 6), pygame.SRCALPHA)
    pygame.draw.rect(sh, (0, 0, 0, 92), sh.get_rect(), border_radius=5)
    surface.blit(sh, (rect.x + 2, rect.y + 3))

    wall_tile = get_dungeon_tile("wall", (36, 36), keep_aspect=False)
    if wall_tile is not None:
        prev_clip = surface.get_clip()
        surface.set_clip(rect)
        for wy in range(rect.top, rect.bottom, 36):
            for wx in range(rect.left, rect.right, 36):
                surface.blit(wall_tile, (wx, wy))
        surface.set_clip(prev_clip)
        pygame.draw.rect(surface, (_clamp(accent[0] * 0.78), _clamp(accent[1] * 0.78), _clamp(accent[2] * 0.78)),
                         rect, 2, border_radius=4)
        return

    pygame.draw.rect(surface, wall_base, rect, border_radius=4)
    top_cap = pygame.Rect(rect.x + 2, rect.y + 2, max(2, rect.w - 4), max(2, rect.h - 5))
    pygame.draw.rect(surface, wall_hi, top_cap, border_radius=3)
    pygame.draw.rect(surface, (_clamp(accent[0] * 0.7), _clamp(accent[1] * 0.7), _clamp(accent[2] * 0.7)),
                     rect, 1, border_radius=4)


def draw_shrine_altar(surface, cx, cy, used, time_sec):
    """Draw a mystical pixel-art Fortune Shrine pedestal for random Mystery blessings."""
    cx, cy = int(cx), int(cy)
    rune_img = get_dungeon_tile("rune_purple", (74, 74), keep_aspect=True)
    ped_img = get_dungeon_tile("crystal_pedestal", (56, 56), keep_aspect=True)
    if ped_img is not None:
        if rune_img is not None:
            r_draw = rune_img.copy()
            if used:
                r_draw.fill((110, 110, 125, 160), special_flags=pygame.BLEND_RGBA_MULT)
            surface.blit(r_draw, (cx - r_draw.get_width() // 2, cy - r_draw.get_height() // 2 + 12))
        bob = int(math.sin(time_sec * 4.2) * 3) if not used else 0
        if not used:
            glow = _make_radial_glow(38, (188, 124, 255), peak_alpha=68)
            surface.blit(glow, (cx - 38, cy - 38 + bob))
        p_draw = ped_img.copy() if used else ped_img
        if used:
            p_draw.fill((120, 120, 130, 220), special_flags=pygame.BLEND_RGBA_MULT)
        surface.blit(p_draw, (cx - p_draw.get_width() // 2, cy - p_draw.get_height() // 2 - 4 + bob))
        return

    pygame.draw.circle(surface, (62, 58, 86), (cx, cy + 8), 30)
    pygame.draw.circle(surface, PURPLE if not used else GRAY, (cx, cy + 8), 30, 2)
    bob = int(math.sin(time_sec * 4.2) * 4) if not used else 0
    gem_col = (188, 128, 255) if not used else (82, 84, 98)
    pts = [(cx, cy - 24 + bob), (cx + 15, cy - 4 + bob), (cx, cy + 14 + bob), (cx - 15, cy - 4 + bob)]
    if not used:
        glow = pygame.Surface((76, 76), pygame.SRCALPHA)
        pygame.draw.circle(glow, (186, 120, 255, 58), (38, 38), 34)
        surface.blit(glow, (cx - 38, cy - 40 + bob))
    pygame.draw.polygon(surface, gem_col, pts)
    pygame.draw.polygon(surface, WHITE if not used else GRAY, pts, 2)


_NEW_BOSS_FRAMES={}
def draw_new_boss_sprite(surface,boss,time_sec):
    if boss.level not in _NEW_BOSS_FRAMES:
        sheet=_load_sheet_image(f"boss_{boss.level}_sheet")
        if sheet is None:
            draw_boss_figure(surface,boss,time_sec); return
        w,h=sheet.get_size(); fw=w//8
        _NEW_BOSS_FRAMES[boss.level]=[pygame.transform.smoothscale(sheet.subsurface((i*fw,0,fw,h)),(112,112)) for i in range(8)]
    frames=_NEW_BOSS_FRAMES[boss.level]
    if boss.slam_target is not None:
        pygame.draw.circle(surface,RED,tuple(map(int,boss.slam_target)),120,4)
        pygame.draw.circle(surface,GOLD,tuple(map(int,boss.slam_target)),max(10,int(120*(1-boss.slam_timer/.95))),2)
    i=7 if boss.hurt_flash>0 else 6 if boss.slam_target is not None else 4 if boss.windup>0 else 5 if boss.attack_anim>0 else 2+int(time_sec*7)%2
    img=frames[i]
    if boss.facing[0]<0: img=pygame.transform.flip(img,True,False)
    surface.blit(img,img.get_rect(midbottom=(int(boss.x),int(boss.y+boss.radius+6))))
