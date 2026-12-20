"""
main.py
Entry point and game controller for Dungeon of Secrets (Pygame).
Run with: python main.py
"""

import json
import math
import os
import random
import sys
import pygame

from settings import (
    SCREEN_W, SCREEN_H, FPS, GAME_TITLE, TOP_HUD_H, BOTTOM_BAR_H, ARENA_RECT,
    BLACK, WHITE, GRAY, DARK_GRAY, PANEL_BG, PANEL_BORDER,
    GOLD, RED, GREEN, BLUE, CYAN, PURPLE, ORANGE, P1_COLOR, P2_COLOR,
    CLASS_ORDER, CLASS_CONFIGS, LEVEL_CONFIGS, ROOM_LABELS, ROOM_COLORS,
    VENDING_ITEMS, MERCHANT_ITEMS,
)
from audio import SoundManager
from sprites import (
    draw_dungeon_background, draw_menu_backdrop, draw_character_figure,
    draw_boss_figure, draw_room_icon, draw_aim_reticle,
)
from entities import Player, FloatingText, Particle, DroppedItem
from enemies import Boss
from rooms import DungeonFloor, Room, ALL_PUZZLE_VARIANTS, ALL_MINIGAME_VARIANTS


def _enable_windows_hidpi():
    """Disable blurry Windows DPI bitmap stretching so Pygame renders 1:1 physical pixels."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # Per-Monitor DPI Aware v2
    except Exception:
        try:
            import ctypes
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def _disable_windows_ime():
    """Disable Windows Chinese IME composition on the game window so Shift/WASD never get swallowed by IME!"""
    try:
        pygame.key.stop_text_input()
    except Exception:
        pass
    if sys.platform != "win32":
        return
    try:
        import ctypes
        wm = pygame.display.get_wm_info()
        hwnd = wm.get("window")
        if hwnd:
            imm32 = ctypes.windll.imm32
            imm32.ImmAssociateContext.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
            imm32.ImmAssociateContext.restype = ctypes.c_void_p
            imm32.ImmAssociateContext(hwnd, None)
    except Exception:
        pass


def _get_usable_desktop_size():
    """Return physical usable desktop (width, height) excluding the Windows taskbar."""
    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes
            rect = wintypes.RECT()
            if ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(rect), 0):
                w = rect.right - rect.left
                h = rect.bottom - rect.top
                if w >= 640 and h >= 420:
                    return w, h
        except Exception:
            pass
    try:
        sizes = pygame.display.get_desktop_sizes()
        if sizes:
            return sizes[0][0], sizes[0][1] - 48
    except AttributeError:
        pass
    info = pygame.display.Info()
    if info.current_w > 0 and info.current_h > 0:
        return info.current_w, info.current_h - 48
    return 1280, 672


def _load_ui_font(size, bold=False):
    """Load crisp high-legibility Segoe UI Bold/Semibold on Windows with cross-platform fallback."""
    if sys.platform == "win32":
        win_fonts = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
        candidates = ["segoeuib.ttf", "seguisb.ttf"] if bold else ["seguisb.ttf", "segoeui.ttf"]
        for fname in candidates:
            fpath = os.path.join(win_fonts, fname)
            if os.path.exists(fpath):
                try:
                    return pygame.font.Font(fpath, size)
                except Exception:
                    pass
    return pygame.font.SysFont("verdana,tahoma,dejavusans,arial", size, bold=bold)


class HiDPITextSurface(pygame.Surface):
    """Logical-sized text surface carrying a native-resolution glyph surface for sharp HiDPI output."""

    def __init__(self, logical_size, lo_surf, hi_surf):
        super().__init__(logical_size, pygame.SRCALPHA)
        self.blit(lo_surf, (0, 0))
        self.lo_surf = lo_surf
        self.hi_surf = hi_surf


class HiDPIFont:
    """Font wrapper that keeps 1200x760 layout metrics while rasterizing glyphs at native window pixels."""

    def __init__(self, base_size, bold=False):
        self.base_size = base_size
        self.bold = bold
        self.base_font = _load_ui_font(base_size, bold=bold)
        self._scale = 1.0
        self._scaled_px = base_size
        self._hi_font = self.base_font
        self._cache = {}

    def set_scale(self, scale):
        px = max(10, int(round(self.base_size * scale)))
        if px != self._scaled_px:
            self._scale = scale
            self._scaled_px = px
            self._hi_font = _load_ui_font(px, bold=self.bold)
            self._cache.clear()

    def size(self, text):
        return self.base_font.size(text)

    def render(self, text, antialias, color):
        key = (text, tuple(color))
        cached = self._cache.get(key)
        if cached is not None:
            return cached
        if len(self._cache) > 512:
            self._cache.clear()
        lo_surf = self.base_font.render(text, True, color)
        hi_surf = self._hi_font.render(text, True, color) if self._scaled_px != self.base_size else lo_surf
        lw = max(1, lo_surf.get_width())
        lh = max(1, lo_surf.get_height())
        surf = HiDPITextSurface((lw, lh), lo_surf, hi_surf)
        self._cache[key] = surf
        return surf


class HiDPICanvas(pygame.Surface):
    """Virtual 1200x760 canvas that routes UI/HUD text to a native-resolution pixel layer."""

    def __init__(self, size):
        super().__init__(size, pygame.SRCALPHA)
        self.hi_text_layer = None
        self.scale = 1.0
        self.world_layer = False

    def configure_hi_layer(self, viewport_size, scale):
        self.scale = scale
        if self.hi_text_layer is None or self.hi_text_layer.get_size() != viewport_size:
            self.hi_text_layer = pygame.Surface(viewport_size, pygame.SRCALPHA)
        else:
            self.hi_text_layer.fill((0, 0, 0, 0))

    def blit(self, source, dest, area=None, special_flags=0):
        if (
            isinstance(source, HiDPITextSurface)
            and not self.world_layer
            and self.hi_text_layer is not None
            and area is None
            and special_flags == 0
        ):
            s = self.scale
            hi = source.hi_surf
            hw, hh = hi.get_size()
            lw, lh = source.get_size()
            if isinstance(dest, pygame.Rect):
                hx = int(round((dest.x + dest.w * 0.5) * s - hw * 0.5))
                hy = int(round((dest.y + dest.h * 0.5) * s - hh * 0.5))
            else:
                hx = int(round(dest[0] * s))
                hy = int(round((dest[1] + lh * 0.5) * s - hh * 0.5))
            self.hi_text_layer.blit(hi, (hx, hy))
            return pygame.Rect(dest[0], dest[1], lw, lh)
        return super().blit(source, dest, area, special_flags)


SAVE_FILE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "savegame_creator.json")


class Game:
    def __init__(self):
        os.environ.setdefault("SDL_VIDEO_CENTERED", "1")
        _enable_windows_hidpi()
        pygame.mixer.pre_init(44100, -16, 2, 512)
        pygame.init()

        # Auto-fit initial physical window to usable desktop area (excluding taskbar & title bar)
        work_w, work_h = _get_usable_desktop_size()
        avail_w = max(640, work_w - 40)
        avail_h = max(420, work_h - 80)
        init_scale = min(1.3, avail_w / SCREEN_W, avail_h / SCREEN_H)
        self.windowed_size = (max(640, int(SCREEN_W * init_scale)), max(420, int(SCREEN_H * init_scale)))
        self.fullscreen = False
        self.window = pygame.display.set_mode(self.windowed_size, pygame.RESIZABLE)
        pygame.display.set_caption(GAME_TITLE)
        _disable_windows_ime()

        # Virtual 1200x760 canvas + native-resolution HiDPI font engine
        self.screen = HiDPICanvas((SCREEN_W, SCREEN_H))
        self.shop_canvas = HiDPICanvas((SCREEN_W, SCREEN_H))
        self.viewport_rect = pygame.Rect(0, 0, self.windowed_size[0], self.windowed_size[1])
        self.clock = pygame.time.Clock()

        # Crisp HiDPI fonts (rasterized at exact physical window resolution!)
        self.font_xl = HiDPIFont(44, bold=True)
        self.font_lg = HiDPIFont(25, bold=True)
        self.font_md = HiDPIFont(19, bold=True)
        self.font_sm = HiDPIFont(16, bold=False)
        self.font_xs = HiDPIFont(14, bold=False)
        self._all_fonts = [self.font_xl, self.font_lg, self.font_md, self.font_sm, self.font_xs]
        self._update_viewport()

        self.sound = SoundManager()
        self.time_sec = 0.0
        self.running = True

        # State machine: TITLE, CHAR_SELECT, FLOOR_MAP, IN_ROOM, VICTORY, GAME_OVER
        self.state = "TITLE"

        # Character selection state
        self.p1_sel_idx = 0
        self.p2_sel_idx = 1
        self.p1_locked = False
        self.p2_locked = False
        self.select_msg = ""
        self.select_msg_timer = 0.0

        # Active run state
        self.creator_mode = False
        self.creator_god = False
        self.creator_index = 0
        self.players = []
        self.current_level = 1
        self.floor = None
        self.map_cursor = 0
        self.current_room = None

        # Combat & room transient lists
        self.projectiles = []
        self.area_effects = []
        self.particles = []
        self.floating_texts = []

        # Simultaneous 2-Player Shop overlay state (both P1 & P2 shop together!)
        self.shop_mode = None  # None, "VENDING", "MERCHANT"
        self.shop_cursors = [0, 0]  # [P1 cursor, P2 cursor]
        self.shop_feedbacks = ["", ""]
        self.shop_feedback_timers = [0.0, 0.0]

        # Stats & arcade juice state (Combo, Crits, Screen Shake)
        self.enemies_defeated = 0
        self.rooms_cleared_total = 0
        self.combo_count = 0
        self.combo_timer = 0.0
        self.shake_timer = 0.0
        self.shake_mag = 0.0
        self.show_title_controls = False
        self.show_settings_modal = False
        self.settings_cursor = 0
        self.used_puzzles = set()

        # World Seed & Save/Continue state (merged from copy!)
        self.world_seed = random.randint(100000, 999999)
        self.custom_seed_mode = False
        self.seed_input_str = ""
        self.title_cursor = 0
        self.has_saved_run = False
        self.saved_run_summary = ""
        self.save_toast_msg = ""
        self.save_toast_timer = 0.0

        # Live Title Screen diorama props
        self._title_dragon = Boss(SCREEN_W // 2, 296, 5)
        self._title_dragon.phase = 2
        self._title_embers = [
            [random.uniform(70, SCREEN_W - 70), random.uniform(70, SCREEN_H - 70),
             random.uniform(18, 48), random.choice([GOLD, ORANGE, CYAN, PURPLE])]
            for _ in range(34)
        ]

        # UI clickable rects cached each frame for mouse support
        self.ui_rects = {}

        self._refresh_save_meta(apply_audio=True)
        self.title_cursor = 0 if self.has_saved_run else 1
        self.sound.play_bgm("dungeon")

    # ------------------------------------------------------------------
    # Run Initialization & Transitions
    # ------------------------------------------------------------------
    def add_shake(self, magnitude=6.0, duration=0.18):
        self.shake_mag = max(self.shake_mag, magnitude)
        self.shake_timer = max(self.shake_timer, duration)

    def _register_player_hit(self, enemy, base_damage, src_x, src_y, room, attacker=None):
        """Apply combo tracking, critical hit bonus, knockback, and MVP damage/kill credit!"""
        self.combo_count += 1
        self.combo_timer = 3.8
        crit_chance = min(0.45, 0.14 + self.combo_count * 0.02)
        is_crit = random.random() < crit_chance
        dmg = int(round(base_damage * (1.55 if is_crit else 1.0)))

        was_alive = enemy.alive
        hp_before = max(0.0, float(enemy.hp))
        enemy.take_damage(dmg, self.sound, self.floating_texts, self.particles, room.drops, is_crit=is_crit)
        dealt = int(round(max(0.0, hp_before - max(0.0, float(enemy.hp)))))
        if attacker is not None:
            attacker.mvp_damage += dealt
        enemy.apply_knockback(src_x, src_y, 260.0 if is_crit else 155.0)
        if is_crit:
            self.add_shake(4.5, 0.12)
        if was_alive and not enemy.alive:
            self.enemies_defeated += 1
            if attacker is not None:
                attacker.mvp_kills += (3 if enemy.is_boss else 1)
            self.add_shake(5.0, 0.14)

    def start_new_run(self):
        if self.custom_seed_mode and self.seed_input_str.strip():
            try:
                self.world_seed = int(self.seed_input_str.strip())
            except ValueError:
                self.world_seed = abs(hash(self.seed_input_str.strip())) % 900000 + 100000
        else:
            self.world_seed = random.randint(100000, 999999)

        c1 = CLASS_ORDER[self.p1_sel_idx]
        c2 = CLASS_ORDER[self.p2_sel_idx]
        ax, ay, aw, ah = ARENA_RECT
        self.players = [
            Player(0, c1, ax + aw * 0.35, ay + ah * 0.72),
            Player(1, c2, ax + aw * 0.65, ay + ah * 0.72),
        ]
        self.current_level = 1
        self.enemies_defeated = 0
        self.rooms_cleared_total = 0
        self.used_puzzles = set()
        self.load_level(1)

    def load_level(self, level):
        self.current_level = level
        self._level_start_puzzles = list(self.used_puzzles)
        self.floor = DungeonFloor(level, used_puzzles=self.used_puzzles, world_seed=self.world_seed)
        self.map_cursor = 0
        self.current_room = None
        self.shop_mode = None
        self.show_settings_modal = False
        self.state = "FLOOR_MAP"
        self.sound.play_bgm("dungeon")
        # Dead teammates stay downed across floors until revived with a Crystal or Vending Machine!
        self.save_run_state(show_toast=False)

    # ------------------------------------------------------------------
    # Save / Load / Settings Persistence (savegame.json)
    # ------------------------------------------------------------------
    def _refresh_save_meta(self, apply_audio=False):
        self.has_saved_run = False
        self.saved_run_summary = ""
        if not os.path.exists(SAVE_FILE_PATH):
            return
        try:
            with open(SAVE_FILE_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            if apply_audio:
                if "bgm_volume" in data:
                    self.sound.set_bgm_volume(float(data["bgm_volume"]))
                if "sfx_volume" in data:
                    self.sound.set_sfx_volume(float(data["sfx_volume"]))
                if data.get("bgm_muted"):
                    self.sound.bgm_muted = True
                if data.get("sfx_muted"):
                    self.sound.sfx_muted = True
                self.sound.apply_volumes()
            if data.get("run_active") and isinstance(data.get("players"), list) and len(data["players"]) == 2:
                lvl = int(data.get("current_level", 1))
                p1_c = data["players"][0].get("class_name", "Knight")
                p2_c = data["players"][1].get("class_name", "Mage")
                self.has_saved_run = True
                self.saved_run_summary = f"FL {lvl} • {p1_c} & {p2_c}"
        except (OSError, ValueError, KeyError, TypeError):
            self.has_saved_run = False

    def save_audio_prefs(self):
        data = {}
        if os.path.exists(SAVE_FILE_PATH):
            try:
                with open(SAVE_FILE_PATH, "r", encoding="utf-8") as f:
                    data = json.load(f)
            except (OSError, ValueError):
                data = {}
        data["bgm_volume"] = round(self.sound.bgm_volume, 2)
        data["sfx_volume"] = round(self.sound.sfx_volume, 2)
        data["bgm_muted"] = bool(self.sound.bgm_muted)
        data["sfx_muted"] = bool(self.sound.sfx_muted)
        try:
            with open(SAVE_FILE_PATH, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
        except OSError:
            pass

    def clear_saved_run(self):
        data = {
            "run_active": False,
            "bgm_volume": round(self.sound.bgm_volume, 2),
            "sfx_volume": round(self.sound.sfx_volume, 2),
            "bgm_muted": bool(self.sound.bgm_muted),
            "sfx_muted": bool(self.sound.sfx_muted),
        }
        try:
            with open(SAVE_FILE_PATH, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
        except OSError:
            pass
        self._refresh_save_meta(apply_audio=False)

    def save_run_state(self, show_toast=True):
        if not self.players or not self.floor:
            self.save_audio_prefs()
            return False
        rooms_data = []
        for r in self.floor.rooms:
            rooms_data.append({
                "room_type": r.room_type,
                "revealed": bool(r.revealed),
                "visited": bool(r.visited),
                "cleared": bool(r.cleared),
                "fountain_used": bool(r.fountain_used),
                "shrine_used": bool(r.shrine_used),
            })
        players_data = []
        for p in self.players:
            players_data.append({
                "class_name": p.class_name,
                "hp": round(float(p.hp), 1),
                "max_hp": int(p.max_hp),
                "mp": round(float(p.mp), 1),
                "max_mp": int(p.max_mp),
                "atk": int(p.atk),
                "defense": int(p.defense),
                "speed": int(p.speed),
                "coins": int(p.coins),
                "hp_potions": int(p.hp_potions),
                "mp_potions": int(p.mp_potions),
                "revive_crystals": int(p.revive_crystals),
                "downed": bool(p.downed),
                "mvp_damage": int(p.mvp_damage),
                "mvp_kills": int(p.mvp_kills),
                "mvp_revives": int(p.mvp_revives),
                "mvp_puzzles": int(p.mvp_puzzles),
                "mvp_coins": int(p.mvp_coins),
                "shop_buys": {str(k): int(v) for k, v in p.shop_buys.items()},
            })
        payload = {
            "run_active": True,
            "current_level": int(self.current_level),
            "world_seed": int(self.world_seed),
            "enemies_defeated": int(self.enemies_defeated),
            "rooms_cleared_total": int(self.rooms_cleared_total),
            "level_start_puzzles": getattr(self, "_level_start_puzzles", []),
            "used_puzzles": list(self.used_puzzles),
            "rooms": rooms_data,
            "players": players_data,
            "bgm_volume": round(self.sound.bgm_volume, 2),
            "sfx_volume": round(self.sound.sfx_volume, 2),
            "bgm_muted": bool(self.sound.bgm_muted),
            "sfx_muted": bool(self.sound.sfx_muted),
        }
        try:
            with open(SAVE_FILE_PATH, "w", encoding="utf-8") as f:
                json.dump(payload, f, indent=2)
            self._refresh_save_meta(apply_audio=False)
            if show_toast:
                self.sound.play("menu_select")
                self.save_toast_msg = f"GAME SAVED!  (Floor {self.current_level} • Seed {self.world_seed})"
                self.save_toast_timer = 2.0
            return True
        except OSError:
            return False

    def load_run_state(self):
        if not os.path.exists(SAVE_FILE_PATH):
            return False
        try:
            with open(SAVE_FILE_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            if not data.get("run_active") or len(data.get("players", [])) != 2:
                return False

            self.world_seed = int(data.get("world_seed", random.randint(100000, 999999)))
            self.current_level = max(1, min(5, int(data.get("current_level", 1))))
            self.enemies_defeated = int(data.get("enemies_defeated", 0))
            self.rooms_cleared_total = int(data.get("rooms_cleared_total", 0))
            start_puz = list(data.get("level_start_puzzles", []))
            self._level_start_puzzles = start_puz
            self.used_puzzles = set(start_puz)

            ax, ay, aw, ah = ARENA_RECT
            self.players = []
            for idx, pdata in enumerate(data["players"]):
                cname = pdata.get("class_name", CLASS_ORDER[idx])
                if cname not in CLASS_CONFIGS:
                    cname = CLASS_ORDER[idx]
                pl = Player(idx, cname, ax + aw * (0.35 if idx == 0 else 0.65), ay + ah * 0.72)
                pl.max_hp = int(pdata.get("max_hp", pl.max_hp))
                pl.hp = max(0.0, min(float(pl.max_hp), float(pdata.get("hp", pl.hp))))
                pl.max_mp = int(pdata.get("max_mp", pl.max_mp))
                pl.mp = max(0.0, min(float(pl.max_mp), float(pdata.get("mp", pl.mp))))
                pl.atk = int(pdata.get("atk", pl.atk))
                pl.defense = int(pdata.get("defense", pl.defense))
                pl.speed = int(pdata.get("speed", pl.speed))
                pl.coins = int(pdata.get("coins", pl.coins))
                pl.hp_potions = int(pdata.get("hp_potions", pl.hp_potions))
                pl.mp_potions = int(pdata.get("mp_potions", pl.mp_potions))
                pl.revive_crystals = int(pdata.get("revive_crystals", pl.revive_crystals))
                pl.downed = bool(pdata.get("downed", False))
                pl.mvp_damage = int(pdata.get("mvp_damage", 0))
                pl.mvp_kills = int(pdata.get("mvp_kills", 0))
                pl.mvp_revives = int(pdata.get("mvp_revives", 0))
                pl.mvp_puzzles = int(pdata.get("mvp_puzzles", 0))
                pl.mvp_coins = int(pdata.get("mvp_coins", 0))
                raw_buys = pdata.get("shop_buys", {})
                if isinstance(raw_buys, dict):
                    pl.shop_buys = {str(k): int(v) for k, v in raw_buys.items()}
                if pl.downed and pl.hp <= 0:
                    pl.hp = 0.0
                elif not pl.downed and pl.hp <= 0:
                    pl.hp = 15.0
                self.players.append(pl)

            self.floor = DungeonFloor(self.current_level, used_puzzles=self.used_puzzles, world_seed=self.world_seed)
            self.used_puzzles.update(data.get("used_puzzles", []))

            saved_rooms = data.get("rooms", [])
            for r_obj, r_sav in zip(self.floor.rooms, saved_rooms):
                r_obj.revealed = bool(r_sav.get("revealed", r_obj.revealed))
                r_obj.visited = bool(r_sav.get("visited", r_obj.visited))
                r_obj.cleared = bool(r_sav.get("cleared", r_obj.cleared))
                r_obj.fountain_used = bool(r_sav.get("fountain_used", False))
                r_obj.shrine_used = bool(r_sav.get("shrine_used", False))
                if r_obj.cleared:
                    for en in r_obj.enemies:
                        en.alive = False
                        en.hp = 0
                    for mk in r_obj.maze_keys:
                        mk["collected"] = True
                    for gk in r_obj.gate_keys:
                        gk["collected"] = True

            self.map_cursor = 0
            self.current_room = None
            self.shop_mode = None
            self.show_settings_modal = False
            self.state = "FLOOR_MAP"
            self.sound.play("menu_select")
            self.sound.play_bgm("dungeon")
            self.save_toast_msg = f"LOADED FLOOR {self.current_level}  (Seed {self.world_seed})"
            self.save_toast_timer = 2.0
            return True
        except (OSError, ValueError, KeyError, TypeError):
            return False

    def _get_shop_item_cost(self, player, item):
        """Compute escalating item price based on dungeon floor & how many times this player bought it."""
        buys = player.shop_buys.get(item["id"], 0)
        lvl_add = max(0, self.current_level - 1) * item.get("floor_step", 0)
        return item["cost"] + lvl_add + buys * item.get("step", 0)

    def _get_vending_cost_by_id(self, player, item_id):
        for it in VENDING_ITEMS:
            if it["id"] == item_id:
                return self._get_shop_item_cost(player, it)
        return 20

    def _must_revive_before_leaving(self, room):
        """Check if a downed teammate can/must be revived right now before leaving the room."""
        down_list = [p for p in self.players if p.downed]
        alive_list = [p for p in self.players if p.alive]
        if not down_list or not alive_list:
            return False, ""
        alive_p = alive_list[0]
        down_p = down_list[0]
        act_key = "E" if alive_p.player_index == 0 else "O"
        if alive_p.revive_crystals > 0:
            return True, f"REVIVE {down_p.label} FIRST! Walk near & press [{act_key}]"
        rev_cost_alive = self._get_vending_cost_by_id(alive_p, "revive_crystal")
        rev_cost_down = self._get_vending_cost_by_id(down_p, "revive_crystal")
        if room.room_type == "VENDING" and (alive_p.coins >= rev_cost_alive or down_p.coins >= rev_cost_down):
            return True, f"REVIVE {down_p.label} AT MACHINE FIRST! [E / O / B]"
        return False, ""

    def enter_room(self, room):
        if room.room_type == "BOSS" and not self.creator_mode and not self.floor.required_puzzles_cleared():
            self.sound.play("error")
            self.select_msg = "Clear Puzzle Room first!"
            self.select_msg_timer = 1.6
            return

        # Block entering BOSS with a dead teammate if a Crystal, Vending Shop, or unvisited Mystery room is available!
        if room.room_type == "BOSS" and not self.creator_mode and any(p.downed for p in self.players):
            alive_list = [p for p in self.players if p.alive]
            down_list = [p for p in self.players if p.downed]
            if alive_list and down_list:
                ap, dp = alive_list[0], down_list[0]
                has_unvisited_mystery = any((not r.visited) and r.room_type != "BOSS" for r in self.floor.rooms)
                rev_cost_ap = self._get_vending_cost_by_id(ap, "revive_crystal")
                rev_cost_dp = self._get_vending_cost_by_id(dp, "revive_crystal")
                has_usable_shop = any(r.visited and r.room_type == "VENDING" for r in self.floor.rooms) and (
                    ap.coins >= rev_cost_ap or dp.coins >= rev_cost_dp
                )
                if ap.revive_crystals > 0 or has_unvisited_mystery or has_usable_shop:
                    self.sound.play("error")
                    self.select_msg = f"{dp.label} is DOWN! Revive at Shop / Mystery room before Boss!"
                    self.select_msg_timer = 2.2
                    return

        room.revealed = True
        room.visited = True
        if room.room_type in ("VENDING", "REST", "MERCHANT", "SHRINE"):
            room.cleared = True
        self.current_room = room
        self.state = "IN_ROOM"
        self.shop_mode = None
        self.projectiles.clear()
        self.area_effects.clear()
        self.particles.clear()
        self.floating_texts.clear()

        # Place both players at custom room spawns (e.g. dual-lane co-op mazes) or bottom-center entrance!
        ax, ay, aw, ah = ARENA_RECT
        if getattr(room, "custom_spawns", None) and len(room.custom_spawns) >= 2:
            self.players[0].x, self.players[0].y = float(room.custom_spawns[0][0]), float(room.custom_spawns[0][1])
            self.players[1].x, self.players[1].y = float(room.custom_spawns[1][0]), float(room.custom_spawns[1][1])
            init_facing = (1.0, 0.0)
        else:
            self.players[0].x, self.players[0].y = ax + aw * 0.44, ay + ah - 54
            self.players[1].x, self.players[1].y = ax + aw * 0.56, ay + ah - 54
            init_facing = (0.0, -1.0)
        obstacles = room.get_solid_obstacles()
        for pl in self.players:
            pl.facing = init_facing
            pl.aim_dir = init_facing
            pl.aim_target = None
            pl.on_ice = False
            pl.ice_vx = 0.0
            pl.ice_vy = 0.0
            pl.hurt_flash = 0.0
            pr = pygame.Rect(int(pl.x - pl.radius - 4), int(pl.y - pl.radius - 4), (pl.radius + 4) * 2, (pl.radius + 4) * 2)
            if any(pr.colliderect(ob) for ob in obstacles):
                for rad_s in (32, 60, 90, 125):
                    placed = False
                    for ox, oy in ((-rad_s, 0), (rad_s, 0), (0, -rad_s), (-rad_s, -rad_s // 2), (rad_s, -rad_s // 2)):
                        nx = max(ax + pl.radius + 8, min(ax + aw - pl.radius - 8, pl.x + ox))
                        ny = max(ay + pl.radius + 8, min(ay + ah - pl.radius - 8, pl.y + oy))
                        tr = pygame.Rect(int(nx - pl.radius - 4), int(ny - pl.radius - 4), (pl.radius + 4) * 2, (pl.radius + 4) * 2)
                        if not any(tr.colliderect(ob) for ob in obstacles):
                            pl.x, pl.y = nx, ny
                            placed = True
                            break
                    if placed:
                        break

        if room.room_type == "BOSS" and not room.cleared:
            arena_names = {
                1: "ANCIENT GOLEM COLOSSEUM",
                2: "SOULFIRE CRYPT SANCTUM",
                3: "VENOM WEBBED CAVERN",
                4: "INFERNAL MAGMA FORGE",
                5: "ASTRAL VOID THRONE",
            }
            self.sound.play_bgm("boss")
            self.sound.play("boss_roar")
            self.floating_texts.append(
                FloatingText(ax + aw // 2, ay + 84, f"{arena_names.get(self.current_level, 'BOSS ARENA')}  •  {room.boss.name}!", PURPLE, 2.4)
            )
        else:
            self.sound.play_bgm("dungeon")
            self.sound.play("menu_select")

    def leave_current_room(self):
        if not self.current_room or not self.current_room.cleared:
            self.sound.play("error")
            return
        must_rev, rev_msg = self._must_revive_before_leaving(self.current_room)
        if must_rev:
            self.sound.play("error")
            ax, ay, aw, ah = ARENA_RECT
            self.floating_texts.append(FloatingText(ax + aw // 2, ay + 86, rev_msg, GOLD, 1.6))
            return
        door = self.current_room.exit_rect.inflate(24, 48)
        if not all(door.collidepoint(p.x, p.y) for p in self.players if p.alive):
            return
        self.shop_mode = None
        if self.current_room.room_type == "BOSS":
            if self.current_level >= 5:
                self.state = "VICTORY"
                self.clear_saved_run()
                self.sound.stop_bgm()
                self.sound.play("victory")
            else:
                # Show dedicated Floor Cleared celebration screen before entering Next Level!
                self.sound.play("victory")
                self.load_level(self.current_level + 1)
        else:
            self.sound.play("menu_select")
            self.state = "FLOOR_MAP"
            self.sound.play_bgm("dungeon")
            self.save_run_state(show_toast=False)

    # ------------------------------------------------------------------
    # Shop & Interactable Logic
    # ------------------------------------------------------------------
    def _open_shop(self, mode, buyer_idx=0):
        self.shop_mode = mode
        self.shop_cursors = [0, 0]
        self.shop_feedbacks = ["", ""]
        self.shop_feedback_timers = [0.0, 0.0]
        self.sound.play("menu_select")

    def _buy_shop_item(self, buyer_idx, index):
        items = VENDING_ITEMS if self.shop_mode == "VENDING" else MERCHANT_ITEMS
        if not (0 <= index < len(items)):
            return
        item = items[index]
        buyer = self.players[buyer_idx]
        other = self.players[1 - buyer_idx]
        iid = item["id"]

        cost = self._get_shop_item_cost(buyer, item)
        if buyer.coins < cost:
            self.sound.play("error")
            self.shop_feedbacks[buyer_idx] = f"Need {cost}G!"
            self.shop_feedback_timers[buyer_idx] = 1.5
            return

        # Prevent wasting coins on instant first-aid when downed or already at full HP & MP
        if iid == "instant_heal":
            if buyer.downed:
                self.sound.play("error")
                self.shop_feedbacks[buyer_idx] = "Buy Revive First!"
                self.shop_feedback_timers[buyer_idx] = 1.5
                return
            if buyer.hp >= buyer.max_hp and buyer.mp >= buyer.max_mp:
                self.sound.play("error")
                self.shop_feedbacks[buyer_idx] = "HP & MP Full!"
                self.shop_feedback_timers[buyer_idx] = 1.5
                return

        buyer.coins -= cost
        buyer.shop_buys[iid] = buyer.shop_buys.get(iid, 0) + 1
        self.sound.play("buy")

        if iid == "instant_heal":
            h = buyer.heal_hp(75)
            m = buyer.restore_mp(45)
            self.sound.play("potion")
            msg = f"Healed +{h} HP, +{m} MP!"
        elif iid == "hp_potion":
            buyer.hp_potions += 1
            hk = "R" if buyer_idx == 0 else "U"
            msg = f"Saved Potion x{buyer.hp_potions}! ([{hk}] to Use)"
        elif iid == "mp_potion":
            buyer.mp_potions += 1
            msg = "Bought MP Potion!"
        elif iid == "revive_crystal":
            if buyer.downed:
                buyer.downed = False
                buyer.hp = max(1.0, round(buyer.max_hp * 0.65))
                buyer.invuln_timer = 1.5
                self.sound.play("revive")
                msg = "Self Revived (65% HP)!"
            elif other.downed:
                other.downed = False
                other.hp = max(1.0, round(other.max_hp * 0.65))
                other.invuln_timer = 1.5
                buyer.mvp_revives += 1
                self.sound.play("revive")
                msg = f"Revived {other.label} (65% HP)!"
            else:
                buyer.revive_crystals += 1
                msg = "Saved +1 Revival Crystal!"
        elif iid == "weapon_up":
            buyer.atk += 6
            msg = f"ATK +6 (Now {buyer.atk})!"
        elif iid == "armor_up":
            buyer.max_hp += 25
            buyer.hp = min(buyer.max_hp, buyer.hp + 25)
            buyer.defense += 2
            msg = "Max HP +25 & -2 Dmg Taken!"
        elif iid == "boots_up":
            buyer.speed += 25
            msg = "Speed +25!"
        elif iid == "blood_blade":
            buyer.atk += 10
            buyer.max_hp = max(25, buyer.max_hp - 15)
            buyer.hp = min(buyer.hp, buyer.max_hp)
            msg = "+10 ATK, -15 Max HP!"
        elif iid == "arcane_chalice":
            buyer.max_mp += 35
            buyer.mp = min(buyer.max_mp, buyer.mp + 35)
            buyer.atk += 7
            buyer.max_hp = max(25, buyer.max_hp - 12)
            buyer.hp = min(buyer.hp, buyer.max_hp)
            msg = "+35 MP & +7 ATK, -12 HP!"
        elif iid == "cursed_plate":
            buyer.max_hp += 50
            buyer.hp = min(buyer.max_hp, buyer.hp + 50)
            buyer.defense += 4
            buyer.speed = max(120, buyer.speed - 28)
            msg = "+50 HP & +4 DEF, -28 SPD!"
        elif iid == "berserk_ring":
            buyer.atk += 8
            buyer.speed += 30
            buyer.defense = max(0, buyer.defense - 2)
            msg = "+8 ATK & +30 SPD, -2 DEF!"
        elif iid == "gambler_box":
            roll = random.random()
            if roll < 0.65:
                buyer.atk += 7
                buyer.max_hp += 15
                buyer.hp = min(buyer.max_hp, buyer.hp + 15)
                msg = "LUCKY! +7 ATK & +15 HP!"
            else:
                buyer.hp = max(10, buyer.hp - 20)
                self.sound.play("hit_player")
                msg = "CURSED! -20 HP!"
        else:
            msg = f"Bought {item['name']}!"

        self.shop_feedbacks[buyer_idx] = msg
        self.shop_feedback_timers[buyer_idx] = 2.0

    def _activate_shrine(self, room):
        """Grant a random cooperative Fortune Blessing to BOTH heroes!"""
        if not room.shrine_pos or room.shrine_used:
            return
        room.shrine_used = True
        self.sound.play("revive")
        roll = random.choice(["vitality", "might", "wind", "wealth", "potions"])
        sx, sy = room.shrine_pos
        for pl in self.players:
            pl.downed = False
            if roll == "vitality":
                pl.max_hp += 20
                pl.hp = float(pl.max_hp)
                msg = "BLESSING: +20 MAX HP & FULL HEAL!"
            elif roll == "might":
                pl.atk += 5
                pl.heal_hp(25)
                msg = "BLESSING: +5 ATK & +25 HP!"
            elif roll == "wind":
                pl.speed += 25
                pl.heal_hp(25)
                msg = "BLESSING: +25 SPEED & +25 HP!"
            elif roll == "wealth":
                pl.coins += 18
                msg = "BLESSING: +18 GOLD COINS EACH!"
            else:
                pl.hp_potions += 1
                pl.mp_potions += 1
                pl.heal_hp(30)
                msg = "BLESSING: +1 HP POT, +1 MP POT & HEAL!"
        self.floating_texts.append(FloatingText(sx, sy - 42, msg, PURPLE, 2.0))
        for _ in range(20):
            ang = random.uniform(0, math.tau)
            spd = random.uniform(60, 170)
            self.particles.append(Particle(sx, sy, math.cos(ang) * spd, math.sin(ang) * spd, PURPLE, 5, 0.5))

    def _try_interact(self, player_idx):
        """Handle player interact key (E for P1, O/Enter for P2): Revive, Fountain, Shrine, Shop, Exit."""
        if not self.current_room:
            return
        p = self.players[player_idx]
        other = self.players[1 - player_idx]
        room = self.current_room

        # 1. Try reviving downed teammate
        if other.downed and p.alive and math.hypot(p.x - other.x, p.y - other.y) <= 96:
            p.revive_teammate(other, self.sound, self.floating_texts, self.particles)
            return

        # 1b. Rotate nearby MIRROR_BEAM / PRISM_SPLIT prism, fire RICOCHET_CANNON, or whack mini-game props
        if room.flip_mirror_at(p.x, p.y, 36, self.sound, self.floating_texts, actor_player=p, particles=self.particles, dir_hint=p.facing):
            return

        # 2. Healing Fountain in Rest Room
        if room.fountain_pos and not room.fountain_used:
            fx, fy = room.fountain_pos
            if math.hypot(p.x - fx, p.y - fy) <= 85:
                room.fountain_used = True
                self.sound.play("revive")
                for pl in self.players:
                    pl.downed = False
                    pl.hp = float(pl.max_hp)
                    pl.mp = float(pl.max_mp)
                    self.floating_texts.append(FloatingText(pl.x, pl.y - 32, "FULL HP & MP!", GREEN, 1.5))
                return

        # 2b. Fortune Shrine in Shrine Mystery Room
        if room.shrine_pos and not room.shrine_used:
            sx, sy = room.shrine_pos
            if math.hypot(p.x - sx, p.y - sy) <= 90:
                self._activate_shrine(room)
                return

        # 3. Vending Machine
        if room.vending_rect:
            vx, vy = room.vending_rect.center
            if math.hypot(p.x - vx, p.y - vy) <= 95:
                self._open_shop("VENDING", player_idx)
                return

        # 4. Mysterious Merchant
        if room.merchant_pos:
            mx, my = room.merchant_pos
            if math.hypot(p.x - mx, p.y - my) <= 95:
                self._open_shop("MERCHANT", player_idx)
                return

        # 5. Exit Portal if cleared and near top door
        if room.cleared and math.hypot(p.x - room.exit_rect.centerx, p.y - room.exit_rect.centery) <= 90:
            self.leave_current_room()

    # ------------------------------------------------------------------
    # Display Scaling & Coordinate Mapping
    # ------------------------------------------------------------------
    def _update_viewport(self):
        """Compute aspect-ratio-preserving destination rect and sync native font pixel sizes."""
        win_w, win_h = self.window.get_size()
        if win_w <= 0 or win_h <= 0:
            return
        scale = min(win_w / SCREEN_W, win_h / SCREEN_H)
        vw = max(1, int(round(SCREEN_W * scale)))
        vh = max(1, int(round(SCREEN_H * scale)))
        vx = (win_w - vw) // 2
        vy = (win_h - vh) // 2
        self.viewport_rect = pygame.Rect(vx, vy, vw, vh)
        eff_scale = vw / SCREEN_W
        for f in self._all_fonts:
            f.set_scale(eff_scale)

    def _toggle_fullscreen(self):
        self.fullscreen = not self.fullscreen
        if self.fullscreen:
            self.window = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
        else:
            self.window = pygame.display.set_mode(self.windowed_size, pygame.RESIZABLE)
        _disable_windows_ime()
        self._update_viewport()

    def _window_to_canvas(self, pos):
        """Convert window mouse coordinates to virtual 1200x760 canvas coordinates."""
        vp = self.viewport_rect
        if vp.w <= 0 or vp.h <= 0 or not vp.collidepoint(pos):
            return None
        cx = int((pos[0] - vp.x) * SCREEN_W / vp.w)
        cy = int((pos[1] - vp.y) * SCREEN_H / vp.h)
        return (cx, cy)

    def _present_frame(self):
        """Composite scaled vector graphics + 1:1 native-resolution HiDPI text onto the window."""
        vp = self.viewport_rect
        ox, oy = 0, 0
        if self.shake_timer > 0:
            mag = int(max(1, self.shake_mag * (self.shake_timer / 0.25)))
            ox = random.randint(-mag, mag)
            oy = random.randint(-mag, mag)
        dest = (vp.x + ox, vp.y + oy)

        self.window.fill(BLACK)
        if vp.size == (SCREEN_W, SCREEN_H):
            self.window.blit(self.screen, dest)
        else:
            scaled = pygame.transform.smoothscale(self.screen, vp.size)
            self.window.blit(scaled, dest)
        if self.screen.hi_text_layer is not None:
            self.window.blit(self.screen.hi_text_layer, dest)

        # If shop, settings, or title controls overlay was drawn on its dedicated layer, composite it on top
        if (
            (self.state == "IN_ROOM" and self.shop_mode)
            or self.show_settings_modal
            or (self.state == "TITLE" and self.show_title_controls)
        ):
            if vp.size == (SCREEN_W, SCREEN_H):
                self.window.blit(self.shop_canvas, vp.topleft)
            else:
                scaled_shop = pygame.transform.smoothscale(self.shop_canvas, vp.size)
                self.window.blit(scaled_shop, vp.topleft)
            if self.shop_canvas.hi_text_layer is not None:
                self.window.blit(self.shop_canvas.hi_text_layer, vp.topleft)

        pygame.display.flip()

    # ------------------------------------------------------------------
    # Main Loop & Event Handling
    # ------------------------------------------------------------------
    def run(self):
        while self.running:
            dt = min(0.05, self.clock.tick(FPS) / 1000.0)
            self.time_sec += dt
            self.handle_events()
            self.update(dt)
            self.draw()
            self._present_frame()
        pygame.quit()

    def _creator_key(self, key):
        if self.state not in ("FLOOR_MAP", "IN_ROOM") or not self.players:
            return False
        if key == pygame.K_F1:
            self.creator_mode = not self.creator_mode
            self.creator_god = self.creator_mode
            for p in self.players:
                p.creator_invulnerable = self.creator_god
            return True
        if not self.creator_mode:
            return False
        if key == pygame.K_F2:
            self.creator_god = not self.creator_god
            for p in self.players:
                p.creator_invulnerable = self.creator_god
        elif key == pygame.K_F3:
            for p in self.players:
                p.downed = False
                p.hp, p.mp = p.max_hp, p.max_mp
                p.coins += 100
        elif key == pygame.K_F4:
            self.used_puzzles = set()
            self.load_level(self.current_level % 5 + 1)
        elif key == pygame.K_F6:
            self.enter_room(next(r for r in self.floor.rooms if r.room_type == "BOSS"))
        elif key == pygame.K_F7:
            if self.current_room and self.state == "IN_ROOM":
                for e in list(self.current_room.enemies):
                    if e.alive:
                        e.take_damage(e.hp + 1, self.sound, self.floating_texts, self.particles, self.current_room.drops)
        elif key == pygame.K_F8:
            choices = [("PUZZLE", v) for v in ALL_PUZZLE_VARIANTS] + [("MINIGAME", v) for v in ALL_MINIGAME_VARIANTS]
            kind, variant = choices[self.creator_index % len(choices)]
            self.creator_index += 1
            room = Room(len(self.floor.rooms), kind, self.current_level, revealed=True,
                        puzzle_variant=variant if kind == "PUZZLE" else None,
                        minigame_variant=variant if kind == "MINIGAME" else None)
            self.floor.rooms.append(room)
            self.enter_room(room)
        elif key == pygame.K_F9:
            self.shop_mode = None
            self.current_room = None
            self.state = "FLOOR_MAP"
            self.sound.play_bgm("dungeon")
        else:
            return False
        return True

    def handle_events(self):
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                self.running = False
                return

            if event.type == pygame.VIDEORESIZE:
                if not self.fullscreen:
                    self.windowed_size = (max(480, event.w), max(320, event.h))
                self._update_viewport()
                continue

            if event.type == getattr(pygame, "WINDOWFOCUSGAINED", -1):
                _disable_windows_ime()
                continue

            if event.type == pygame.KEYDOWN:
                if self._creator_key(event.key):
                    continue
                # Fullscreen toggle (F11 or Alt+Enter)
                if event.key == pygame.K_F11 or (
                    event.key == pygame.K_RETURN and (event.mod & pygame.KMOD_ALT)
                ):
                    self._toggle_fullscreen()
                    continue
                # Global Quick Save [F5] during active run
                if event.key == pygame.K_F5 and self.state in ("FLOOR_MAP", "IN_ROOM"):
                    self.save_run_state(show_toast=True)
                    continue

                # Settings modal navigation (works on Title, Floor Map, and In-Room!)
                if self.show_settings_modal:
                    self._key_settings_modal(event.key)
                    continue

                # Global sound toggles (skip when typing custom seed on Title)
                if not (self.state == "TITLE" and self.custom_seed_mode):
                    if event.key == pygame.K_m:
                        self.sound.toggle_bgm()
                        self.save_audio_prefs()
                        continue
                    if event.key == pygame.K_n:
                        self.sound.toggle_sfx()
                        self.save_audio_prefs()
                        continue

                if self.state == "TITLE":
                    self._key_title(event.key, event.unicode)
                elif self.state == "CHAR_SELECT":
                    self._key_char_select(event.key)
                elif self.state == "FLOOR_MAP":
                    self._key_floor_map(event.key)
                elif self.state == "IN_ROOM":
                    self._key_in_room(event.key)
                elif self.state == "LEVEL_CLEAR":
                    if event.key in (pygame.K_RETURN, pygame.K_SPACE, pygame.K_e, pygame.K_o):
                        self.sound.play("menu_select")
                        self.load_level(self.current_level + 1)
                elif self.state in ("VICTORY", "GAME_OVER"):
                    if event.key in (pygame.K_RETURN, pygame.K_SPACE):
                        self.p1_locked = False
                        self.p2_locked = False
                        self.state = "CHAR_SELECT"
                        self.sound.play_bgm("dungeon")
                    elif event.key == pygame.K_ESCAPE:
                        self._refresh_save_meta(apply_audio=False)
                        self.title_cursor = 0 if self.has_saved_run else 1
                        self.state = "TITLE"
                        self.sound.play_bgm("dungeon")

            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                canvas_pos = self._window_to_canvas(event.pos)
                if canvas_pos is not None:
                    self._handle_mouse_click(canvas_pos)

    def _activate_title_item(self, idx):
        """0=CONTINUE, 1=NEW GAME, 2=SETTINGS, 3=CONTROLS, 4=EXIT"""
        if idx == 0:
            if self.has_saved_run and self.load_run_state():
                return
            self.sound.play("error")
        elif idx == 1:
            self.show_title_controls = False
            self.sound.play("menu_select")
            self.p1_locked = False
            self.p2_locked = False
            self.state = "CHAR_SELECT"
        elif idx == 2:
            self.show_title_controls = False
            self.show_settings_modal = True
            self.settings_cursor = 0
            self.sound.play("menu_select")
        elif idx == 3:
            self.show_title_controls = not self.show_title_controls
            self.sound.play("menu_move")
        elif idx == 4:
            self.save_audio_prefs()
            self.running = False

    def _key_settings_modal(self, key):
        has_run = self.state in ("FLOOR_MAP", "IN_ROOM")
        max_rows = 5 if has_run else 4  # 0:BGM, 1:SFX, 2:Fullscreen, 3:Resume/Close, 4:Save & Title
        if key == pygame.K_ESCAPE:
            self.show_settings_modal = False
            self.save_audio_prefs()
            self.sound.play("menu_move")
            return
        if key in (pygame.K_w, pygame.K_UP):
            self.settings_cursor = (self.settings_cursor - 1) % max_rows
            self.sound.play("menu_move")
        elif key in (pygame.K_s, pygame.K_DOWN):
            self.settings_cursor = (self.settings_cursor + 1) % max_rows
            self.sound.play("menu_move")
        elif key in (pygame.K_a, pygame.K_LEFT):
            if self.settings_cursor == 0:
                self.sound.bgm_muted = False
                self.sound.set_bgm_volume(self.sound.bgm_volume - 0.1)
                self.save_audio_prefs()
                self.sound.play("menu_move")
            elif self.settings_cursor == 1:
                self.sound.sfx_muted = False
                self.sound.set_sfx_volume(self.sound.sfx_volume - 0.1)
                self.save_audio_prefs()
                self.sound.play("menu_move")
            elif self.settings_cursor == 2:
                self._toggle_fullscreen()
                self.sound.play("menu_select")
        elif key in (pygame.K_d, pygame.K_RIGHT):
            if self.settings_cursor == 0:
                self.sound.bgm_muted = False
                self.sound.set_bgm_volume(self.sound.bgm_volume + 0.1)
                self.save_audio_prefs()
                self.sound.play("menu_move")
            elif self.settings_cursor == 1:
                self.sound.sfx_muted = False
                self.sound.set_sfx_volume(self.sound.sfx_volume + 0.1)
                self.save_audio_prefs()
                self.sound.play("menu_move")
            elif self.settings_cursor == 2:
                self._toggle_fullscreen()
                self.sound.play("menu_select")
        elif key in (pygame.K_RETURN, pygame.K_SPACE):
            if self.settings_cursor == 0:
                self.sound.toggle_bgm()
                self.save_audio_prefs()
            elif self.settings_cursor == 1:
                self.sound.toggle_sfx()
                self.save_audio_prefs()
            elif self.settings_cursor == 2:
                self._toggle_fullscreen()
                self.sound.play("menu_select")
            elif self.settings_cursor == 3:
                self.show_settings_modal = False
                self.save_audio_prefs()
                self.sound.play("menu_select")
            elif self.settings_cursor == 4 and has_run:
                self.save_run_state(show_toast=True)
                self.show_settings_modal = False
                self.shop_mode = None
                self.title_cursor = 0
                self.state = "TITLE"
                self.sound.play_bgm("dungeon")

    def _key_title(self, key, unicode_ch=""):
        if self.show_title_controls:
            if key in (pygame.K_ESCAPE, pygame.K_RETURN, pygame.K_SPACE, pygame.K_SLASH, pygame.K_QUESTION, pygame.K_h, pygame.K_c):
                self.show_title_controls = False
                self.sound.play("menu_move")
            return

        # [Tab] toggles Random Seed vs Custom World Seed input!
        if key == pygame.K_TAB:
            self.custom_seed_mode = not self.custom_seed_mode
            if self.custom_seed_mode and not self.seed_input_str:
                self.seed_input_str = str(self.world_seed)
            self.sound.play("menu_move")
            return

        if self.custom_seed_mode:
            if key == pygame.K_BACKSPACE:
                self.seed_input_str = self.seed_input_str[:-1]
                self.sound.play("menu_move")
                return
            kp_map = {
                pygame.K_KP0: "0", pygame.K_KP1: "1", pygame.K_KP2: "2", pygame.K_KP3: "3", pygame.K_KP4: "4",
                pygame.K_KP5: "5", pygame.K_KP6: "6", pygame.K_KP7: "7", pygame.K_KP8: "8", pygame.K_KP9: "9",
            }
            digit_ch = ""
            if pygame.K_0 <= key <= pygame.K_9:
                digit_ch = chr(ord("0") + (key - pygame.K_0))
            elif key in kp_map:
                digit_ch = kp_map[key]
            elif unicode_ch and unicode_ch.isalnum():
                digit_ch = unicode_ch
            if digit_ch and len(self.seed_input_str) < 10:
                self.seed_input_str += digit_ch
                self.sound.play("menu_move")
                return

        if key in (pygame.K_SLASH, pygame.K_QUESTION):
            self.show_title_controls = not self.show_title_controls
            self.sound.play("menu_move")
            return

        valid_items = [0, 1, 2, 3, 4] if self.has_saved_run else [1, 2, 3, 4]
        if self.title_cursor not in valid_items:
            self.title_cursor = valid_items[0]

        if key in (pygame.K_a, pygame.K_LEFT, pygame.K_w, pygame.K_UP):
            pos = valid_items.index(self.title_cursor)
            self.title_cursor = valid_items[(pos - 1) % len(valid_items)]
            self.sound.play("menu_move")
        elif key in (pygame.K_d, pygame.K_RIGHT, pygame.K_s, pygame.K_DOWN):
            pos = valid_items.index(self.title_cursor)
            self.title_cursor = valid_items[(pos + 1) % len(valid_items)]
            self.sound.play("menu_move")
        elif key in (pygame.K_RETURN, pygame.K_SPACE):
            self._activate_title_item(self.title_cursor)
        elif key == pygame.K_ESCAPE:
            self.show_settings_modal = True
            self.settings_cursor = 0
            self.sound.play("menu_move")

    def _key_char_select(self, key):
        if key == pygame.K_ESCAPE:
            self.state = "TITLE"
            return

        both_ready_before = self.p1_locked and self.p2_locked and (self.p1_sel_idx != self.p2_sel_idx)

        # Start run if BOTH were already ready and player presses Space / Enter
        if both_ready_before and key in (pygame.K_SPACE, pygame.K_RETURN):
            self.start_new_run()
            return

        # P1 Controls: A/D switches anytime (auto-unlocks!), F/E/Q toggles Ready / Cancel
        if key == pygame.K_a:
            self.p1_locked = False
            self.p1_sel_idx = (self.p1_sel_idx - 1) % len(CLASS_ORDER)
            self.sound.play("menu_move")
            return
        if key == pygame.K_d:
            self.p1_locked = False
            self.p1_sel_idx = (self.p1_sel_idx + 1) % len(CLASS_ORDER)
            self.sound.play("menu_move")
            return
        if key in (pygame.K_f, pygame.K_e):
            if self.p1_locked:
                self.p1_locked = False
                self.sound.play("menu_move")
            elif self.p2_locked and self.p1_sel_idx == self.p2_sel_idx:
                self.sound.play("error")
                self.select_msg = "Already taken by P2!"
                self.select_msg_timer = 1.6
            else:
                self.p1_locked = True
                self.sound.play("menu_select")
            return
        if key == pygame.K_q and self.p1_locked:
            self.p1_locked = False
            self.sound.play("menu_move")
            return

        # P2 Controls: Left/Right switches anytime (auto-unlocks!), J/O/P/Backspace toggles Ready / Cancel
        if key == pygame.K_LEFT:
            self.p2_locked = False
            self.p2_sel_idx = (self.p2_sel_idx - 1) % len(CLASS_ORDER)
            self.sound.play("menu_move")
            return
        if key == pygame.K_RIGHT:
            self.p2_locked = False
            self.p2_sel_idx = (self.p2_sel_idx + 1) % len(CLASS_ORDER)
            self.sound.play("menu_move")
            return
        if key in (pygame.K_j, pygame.K_o, pygame.K_RETURN):
            if self.p2_locked:
                self.p2_locked = False
                self.sound.play("menu_move")
            elif self.p1_locked and self.p2_sel_idx == self.p1_sel_idx:
                self.sound.play("error")
                self.select_msg = "Already taken by P1!"
                self.select_msg_timer = 1.6
            else:
                self.p2_locked = True
                self.sound.play("menu_select")
            return
        if key in (pygame.K_p, pygame.K_BACKSPACE) and self.p2_locked:
            self.p2_locked = False
            self.sound.play("menu_move")
            return

    def _key_floor_map(self, key):
        if key == pygame.K_ESCAPE:
            self.show_settings_modal = True
            self.settings_cursor = 0
            self.sound.play("menu_move")
            return
        n = len(self.floor.rooms)
        if key in (pygame.K_a, pygame.K_LEFT):
            self.map_cursor = (self.map_cursor - 1) % n
            self.sound.play("menu_move")
        elif key in (pygame.K_d, pygame.K_RIGHT):
            self.map_cursor = (self.map_cursor + 1) % n
            self.sound.play("menu_move")
        elif key in (pygame.K_SPACE, pygame.K_RETURN, pygame.K_e, pygame.K_o):
            self.enter_room(self.floor.rooms[self.map_cursor])
        elif pygame.K_1 <= key <= pygame.K_7:
            idx = key - pygame.K_1
            if idx < n:
                self.map_cursor = idx
                self.enter_room(self.floor.rooms[idx])

    def _key_in_room(self, key):
        # Simultaneous 2-Player Shop Keyboard Navigation!
        if self.shop_mode:
            items = VENDING_ITEMS if self.shop_mode == "VENDING" else MERCHANT_ITEMS
            n_items = len(items)
            if key in (pygame.K_ESCAPE, pygame.K_b, pygame.K_SPACE):
                self.shop_mode = None
                self.sound.play("menu_move")
            # P1 Independent Controls: W/S move, F/E buy
            elif key == pygame.K_w:
                self.shop_cursors[0] = (self.shop_cursors[0] - 1) % n_items
                self.sound.play("menu_move")
            elif key == pygame.K_s:
                self.shop_cursors[0] = (self.shop_cursors[0] + 1) % n_items
                self.sound.play("menu_move")
            elif key in (pygame.K_f, pygame.K_e):
                self._buy_shop_item(0, self.shop_cursors[0])
            # P2 Independent Controls: Up/Down move, J/O/Enter/KP1 buy
            elif key == pygame.K_UP:
                self.shop_cursors[1] = (self.shop_cursors[1] - 1) % n_items
                self.sound.play("menu_move")
            elif key == pygame.K_DOWN:
                self.shop_cursors[1] = (self.shop_cursors[1] + 1) % n_items
                self.sound.play("menu_move")
            elif key in (pygame.K_j, pygame.K_o, pygame.K_RETURN, pygame.K_KP1, pygame.K_KP_ENTER):
                self._buy_shop_item(1, self.shop_cursors[1])
            return

        if key == pygame.K_ESCAPE:
            self.show_settings_modal = True
            self.settings_cursor = 0
            self.sound.play("menu_move")
            return

        room = self.current_room
        p1, p2 = self.players[0], self.players[1]

        # P1 Combat, Dash ([Q] / [C] primary so Shift never triggers Chinese IME; LShift still works!) & Skills
        if key in (pygame.K_q, pygame.K_c, pygame.K_LSHIFT):
            p1.dash(self.sound, self.particles)
        elif key == pygame.K_f:
            if room.cleared and p2.downed and p1.alive and math.hypot(p1.x - p2.x, p1.y - p2.y) <= 96:
                p1.revive_teammate(p2, self.sound, self.floating_texts, self.particles)
            else:
                p1.basic_attack(self.projectiles, self.area_effects, self.sound)
        elif key == pygame.K_g:
            p1.use_skill1(self.players, room.enemies, self.projectiles, self.area_effects, self.sound, self.floating_texts)
        elif key == pygame.K_h:
            if p1.use_skill2(self.players, room.enemies, self.projectiles, self.area_effects, self.sound, self.floating_texts):
                self.add_shake(5.5, 0.16)
        elif key == pygame.K_r:
            p1.use_hp_potion(self.sound, self.floating_texts)
        elif key == pygame.K_t:
            p1.use_mp_potion(self.sound, self.floating_texts)
        elif key == pygame.K_e:
            self._try_interact(0)

        # P2 Combat, Dash ([P] / [/] primary so Shift never triggers Chinese IME; RShift still works!) & Skills
        elif key in (pygame.K_p, pygame.K_SLASH, pygame.K_RSHIFT, pygame.K_KP_PERIOD):
            p2.dash(self.sound, self.particles)
        elif key in (pygame.K_j, pygame.K_KP1):
            if room.cleared and p1.downed and p2.alive and math.hypot(p2.x - p1.x, p2.y - p1.y) <= 96:
                p2.revive_teammate(p1, self.sound, self.floating_texts, self.particles)
            else:
                p2.basic_attack(self.projectiles, self.area_effects, self.sound)
        elif key in (pygame.K_k, pygame.K_KP2):
            p2.use_skill1(self.players, room.enemies, self.projectiles, self.area_effects, self.sound, self.floating_texts)
        elif key in (pygame.K_l, pygame.K_KP3):
            if p2.use_skill2(self.players, room.enemies, self.projectiles, self.area_effects, self.sound, self.floating_texts):
                self.add_shake(5.5, 0.16)
        elif key == pygame.K_u:
            p2.use_hp_potion(self.sound, self.floating_texts)
        elif key == pygame.K_i:
            p2.use_mp_potion(self.sound, self.floating_texts)
        elif key in (pygame.K_o, pygame.K_RETURN, pygame.K_KP0):
            self._try_interact(1)

        # Convenience keys in special rooms
        elif key == pygame.K_x:
            room.reset_crates(self.sound, self.floating_texts)
        elif key == pygame.K_b:
            if room.vending_rect:
                self._open_shop("VENDING", 0)
            elif room.merchant_pos:
                self._open_shop("MERCHANT", 0)


    def _handle_mouse_click(self, pos):
        if self.show_settings_modal:
            if self.ui_rects.get("set_bgm_minus") and self.ui_rects["set_bgm_minus"].collidepoint(pos):
                self.settings_cursor = 0
                self._key_settings_modal(pygame.K_LEFT)
                return
            if self.ui_rects.get("set_bgm_plus") and self.ui_rects["set_bgm_plus"].collidepoint(pos):
                self.settings_cursor = 0
                self._key_settings_modal(pygame.K_RIGHT)
                return
            if self.ui_rects.get("set_sfx_minus") and self.ui_rects["set_sfx_minus"].collidepoint(pos):
                self.settings_cursor = 1
                self._key_settings_modal(pygame.K_LEFT)
                return
            if self.ui_rects.get("set_sfx_plus") and self.ui_rects["set_sfx_plus"].collidepoint(pos):
                self.settings_cursor = 1
                self._key_settings_modal(pygame.K_RIGHT)
                return
            if self.ui_rects.get("set_fullscreen") and self.ui_rects["set_fullscreen"].collidepoint(pos):
                self.settings_cursor = 2
                self._toggle_fullscreen()
                self.sound.play("menu_select")
                return
            if self.ui_rects.get("set_close") and self.ui_rects["set_close"].collidepoint(pos):
                self.show_settings_modal = False
                self.save_audio_prefs()
                self.sound.play("menu_select")
                return
            if self.ui_rects.get("set_save_menu") and self.ui_rects["set_save_menu"].collidepoint(pos):
                self.settings_cursor = 4
                self._key_settings_modal(pygame.K_RETURN)
                return
            return

        if self.state == "TITLE":
            if self.show_title_controls:
                self.show_title_controls = False
                self.sound.play("menu_move")
                return
            seed_btn = self.ui_rects.get("title_seed")
            if seed_btn and seed_btn.collidepoint(pos):
                self.custom_seed_mode = not self.custom_seed_mode
                if self.custom_seed_mode and not self.seed_input_str:
                    self.seed_input_str = str(self.world_seed)
                self.sound.play("menu_move")
                return
            for idx in range(5):
                r = self.ui_rects.get(f"title_btn_{idx}")
                if r and r.collidepoint(pos):
                    if idx == 0 and not self.has_saved_run:
                        return
                    self.title_cursor = idx
                    self._activate_title_item(idx)
                    return
            return

        if self.state == "CHAR_SELECT":
            for i in range(len(CLASS_ORDER)):
                r = self.ui_rects.get(f"char_card_{i}")
                if r and r.collidepoint(pos):
                    # Clicking an already-locked card cancels READY so you can freely re-pick!
                    if self.p1_locked and self.p1_sel_idx == i:
                        self.p1_locked = False
                        self.sound.play("menu_move")
                        return
                    if self.p2_locked and self.p2_sel_idx == i:
                        self.p2_locked = False
                        self.sound.play("menu_move")
                        return
                    if not self.p1_locked:
                        self.p1_sel_idx = i
                        self.p1_locked = True
                        self.sound.play("menu_select")
                    elif not self.p2_locked:
                        self.p2_sel_idx = i
                        self.p2_locked = True
                        self.sound.play("menu_select")
                    else:
                        # Both were locked and user clicked a different hero -> switch P2 to it
                        self.p2_sel_idx = i
                        self.sound.play("menu_select")
                    return
            go = self.ui_rects.get("char_start")
            if go and go.collidepoint(pos) and self.p1_locked and self.p2_locked:
                self.start_new_run()
            return

        if self.state == "FLOOR_MAP":
            for i, room in enumerate(self.floor.rooms):
                r = self.ui_rects.get(f"map_room_{i}")
                if r and r.collidepoint(pos):
                    self.map_cursor = i
                    self.enter_room(room)
                    return
            return

        if self.state == "IN_ROOM":
            if self.shop_mode:
                if self.ui_rects.get("shop_close") and self.ui_rects["shop_close"].collidepoint(pos):
                    self.shop_mode = None
                    self.sound.play("menu_move")
                    return
                items = VENDING_ITEMS if self.shop_mode == "VENDING" else MERCHANT_ITEMS
                for p_idx in range(2):
                    for i in range(len(items)):
                        r = self.ui_rects.get(f"shop_p{p_idx}_item_{i}")
                        if r and r.collidepoint(pos):
                            self.shop_cursors[p_idx] = i
                            self._buy_shop_item(p_idx, i)
                            return
                return

            # Click downed teammate while standing nearby to revive!
            for i in range(2):
                p = self.players[i]
                other = self.players[1 - i]
                if p.alive and other.downed and math.hypot(pos[0] - other.x, pos[1] - other.y) <= 44:
                    if math.hypot(p.x - other.x, p.y - other.y) <= 96:
                        p.revive_teammate(other, self.sound, self.floating_texts, self.particles)
                    else:
                        self.floating_texts.append(FloatingText(other.x, other.y - 32, "Walk closer to Revive!", GOLD, 1.0))
                    return

            # Click interactables directly in room
            room = self.current_room

            if room.vending_rect and room.vending_rect.collidepoint(pos):
                self._open_shop("VENDING", 0)
                return
            if room.merchant_pos:
                mx, my = room.merchant_pos
                if math.hypot(pos[0] - mx, pos[1] - my) <= 55:
                    self._open_shop("MERCHANT", 0)
                    return
            if room.fountain_pos and not room.fountain_used:
                fx, fy = room.fountain_pos
                if math.hypot(pos[0] - fx, pos[1] - fy) <= 45:
                    room.fountain_used = True
                    self.sound.play("revive")
                    for pl in self.players:
                        pl.downed = False
                        pl.hp = float(pl.max_hp)
                        pl.mp = float(pl.max_mp)
                        self.floating_texts.append(FloatingText(pl.x, pl.y - 32, "FULL HP & MP!", GREEN, 1.5))
                    return
            if room.shrine_pos and not room.shrine_used:
                sx, sy = room.shrine_pos
                if math.hypot(pos[0] - sx, pos[1] - sy) <= 52:
                    self._activate_shrine(room)
                    return

        if self.state == "LEVEL_CLEAR":
            btn = self.ui_rects.get("level_clear_next")
            if btn and btn.collidepoint(pos):
                self.sound.play("menu_select")
                self.load_level(self.current_level + 1)
            return

        if self.state in ("VICTORY", "GAME_OVER"):
            btn = self.ui_rects.get("end_replay")
            if btn and btn.collidepoint(pos):
                self.p1_locked = False
                self.p2_locked = False
                self.state = "CHAR_SELECT"
                self.sound.play_bgm("dungeon")

    # ------------------------------------------------------------------
    # Update Logic
    # ------------------------------------------------------------------
    def update(self, dt):
        self.select_msg_timer = max(0.0, self.select_msg_timer - dt)
        self.save_toast_timer = max(0.0, self.save_toast_timer - dt)
        for i in range(2):
            self.shop_feedback_timers[i] = max(0.0, self.shop_feedback_timers[i] - dt)
        self.shake_timer = max(0.0, self.shake_timer - dt)
        if self.shake_timer <= 0:
            self.shake_mag = 0.0

        # Animate floating title embers
        if self.state == "TITLE":
            for em in self._title_embers:
                em[1] -= em[2] * dt
                if em[1] < 55:
                    em[1] = SCREEN_H - 55
                    em[0] = random.uniform(70, SCREEN_W - 70)

        if self.show_settings_modal:
            return

        if self.state != "IN_ROOM" or not self.current_room:
            return

        if self.shop_mode:
            return  # Pause room action cleanly while shopping

        if self.combo_timer > 0:
            self.combo_timer = max(0.0, self.combo_timer - dt)
            if self.combo_timer <= 0:
                self.combo_count = 0

        room = self.current_room
        obstacles = room.get_solid_obstacles()

        if self.creator_mode and self.creator_god:
            for p in self.players:
                p.creator_invulnerable = True
                p.downed = False
                p.hp, p.mp = p.max_hp, p.max_mp

        # Update timers first so Player.is_moving reflects this frame's movement cleanly!
        for p in self.players:
            p.update(dt)

        # Continuous real-time 2P movement
        keys = pygame.key.get_pressed()
        p1, p2 = self.players[0], self.players[1]

        dx1 = (1 if keys[pygame.K_d] else 0) - (1 if keys[pygame.K_a] else 0)
        dy1 = (1 if keys[pygame.K_s] else 0) - (1 if keys[pygame.K_w] else 0)
        p1.move(dx1, dy1, dt, ARENA_RECT, obstacles)

        dx2 = (1 if keys[pygame.K_RIGHT] else 0) - (1 if keys[pygame.K_LEFT] else 0)
        dy2 = (1 if keys[pygame.K_DOWN] else 0) - (1 if keys[pygame.K_UP] else 0)
        p2.move(dx2, dy2, dt, ARENA_RECT, obstacles)

        aim_targets = room.get_aimable_targets()
        for p in self.players:
            p.update_aim_target(room.enemies, room.barrels, room.chests, aim_targets)

        # Hold-to-fire support with auto-aim!
        if keys[pygame.K_f]:
            p1.basic_attack(self.projectiles, self.area_effects, self.sound)
        if keys[pygame.K_j] or keys[pygame.K_KP1]:
            p2.basic_attack(self.projectiles, self.area_effects, self.sound)

        # Update Enemies & Boss AI
        new_minions = []
        for en in room.enemies:
            if en.alive:
                en.update(dt, self.players, self.projectiles, self.area_effects,
                          ARENA_RECT, self.sound, self.floating_texts, minions=new_minions, obstacles=obstacles)
        if new_minions:
            room.enemies.extend(new_minions)

        # Update Projectiles & Collisions
        for proj in self.projectiles:
            proj.update(dt, ARENA_RECT, obstacles, enemies=room.enemies)
            if not proj.alive:
                continue

            if proj.owner_team == "player":
                # Check smashable chests, explosive barrels & floating puzzle targets
                hit_prop = False
                for tgt in room.puzzle_targets:
                    if tgt.alive and math.hypot(proj.x - tgt.x, proj.y - tgt.y) <= proj.radius + tgt.radius:
                        tgt.shatter(self.sound, self.floating_texts, self.particles)
                        if proj.owner_player is not None:
                            proj.owner_player.mvp_puzzles += 1
                        hit_prop = True
                        break
                for ch in room.chests:
                    if not ch.opened and math.hypot(proj.x - ch.x, proj.y - ch.y) <= proj.radius + ch.radius:
                        ch.hit(self.current_level, self.sound, self.floating_texts, self.particles, room.drops)
                        hit_prop = True
                        break
                for br in room.barrels:
                    if not br.exploded and math.hypot(proj.x - br.x, proj.y - br.y) <= proj.radius + br.radius:
                        br.ignite(self.sound, self.floating_texts)
                        hit_prop = True
                        break
                if room.flip_mirror_at(
                    proj.x, proj.y, proj.radius, self.sound, self.floating_texts,
                    actor_player=proj.owner_player, particles=self.particles, dir_hint=(proj.vx, proj.vy)
                ):
                    hit_prop = True
                if hit_prop and not proj.piercing:
                    proj.alive = False
                    continue

                for en in room.enemies:
                    if not en.alive or id(en) in proj.hit_ids:
                        continue
                    if math.hypot(proj.x - en.x, proj.y - en.y) <= proj.radius + en.radius:
                        self._register_player_hit(en, proj.damage, proj.x - proj.vx * 0.05, proj.y - proj.vy * 0.05, room, attacker=proj.owner_player)
                        proj.hit_ids.add(id(en))
                        # Fireball splash damage
                        if proj.splash_radius > 0:
                            self.sound.play("fireball")
                            self.add_shake(6.0, 0.16)
                            for br in room.barrels:
                                if not br.exploded and math.hypot(proj.x - br.x, proj.y - br.y) <= proj.splash_radius + br.radius:
                                    br.ignite(self.sound, self.floating_texts)
                            for en2 in room.enemies:
                                if en2.alive and en2 is not en:
                                    if math.hypot(proj.x - en2.x, proj.y - en2.y) <= proj.splash_radius + en2.radius:
                                        self._register_player_hit(en2, int(proj.damage * 0.75), proj.x, proj.y, room, attacker=proj.owner_player)
                            for _ in range(14):
                                ang = random.uniform(0, math.tau)
                                spd = random.uniform(60, 180)
                                self.particles.append(Particle(proj.x, proj.y, math.cos(ang) * spd, math.sin(ang) * spd, ORANGE, 5, 0.4))
                        if not proj.piercing:
                            proj.alive = False
                            break
            else:
                for p in self.players:
                    if p.alive and math.hypot(proj.x - p.x, proj.y - p.y) <= proj.radius + p.radius:
                        p.take_damage(proj.damage, self.sound, self.floating_texts)
                        proj.alive = False
                        break
        self.projectiles = [pr for pr in self.projectiles if pr.alive]

        # Update AreaEffects (Melee swings, Power Strike, Meteor, Barrel blasts, Boss slams)
        for aoe in self.area_effects:
            hit_now = aoe.update(dt)
            if hit_now and aoe.damage > 0:
                if aoe.owner_team == "player":
                    for tgt in room.puzzle_targets:
                        if tgt.alive and math.hypot(aoe.x - tgt.x, aoe.y - tgt.y) <= aoe.radius + tgt.radius:
                            tgt.shatter(self.sound, self.floating_texts, self.particles)
                            if aoe.owner_player is not None:
                                aoe.owner_player.mvp_puzzles += 1
                    for ch in room.chests:
                        if not ch.opened and math.hypot(aoe.x - ch.x, aoe.y - ch.y) <= aoe.radius + ch.radius:
                            ch.hit(self.current_level, self.sound, self.floating_texts, self.particles, room.drops)
                    for br in room.barrels:
                        if not br.exploded and math.hypot(aoe.x - br.x, aoe.y - br.y) <= aoe.radius + br.radius:
                            br.ignite(self.sound, self.floating_texts)
                    room.flip_mirror_at(
                        aoe.x, aoe.y, aoe.radius, self.sound, self.floating_texts,
                        actor_player=aoe.owner_player, particles=self.particles
                    )
                    src_x = aoe.owner_player.x if aoe.owner_player else aoe.x
                    src_y = aoe.owner_player.y if aoe.owner_player else aoe.y
                    for en in room.enemies:
                        if en.alive and math.hypot(aoe.x - en.x, aoe.y - en.y) <= aoe.radius + en.radius:
                            self._register_player_hit(en, aoe.damage, src_x, src_y, room, attacker=aoe.owner_player)
                else:
                    for p in self.players:
                        if p.alive and math.hypot(aoe.x - p.x, aoe.y - p.y) <= aoe.radius + p.radius:
                            p.take_damage(aoe.damage, self.sound, self.floating_texts)
                            self.add_shake(5.0, 0.14)
        self.area_effects = [a for a in self.area_effects if a.alive]

        # Update Room mechanics (Puzzles, Traps, Drops, Clear checks)
        was_cleared = room.cleared
        room.update(dt, self.players, self.projectiles, self.area_effects,
                    self.sound, self.floating_texts, self.particles)
        if room.just_exploded:
            self.add_shake(9.5, 0.26)
        if not was_cleared and room.cleared:
            self.rooms_cleared_total += 1
            self.save_run_state(show_toast=False)

        if room.cleared and any(p.alive for p in self.players):
            door = room.exit_rect.inflate(24, 48)
            if all(door.collidepoint(p.x,p.y) for p in self.players if p.alive) and not self._must_revive_before_leaving(room)[0]:
                self.leave_current_room()
                return

        # Update particles & floating texts
        for pt in self.particles:
            pt.update(dt)
        self.particles = [pt for pt in self.particles if pt.life > 0]

        for ft in self.floating_texts:
            ft.update(dt)
        self.floating_texts = [ft for ft in self.floating_texts if ft.life > 0]

        # Check Game Over (both players defeated - Proposal Section 7.4 & 11)
        if all(p.downed for p in self.players):
            self.state = "GAME_OVER"
            self.clear_saved_run()
            self.sound.stop_bgm()
            self.sound.play("gameover")

    # ------------------------------------------------------------------
    # Rendering Screens
    # ------------------------------------------------------------------
    def draw(self):
        self._update_viewport()
        vp = self.viewport_rect
        eff_scale = vp.w / SCREEN_W
        self.screen.configure_hi_layer(vp.size, eff_scale)
        self.screen.world_layer = False
        self.ui_rects.clear()
        self.screen.fill(BLACK)

        if self.state == "TITLE":
            self._draw_title()
        elif self.state == "CHAR_SELECT":
            self._draw_char_select()
        elif self.state == "FLOOR_MAP":
            self._draw_floor_map()
        elif self.state == "IN_ROOM":
            self._draw_in_room()
        elif self.state == "LEVEL_CLEAR":
            self._draw_level_clear()
        elif self.state == "VICTORY":
            self._draw_end_screen(victory=True)
        elif self.state == "GAME_OVER":
            self._draw_end_screen(victory=False)

        if self.creator_mode and self.state in ("FLOOR_MAP", "IN_ROOM"):
            label = self.font_sm.render("CREATOR MODE | F1 Off | F2 God " + ("ON" if self.creator_god else "OFF") + " | F3 Heal/Coins | F4 Floor | F6 Boss | F7 Kill | F8 Puzzle | F9 Map", True, (255, 220, 100))
            pygame.draw.rect(self.screen, (25, 25, 30), (0, 0, SCREEN_W, 28))
            self.screen.blit(label, (8, 3))

        # Quick Save toast notification pill
        if self.save_toast_timer > 0:
            tw_txt = self.font_sm.render(self.save_toast_msg, True, GOLD)
            pill = pygame.Rect(SCREEN_W // 2 - tw_txt.get_width() // 2 - 18, 12, tw_txt.get_width() + 36, 32)
            pygame.draw.rect(self.screen, (18, 22, 36), pill, border_radius=10)
            pygame.draw.rect(self.screen, GOLD, pill, 2, border_radius=10)
            self.screen.blit(tw_txt, tw_txt.get_rect(center=pill.center))

        # Title Controls Modal OR Audio / Display / Save Settings Modal (drawn on overlay HiDPI layer!)
        if self.show_settings_modal:
            vp = self.viewport_rect
            self.shop_canvas.fill((0, 0, 0, 0))
            self.shop_canvas.configure_hi_layer(vp.size, vp.w / SCREEN_W)
            orig_screen = self.screen
            self.screen = self.shop_canvas
            try:
                self._draw_settings_modal()
            finally:
                self.screen = orig_screen
        elif self.state == "TITLE" and self.show_title_controls:
            vp = self.viewport_rect
            self.shop_canvas.fill((0, 0, 0, 0))
            self.shop_canvas.configure_hi_layer(vp.size, vp.w / SCREEN_W)
            orig_screen = self.screen
            self.screen = self.shop_canvas
            try:
                self._draw_title_controls_modal()
            finally:
                self.screen = orig_screen

    def _draw_settings_modal(self):
        dim = pygame.Surface((SCREEN_W, SCREEN_H), pygame.SRCALPHA)
        dim.fill((0, 0, 0, 175))
        self.screen.blit(dim, (0, 0))

        has_run = self.state in ("FLOOR_MAP", "IN_ROOM")
        mh = 430 if has_run else 372
        modal = pygame.Rect(SCREEN_W // 2 - 270, SCREEN_H // 2 - mh // 2, 540, mh)
        pygame.draw.rect(self.screen, PANEL_BG, modal, border_radius=18)
        pygame.draw.rect(self.screen, CYAN, modal, 3, border_radius=18)

        hdr = self.font_lg.render("PAUSED  •  SETTINGS" if has_run else "AUDIO & DISPLAY SETTINGS", True, GOLD)
        self.screen.blit(hdr, hdr.get_rect(center=(modal.centerx, modal.y + 36)))

        # Row 0: BGM Volume, Row 1: SFX Volume
        vol_rows = [
            (0, "BGM VOLUME", self.sound.bgm_volume, self.sound.bgm_muted, "bgm"),
            (1, "SFX VOLUME", self.sound.sfx_volume, self.sound.sfx_muted, "sfx"),
        ]
        for r_idx, lbl, vol, muted, tag in vol_rows:
            ry = modal.y + 82 + r_idx * 64
            sel = (self.settings_cursor == r_idx)
            row = pygame.Rect(modal.x + 28, ry, modal.w - 56, 52)
            pygame.draw.rect(self.screen, (34, 40, 60) if sel else (24, 28, 42), row, border_radius=12)
            pygame.draw.rect(self.screen, CYAN if sel else PANEL_BORDER, row, 2 if sel else 1, border_radius=12)
            self.screen.blit(self.font_sm.render(lbl, True, WHITE if sel else GRAY), (row.x + 16, row.y + 15))

            minus_r = pygame.Rect(row.x + 196, row.y + 10, 34, 32)
            plus_r = pygame.Rect(row.right - 50, row.y + 10, 34, 32)
            self.ui_rects[f"set_{tag}_minus"] = minus_r
            self.ui_rects[f"set_{tag}_plus"] = plus_r
            pygame.draw.rect(self.screen, (44, 52, 76), minus_r, border_radius=8)
            pygame.draw.rect(self.screen, (44, 52, 76), plus_r, border_radius=8)
            self.screen.blit(self.font_md.render("-", True, WHITE), self.font_md.render("-", True, WHITE).get_rect(center=minus_r.center))
            self.screen.blit(self.font_md.render("+", True, WHITE), self.font_md.render("+", True, WHITE).get_rect(center=plus_r.center))

            bar_x, bar_w = minus_r.right + 12, plus_r.left - minus_r.right - 24
            eff_v = 0.0 if muted else vol
            pct_txt = "MUTED" if muted else f"{int(round(vol * 100))}%"
            self._draw_bar(bar_x, row.y + 16, bar_w, 20, eff_v, 1.0, GRAY if muted else (CYAN if r_idx == 0 else GOLD), pct_txt)

        # Row 2: Fullscreen Toggle
        fs_y = modal.y + 210
        sel_fs = (self.settings_cursor == 2)
        fs_row = pygame.Rect(modal.x + 28, fs_y, modal.w - 56, 50)
        self.ui_rects["set_fullscreen"] = fs_row
        pygame.draw.rect(self.screen, (34, 40, 60) if sel_fs else (24, 28, 42), fs_row, border_radius=12)
        pygame.draw.rect(self.screen, CYAN if sel_fs else PANEL_BORDER, fs_row, 2 if sel_fs else 1, border_radius=12)
        self.screen.blit(self.font_sm.render("DISPLAY MODE  [F11]", True, WHITE if sel_fs else GRAY), (fs_row.x + 16, fs_row.y + 14))
        st_lbl = self.font_md.render("FULLSCREEN" if self.fullscreen else "WINDOWED (HiDPI)", True, GREEN if self.fullscreen else GOLD)
        self.screen.blit(st_lbl, st_lbl.get_rect(midright=(fs_row.right - 18, fs_row.centery)))

        # Row 3: Resume / Done button
        c_y = modal.y + 278
        sel_c = (self.settings_cursor == 3)
        close_r = pygame.Rect(modal.centerx - 150, c_y, 300, 44)
        self.ui_rects["set_close"] = close_r
        pygame.draw.rect(self.screen, GREEN if sel_c else (42, 118, 78), close_r, border_radius=11)
        pygame.draw.rect(self.screen, WHITE if sel_c else PANEL_BORDER, close_r, 2, border_radius=11)
        ct = self.font_md.render("RESUME  [ESC]" if has_run else "DONE  [ESC]", True, BLACK if sel_c else WHITE)
        self.screen.blit(ct, ct.get_rect(center=close_r.center))

        # Row 4 (in-run only): Save & Return to Title Menu
        if has_run:
            sm_y = modal.y + 334
            sel_sm = (self.settings_cursor == 4)
            sm_r = pygame.Rect(modal.centerx - 150, sm_y, 300, 44)
            self.ui_rects["set_save_menu"] = sm_r
            pygame.draw.rect(self.screen, GOLD if sel_sm else (62, 54, 40), sm_r, border_radius=11)
            pygame.draw.rect(self.screen, WHITE if sel_sm else GOLD, sm_r, 2, border_radius=11)
            smt = self.font_md.render("SAVE & TITLE MENU", True, BLACK if sel_sm else GOLD)
            self.screen.blit(smt, smt.get_rect(center=sm_r.center))

        hint = self.font_xs.render("[W/S] Select   •   [A/D] Adjust Volume   •   [Enter / Click] Toggle", True, GRAY)
        self.screen.blit(hint, hint.get_rect(center=(modal.centerx, modal.bottom - 18)))

    def _draw_title(self):
        # Serene twilight castle gradient backdrop + frosted glass card
        draw_menu_backdrop(self.screen, self.time_sec, theme_level=0)
        outer = pygame.Rect(100, 44, SCREEN_W - 200, SCREEN_H - 88)
        card_s = pygame.Surface(outer.size, pygame.SRCALPHA)
        pygame.draw.rect(card_s, (16, 20, 34, 192), card_s.get_rect(), border_radius=22)
        pygame.draw.rect(card_s, (96, 112, 162, 175), card_s.get_rect(), 2, border_radius=22)
        self.screen.blit(card_s, outer.topleft)

        cx = SCREEN_W // 2
        title = self.font_xl.render("DUNGEON OF SECRETS", True, GOLD)
        self.screen.blit(title, title.get_rect(center=(cx, 102)))

        sub = self.font_sm.render("2-PLAYER CO-OP PIXEL DUNGEON", True, GRAY)
        self.screen.blit(sub, sub.get_rect(center=(cx, 140)))

        # Clean, balanced 4 Pixel-Art Hero showcase row
        start_x = cx - 285
        for i, cname in enumerate(CLASS_ORDER):
            hx = start_x + i * 190
            hy = 258
            card = pygame.Rect(hx - 74, hy - 68, 148, 152)
            pygame.draw.rect(self.screen, (26, 30, 44), card, border_radius=14)
            pygame.draw.rect(self.screen, CLASS_CONFIGS[cname]["color"], card, 2, border_radius=14)
            draw_character_figure(
                self.screen, hx, hy - 8, cname,
                facing=(1, 0), walk_phase=self.time_sec * 4.2 + i,
                scale=1.35, time_sec=self.time_sec
            )
            lbl = self.font_md.render(cname, True, WHITE)
            self.screen.blit(lbl, lbl.get_rect(center=(hx, hy + 58)))

        # World Seed selector pill ([Tab] or Click to toggle Random vs Custom Seed!)
        seed_pill = pygame.Rect(cx - 190, 364, 380, 34)
        self.ui_rects["title_seed"] = seed_pill
        pygame.draw.rect(self.screen, (28, 34, 52) if self.custom_seed_mode else (22, 26, 40), seed_pill, border_radius=10)
        pygame.draw.rect(self.screen, GOLD if self.custom_seed_mode else PANEL_BORDER, seed_pill, 2 if self.custom_seed_mode else 1, border_radius=10)
        if self.custom_seed_mode:
            cursor_ch = "_" if int(self.time_sec * 3) % 2 == 0 else " "
            stxt = f"CUSTOM SEED: {self.seed_input_str}{cursor_ch}   ([Tab] Auto)"
            scol = GOLD
        else:
            stxt = "WORLD SEED: RANDOM   ([Tab] Custom Seed)"
            scol = GRAY
        st_surf = self.font_xs.render(stxt, True, scol)
        self.screen.blit(st_surf, st_surf.get_rect(center=seed_pill.center))

        # Row 1 Primary Buttons: CONTINUE (when save exists) + NEW GAME
        if self.has_saved_run:
            cont_btn = pygame.Rect(cx - 304, 418, 292, 62)
            new_btn = pygame.Rect(cx + 12, 418, 292, 62)
            self.ui_rects["title_btn_0"] = cont_btn
            self.ui_rects["title_btn_1"] = new_btn

            sel0 = (self.title_cursor == 0)
            pygame.draw.rect(self.screen, CYAN if sel0 else (34, 88, 112), cont_btn, border_radius=14)
            pygame.draw.rect(self.screen, WHITE if sel0 else CYAN, cont_btn, 3 if sel0 else 2, border_radius=14)
            ct1 = self.font_md.render("CONTINUE", True, BLACK if sel0 else WHITE)
            ct2 = self.font_xs.render(self.saved_run_summary, True, (18, 26, 36) if sel0 else GOLD)
            self.screen.blit(ct1, ct1.get_rect(center=(cont_btn.centerx, cont_btn.y + 21)))
            self.screen.blit(ct2, ct2.get_rect(center=(cont_btn.centerx, cont_btn.y + 44)))

            sel1 = (self.title_cursor == 1)
            pygame.draw.rect(self.screen, GREEN if sel1 else (38, 114, 72), new_btn, border_radius=14)
            pygame.draw.rect(self.screen, WHITE if sel1 else GREEN, new_btn, 3 if sel1 else 2, border_radius=14)
            nt = self.font_lg.render("NEW GAME", True, BLACK if sel1 else WHITE)
            self.screen.blit(nt, nt.get_rect(center=new_btn.center))
        else:
            new_btn = pygame.Rect(cx - 165, 418, 330, 62)
            self.ui_rects["title_btn_1"] = new_btn
            sel1 = (self.title_cursor == 1)
            pygame.draw.rect(self.screen, GREEN if sel1 else (42, 134, 82), new_btn, border_radius=14)
            pygame.draw.rect(self.screen, WHITE, new_btn, 3 if sel1 else 2, border_radius=14)
            nt = self.font_lg.render("NEW GAME  [ENTER]", True, BLACK if sel1 else WHITE)
            self.screen.blit(nt, nt.get_rect(center=new_btn.center))

        # Row 2 Secondary Buttons: SETTINGS | CONTROLS | EXIT
        sec_specs = [
            (2, "SETTINGS", cx - 267),
            (3, "CONTROLS", cx - 85),
            (4, "EXIT", cx + 97),
        ]
        for b_idx, b_lbl, bx in sec_specs:
            brect = pygame.Rect(bx, 498, 170, 44)
            self.ui_rects[f"title_btn_{b_idx}"] = brect
            bsel = (self.title_cursor == b_idx)
            pygame.draw.rect(self.screen, (44, 52, 78) if bsel else (26, 30, 44), brect, border_radius=11)
            b_col = GOLD if bsel else PANEL_BORDER
            pygame.draw.rect(self.screen, b_col, brect, 2 if bsel else 1, border_radius=11)
            bt = self.font_sm.render(b_lbl, True, GOLD if bsel else WHITE)
            self.screen.blit(bt, bt.get_rect(center=brect.center))

        foot = self.font_xs.render("[Arrows / WASD / Click] Select   •   [F5] Quick Save   •   [F11] Fullscreen", True, GRAY)
        self.screen.blit(foot, foot.get_rect(center=(cx, outer.bottom - 26)))

    def _draw_title_controls_modal(self):
        dim = pygame.Surface((SCREEN_W, SCREEN_H), pygame.SRCALPHA)
        dim.fill((0, 0, 0, 192))
        self.screen.blit(dim, (0, 0))

        cx = SCREEN_W // 2
        modal = pygame.Rect(cx - 350, 148, 700, 444)
        pygame.draw.rect(self.screen, (18, 22, 34), modal, border_radius=18)
        pygame.draw.rect(self.screen, CYAN, modal, 3, border_radius=18)

        mh = self.font_lg.render("CONTROLS", True, GOLD)
        self.screen.blit(mh, mh.get_rect(center=(cx, modal.y + 36)))

        self.screen.blit(self.font_md.render("PLAYER 1", True, P1_COLOR), (modal.x + 220, modal.y + 74))
        self.screen.blit(self.font_md.render("PLAYER 2", True, P2_COLOR), (modal.x + 455, modal.y + 74))
        pygame.draw.line(self.screen, PANEL_BORDER, (modal.x + 36, modal.y + 104), (modal.right - 36, modal.y + 104), 1)

        rows = [
            ("MOVE", "W A S D", "Arrow Keys"),
            ("DASH (SPEED)", "Q  or  C   (or LShift)", "P  or  /   (or RShift)"),
            ("BASIC ATTACK", "F  (Hold)", "J  or  Num1  (Hold)"),
            ("CLASS SKILLS", "G  &  H", "K  &  L"),
            ("INTERACT / SHOP", "E", "O  or  Enter"),
            ("HEAL POTION", "R   (+65 HP & +20 MP)", "U   (+65 HP & +20 MP)"),
            ("MP POTION", "T   (+35 MP)", "I   (+35 MP)"),
        ]
        for r_i, (act, k1, k2) in enumerate(rows):
            ry = modal.y + 118 + r_i * 36
            if r_i % 2 == 0:
                stripe = pygame.Rect(modal.x + 28, ry - 4, modal.w - 56, 30)
                pygame.draw.rect(self.screen, (25, 30, 46), stripe, border_radius=6)
            self.screen.blit(self.font_sm.render(act, True, GRAY), (modal.x + 44, ry))
            self.screen.blit(self.font_sm.render(k1, True, WHITE), (modal.x + 220, ry))
            self.screen.blit(self.font_sm.render(k2, True, WHITE), (modal.x + 455, ry))

        close_btn = pygame.Rect(cx - 140, modal.bottom - 56, 280, 40)
        pygame.draw.rect(self.screen, GREEN, close_btn, border_radius=10)
        pygame.draw.rect(self.screen, WHITE, close_btn, 2, border_radius=10)
        ct = self.font_md.render("GOT IT  [ESC / CLICK]", True, BLACK)
        self.screen.blit(ct, ct.get_rect(center=close_btn.center))

    def _draw_char_select(self):
        draw_menu_backdrop(self.screen, self.time_sec, theme_level=0)
        hdr = self.font_lg.render("CHOOSE YOUR HEROES", True, GOLD)
        self.screen.blit(hdr, hdr.get_rect(center=(SCREEN_W // 2, 42)))

        sub = self.font_sm.render("P1: [A/D] Pick  [F] Ready/Cancel   |   P2: [←/→] Pick  [J] Ready/Cancel   (or Click Card)", True, GRAY)
        self.screen.blit(sub, sub.get_rect(center=(SCREEN_W // 2, 74)))

        card_w, card_h = 264, 470
        gap = 22
        total_w = 4 * card_w + 3 * gap
        sx = (SCREEN_W - total_w) // 2
        sy = 104

        for i, cname in enumerate(CLASS_ORDER):
            cfg = CLASS_CONFIGS[cname]
            rect = pygame.Rect(sx + i * (card_w + gap), sy, card_w, card_h)
            self.ui_rects[f"char_card_{i}"] = rect

            selected_any = (i == self.p1_sel_idx or i == self.p2_sel_idx)
            bg = (30, 34, 52) if selected_any else PANEL_BG
            pygame.draw.rect(self.screen, bg, rect, border_radius=16)

            border_col = PANEL_BORDER
            border_w = 2
            if i == self.p1_sel_idx and i == self.p2_sel_idx:
                border_col = GOLD
                border_w = 4
            elif i == self.p1_sel_idx:
                border_col = P1_COLOR
                border_w = 4
            elif i == self.p2_sel_idx:
                border_col = P2_COLOR
                border_w = 4
            pygame.draw.rect(self.screen, border_col, rect, border_w, border_radius=16)

            # Glowing pedestal disc under active character
            if selected_any:
                ped = pygame.Surface((110, 36), pygame.SRCALPHA)
                pygame.draw.ellipse(ped, (*cfg["color"], 65), (0, 0, 110, 36))
                self.screen.blit(ped, (rect.centerx - 55, rect.y + 114))

            # Animated character preview
            draw_character_figure(
                self.screen, rect.centerx, rect.y + 102, cname,
                facing=(1, 0), walk_phase=self.time_sec * (6.5 if selected_any else 3.5) + i,
                attack_anim=max(0.0, math.sin(self.time_sec * 3.4 + i)) if selected_any else 0.0,
                scale=1.75, time_sec=self.time_sec
            )

            # Class Name + short attack range badge
            nt = self.font_lg.render(cname, True, cfg["color"])
            self.screen.blit(nt, nt.get_rect(center=(rect.centerx, rect.y + 178)))
            kind_lbl = "MELEE" if cfg["attack_type"] == "melee" else "RANGED"
            kt = self.font_xs.render(kind_lbl, True, GRAY)
            self.screen.blit(kt, kt.get_rect(center=(rect.centerx, rect.y + 203)))

            # Visual Color-Coded Stat Bars (instant glance comparison, no text dump!)
            stat_bars = [
                ("HP", cfg["hp"], 150, RED),
                ("ATK", cfg["atk"], 22, ORANGE),
                ("SPD", cfg["speed"], 255, CYAN),
            ]
            for s_idx, (slbl, val, mx_val, scol) in enumerate(stat_bars):
                by = rect.y + 230 + s_idx * 30
                lt = self.font_xs.render(slbl, True, GRAY)
                self.screen.blit(lt, (rect.x + 22, by - 1))
                bx, bw, bh = rect.x + 64, card_w - 86, 14
                pygame.draw.rect(self.screen, (16, 18, 26), (bx, by + 2, bw, bh), border_radius=7)
                fill_w = max(10, int(bw * min(1.0, val / mx_val)))
                pygame.draw.rect(self.screen, scol, (bx, by + 2, fill_w, bh), border_radius=7)

            # 2 Clean Compact Skill Pills (no 4-line paragraphs!)
            for sk_i, (sname, sdesc, scol) in enumerate([
                (cfg["skill1_name"], cfg["skill1_desc"], CYAN),
                (cfg["skill2_name"], cfg["skill2_desc"], GOLD),
            ]):
                pill = pygame.Rect(rect.x + 16, rect.y + 332 + sk_i * 62, card_w - 32, 52)
                pygame.draw.rect(self.screen, (20, 23, 35), pill, border_radius=10)
                pygame.draw.rect(self.screen, (52, 58, 82), pill, 1, border_radius=10)
                st1 = self.font_sm.render(sname, True, scol)
                st2 = self.font_xs.render(sdesc, True, WHITE)
                self.screen.blit(st1, (pill.x + 12, pill.y + 6))
                self.screen.blit(st2, (pill.x + 12, pill.y + 28))

            # Player selection badges at top of card
            if i == self.p1_sel_idx:
                b1 = pygame.Rect(rect.x + 12, rect.y + 12, 96, 24)
                pygame.draw.rect(self.screen, P1_COLOR, b1, border_radius=7)
                t1 = self.font_xs.render("P1 READY" if self.p1_locked else "P1", True, BLACK)
                self.screen.blit(t1, t1.get_rect(center=b1.center))
            if i == self.p2_sel_idx:
                b2 = pygame.Rect(rect.right - 108, rect.y + 12, 96, 24)
                pygame.draw.rect(self.screen, P2_COLOR, b2, border_radius=7)
                t2 = self.font_xs.render("P2 READY" if self.p2_locked else "P2", True, BLACK)
                self.screen.blit(t2, t2.get_rect(center=b2.center))

        if self.select_msg_timer > 0:
            err = self.font_md.render(self.select_msg, True, RED)
            self.screen.blit(err, err.get_rect(center=(SCREEN_W // 2, 606)))

        ready = self.p1_locked and self.p2_locked and (self.p1_sel_idx != self.p2_sel_idx)
        btn = pygame.Rect(SCREEN_W // 2 - 180, 636, 360, 62)
        pygame.draw.rect(self.screen, GREEN if ready else DARK_GRAY, btn, border_radius=14)
        pygame.draw.rect(self.screen, WHITE if ready else GRAY, btn, 2, border_radius=14)
        bt = self.font_lg.render("START  [SPACE]" if ready else "LOCK BOTH HEROES", True, BLACK if ready else GRAY)
        self.screen.blit(bt, bt.get_rect(center=btn.center))
        self.ui_rects["char_start"] = btn

    def _draw_floor_map(self):
        draw_menu_backdrop(self.screen, self.time_sec, theme_level=self.current_level)
        cfg = LEVEL_CONFIGS[self.current_level]
        title = self.font_lg.render(cfg["title"], True, GOLD)
        self.screen.blit(title, title.get_rect(center=(SCREEN_W // 2, 42)))

        # Visual compact P1 / P2 header bars (clearly highlights [DOWNED] on Floor Map!)
        for idx, p in enumerate(self.players):
            px = 64 if idx == 0 else SCREEN_W - 454
            pcol = RED if p.downed else (P1_COLOR if idx == 0 else P2_COLOR)
            box = pygame.Rect(px, 82, 390, 70)
            pygame.draw.rect(self.screen, PANEL_BG, box, border_radius=12)
            pygame.draw.rect(self.screen, pcol, box, 2, border_radius=12)
            hdr_lbl = f"{p.label} {p.class_name}" + (" [DOWNED]" if p.downed else "")
            self.screen.blit(self.font_md.render(hdr_lbl, True, pcol), (box.x + 14, box.y + 8))
            gt = self.font_md.render(f"{p.coins}G", True, GOLD)
            self.screen.blit(gt, gt.get_rect(topright=(box.right - 14, box.y + 8)))
            self._draw_bar(box.x + 14, box.y + 38, 172, 18, p.hp, p.max_hp, RED, f"HP {int(p.hp)}/{p.max_hp}")
            self._draw_bar(box.x + 200, box.y + 38, 172, 18, p.mp, p.max_mp, BLUE, f"MP {int(p.mp)}/{p.max_mp}")

        # Precompute node rects so we can draw glowing dungeon paths connecting them!
        rooms = self.floor.rooms
        n = len(rooms)
        cols = min(4, n)
        card_w, card_h = 216, 172
        gap_x, gap_y = 38, 34
        start_y = 228 if n <= 4 else 196
        puzzles_done = self.floor.required_puzzles_cleared()

        rects = []
        for i in range(n):
            row = i // cols
            col = i % cols
            row_count = min(cols, n - row * cols)
            row_w = row_count * card_w + (row_count - 1) * gap_x
            rx = (SCREEN_W - row_w) // 2 + col * (card_w + gap_x)
            ry = start_y + row * (card_h + gap_y)
            rects.append(pygame.Rect(rx, ry, card_w, card_h))

        # Draw glowing dotted pathways between sequential rooms
        for i in range(n - 1):
            c1 = rects[i].center
            c2 = rects[i + 1].center
            steps = 10
            for s_i in range(1, steps):
                fx = int(c1[0] + (c2[0] - c1[0]) * s_i / steps)
                fy = int(c1[1] + (c2[1] - c1[1]) * s_i / steps)
                pygame.draw.circle(self.screen, (72, 82, 114), (fx, fy), 4)

        for i, room in enumerate(rooms):
            rect = rects[i]
            self.ui_rects[f"map_room_{i}"] = rect

            is_selected = (i == self.map_cursor)
            locked_boss = (room.room_type == "BOSS" and not puzzles_done)

            bg = (32, 36, 54) if is_selected else PANEL_BG
            pygame.draw.rect(self.screen, bg, rect, border_radius=16)
            col_accent = ROOM_COLORS[room.room_type] if room.revealed else GOLD
            pygame.draw.rect(self.screen, GOLD if is_selected else col_accent, rect, 4 if is_selected else 2, border_radius=16)

            # Graphical Room Emblem Icon
            draw_room_icon(
                self.screen, rect.centerx, rect.y + 64,
                room.room_type, room.revealed, col_accent, self.time_sec, locked=locked_boss
            )

            lbl = ROOM_LABELS[room.room_type] if room.revealed else "Mystery"
            lt = self.font_md.render(lbl, True, WHITE if room.revealed else GOLD)
            self.screen.blit(lt, lt.get_rect(center=(rect.centerx, rect.y + 118)))

            if not room.revealed:
                st_txt, st_col = ("ENTER", CYAN)
            elif room.visited and room.cleared:
                st_txt, st_col = ("CLEAR", GREEN)
            elif locked_boss:
                st_txt, st_col = ("LOCKED", RED)
            elif room.room_type == "BOSS":
                st_txt, st_col = ("BOSS!", PURPLE)
            else:
                st_txt, st_col = ("ENTER", CYAN)
            st = self.font_xs.render(st_txt, True, st_col)
            self.screen.blit(st, st.get_rect(center=(rect.centerx, rect.y + 148)))

        if self.select_msg_timer > 0:
            err = self.font_md.render(self.select_msg, True, RED)
            self.screen.blit(err, err.get_rect(center=(SCREEN_W // 2, SCREEN_H - 86)))

        hint = self.font_sm.render(f"[A/D] Select   •   [SPACE / Click] Enter   •   [F5] Save   •   [ESC] Settings   (Seed {self.world_seed})", True, GRAY)
        self.screen.blit(hint, hint.get_rect(center=(SCREEN_W // 2, SCREEN_H - 38)))

    def _draw_in_room(self):
        room = self.current_room
        draw_dungeon_background(self.screen, ARENA_RECT, self.current_level, room.room_type, self.time_sec)
        # Keep floor prop labels (switches, pressure plates) in world space under walking characters
        self.screen.world_layer = True
        room.draw_props(self.screen, self.font_sm, self.font_md, self.time_sec)
        self.screen.world_layer = False

        # Draw Area Effects underneath characters
        for aoe in self.area_effects:
            aoe.draw(self.screen)

        # Draw enemies & boss
        for en in room.enemies:
            en.draw(self.screen, self.time_sec)

        # Draw Auto-Aim Target Lock-On Reticles & Sight Lines
        for p in self.players:
            if p.alive and p.aim_target is not None:
                draw_aim_reticle(self.screen, p, p.aim_target, p.is_ranged, self.time_sec)

        # Live Constellation Starlight Thread from last lit star to carrier hero!
        if room.room_type == "PUZZLE" and room.puzzle_variant == "CONSTELLATION" and not room.cleared:
            if room.star_carrier is not None and 2 <= room.star_next <= len(room.star_nodes):
                cp = self.players[room.star_carrier]
                last_star = room.star_nodes[room.star_next - 2]
                if cp.alive:
                    pygame.draw.line(self.screen, CYAN, (int(last_star["x"]), int(last_star["y"])), (int(cp.x), int(cp.y)), 4)
                    pygame.draw.line(self.screen, WHITE, (int(last_star["x"]), int(last_star["y"])), (int(cp.x), int(cp.y)), 1)

        # Draw players (+ carried Alchemy Essence Orb above head during COLOR_BREW!)
        for p in self.players:
            p.draw(self.screen, self.font_xs, self.time_sec)
            if room.room_type == "PUZZLE" and room.puzzle_variant == "COLOR_BREW":
                held = room.brew_carrying[p.player_index]
                if held is not None and p.alive:
                     bob_y = int(p.y - 52 + math.sin(self.time_sec * 7.0 + p.player_index) * 3)
                     pygame.draw.circle(self.screen, held["col"], (int(p.x), bob_y), 9)
                     pygame.draw.circle(self.screen, WHITE, (int(p.x), bob_y), 9, 2)

        # Revival prompt if one teammate is downed
        for i in range(2):
            p = self.players[i]
            other = self.players[1 - i]
            if p.alive and other.downed:
                key_lbl = "E" if i == 0 else "O"
                if p.revive_crystals > 0:
                    msg = f"[{key_lbl}] REVIVE ({p.revive_crystals})"
                    col_m = GOLD
                else:
                    msg = "NO CRYSTAL (BUY AT SHOP)"
                    col_m = RED
                t = self.font_xs.render(msg, True, col_m)
                pill = pygame.Rect(int(other.x) - t.get_width() // 2 - 8, int(other.y + 26), t.get_width() + 16, 20)
                pygame.draw.rect(self.screen, (18, 20, 30), pill, border_radius=6)
                pygame.draw.rect(self.screen, col_m, pill, 1, border_radius=6)
                self.screen.blit(t, t.get_rect(center=pill.center))

        # Draw projectiles, particles, floating texts
        for proj in self.projectiles:
            proj.draw(self.screen)
        for pt in self.particles:
            pt.draw(self.screen)
        for ft in self.floating_texts:
            ft.draw(self.screen, self.font_sm)

        # Draw Top HUD & Bottom Controls Bar
        self._draw_top_hud()
        self._draw_bottom_bar()

        # Draw Shop Overlay on dedicated HiDPI layer so dim backdrop cleanly darkens HUD text too
        if self.shop_mode:
            vp = self.viewport_rect
            self.shop_canvas.fill((0, 0, 0, 0))
            self.shop_canvas.configure_hi_layer(vp.size, vp.w / SCREEN_W)
            orig_screen = self.screen
            self.screen = self.shop_canvas
            try:
                self._draw_shop_overlay()
            finally:
                self.screen = orig_screen

    def _draw_top_hud(self):
        pygame.draw.rect(self.screen, PANEL_BG, (0, 0, SCREEN_W, TOP_HUD_H))
        pygame.draw.line(self.screen, PANEL_BORDER, (0, TOP_HUD_H), (SCREEN_W, TOP_HUD_H), 2)

        # Player 1 (Left) & Player 2 (Right) panels
        for idx, p in enumerate(self.players):
            px = 14 if idx == 0 else SCREEN_W - 404
            col = P1_COLOR if idx == 0 else P2_COLOR
            box = pygame.Rect(px, 8, 390, 98)
            pygame.draw.rect(self.screen, (28, 31, 46), box, border_radius=8)
            pygame.draw.rect(self.screen, RED if p.downed else col, box, 2, border_radius=8)

            # Header line: P1 Knight | Coins
            hdr = f"{p.label} {p.class_name}" + (" [DOWNED]" if p.downed else "")
            self.screen.blit(self.font_md.render(hdr, True, RED if p.downed else col), (box.x + 10, box.y + 6))
            coin_t = self.font_md.render(f"Coins: {p.coins}", True, GOLD)
            self.screen.blit(coin_t, (box.right - coin_t.get_width() - 10, box.y + 6))

            # HP bar
            self._draw_bar(box.x + 10, box.y + 32, 175, 16, p.hp, p.max_hp, RED, f"HP {int(p.hp)}/{p.max_hp}")
            # MP bar
            self._draw_bar(box.x + 202, box.y + 32, 175, 16, p.mp, p.max_mp, BLUE, f"MP {int(p.mp)}/{p.max_mp}")

            # Skill cooldowns & potions
            s1_txt = f"S1:{p.cfg['skill1_name'][:8]}" + (f"({p.skill1_cd:.1f}s)" if p.skill1_cd > 0 else " RDY")
            s2_txt = f"S2:{p.cfg['skill2_name'][:8]}" + (f"({p.skill2_cd:.1f}s)" if p.skill2_cd > 0 else " RDY")
            self.screen.blit(self.font_xs.render(s1_txt, True, CYAN if p.skill1_cd <= 0 else GRAY), (box.x + 10, box.y + 56))
            self.screen.blit(self.font_xs.render(s2_txt, True, GOLD if p.skill2_cd <= 0 else GRAY), (box.x + 195, box.y + 56))

            heal_key = "R" if idx == 0 else "U"
            mp_key = "T" if idx == 0 else "I"
            heal_col = GREEN if p.hp_potions > 0 else GRAY
            self.screen.blit(self.font_xs.render(f"[{heal_key}] Heal x{p.hp_potions}", True, heal_col), (box.x + 10, box.y + 76))
            self.screen.blit(self.font_xs.render(f"[{mp_key}] MP x{p.mp_potions}   Rev:{p.revive_crystals}   ATK:{p.atk}", True, WHITE), (box.x + 128, box.y + 76))

        # Center Room / Combo / Objective / Boss HP panel (short punchy tags!)
        room = self.current_room
        cx = SCREEN_W // 2
        lvl_t = self.font_md.render(f"FLOOR {self.current_level}  •  {ROOM_LABELS[room.room_type].upper()}", True, GOLD)
        self.screen.blit(lvl_t, lvl_t.get_rect(center=(cx, 20)))

        if room.room_type == "BOSS" and room.boss and room.boss.alive:
            bn = self.font_sm.render(f"{room.boss.name}" + ("  [ENRAGED]" if room.boss.phase == 2 else ""), True, PURPLE if room.boss.phase == 1 else RED)
            self.screen.blit(bn, bn.get_rect(center=(cx, 44)))
            self._draw_bar(cx - 170, 58, 340, 20, room.boss.hp, room.boss.max_hp, PURPLE if room.boss.phase == 1 else RED,
                           f"{int(room.boss.hp)} / {room.boss.max_hp}")
        elif room.room_type == "PUZZLE" and not room.cleared:
            p_desc = {
                "FIREWATER_MAZE": "DUAL LANES! STEP SWITCHES TO OPEN ALLY'S GATES",
                "TRAP_FORTRESS": "DODGE MAZE TRAPS & HOLD PURPLE GATE  ([X] Reset)",
                "BULB_ORDER": f"FIND SECRET BULB ORDER  •  LIT {len(room.nd_lit_colors)}/{len(room.nd_target_seq)}",
                "COLOR_PREVIEW": "MEMORIZE COLOR PREVIEW & STEP IN ORDER",
                "VAULT_RESCUE": "WARP FOR KEY & POWER RESCUE  ([X] Reset)",
                "BOULDER_GAUNTLET": "DODGE TRAPS & PUSH CRATES  ([X] Reset)",
                "RIVER_SWAP": "SWAP BRIDGES & HOLD CRATE  ([X] Reset)",
                "MIRROR_BEAM": "ROTATE MIRRORS TO BOUNCE LASER INTO CRYSTAL",
                "PRISM_SPLIT": "BOUNCE RED & CYAN LASERS INTO BOTH CRYSTALS",
                "RICOCHET_CANNON": "AIM GEARS & FIRE CANNON TO BANK SHOT TARGETS",
                "CONSTELLATION": f"LINK STARLIGHT IN ORDER  •  NEXT STAR #{room.star_next}",
                "COLOR_BREW": "BRING GEMS TO CAULDRON IN RECIPE ORDER",
                "LAVA_BRIDGES": "CROSS BRIDGES & HIT GEAR FOR BOTH KEYS",
                "MEMORY_CHIMES": f"WATCH & STEP ON CHIMES IN ORDER  (ROUND {room.chime_round}/2)",
                "TELEPORT_GATE": "WARP & HIT GEM SWITCHES FOR BOTH KEYS",
                "ICE_CRATES": "SLIDE CRATES ON ICE TO PADS  ([X] Reset)",
                "CRATES": "PUSH CRATES TO PADS  ([X] Reset)",
                "SEQUENCE": f"STEP IN ORDER  •  NEXT #{room.seq_next}",
                "COOP_GATE": "HOLD PLATE FOR ALLY",
                "DUAL_SYNC": "STAND IN BOTH RINGS TOGETHER",
                "TARGET_ORBS": "DESTROY ALL FLOATING TARGETS",
                "LIGHT_TILES": "STEP ON ALL RUNE TILES",
            }[room.puzzle_variant]
            dt_t = self.font_xs.render(p_desc, True, CYAN)
            self.screen.blit(dt_t, dt_t.get_rect(center=(cx, 46)))
            t_col = RED if room.puzzle_timer < 12 else GOLD
            timer_t = self.font_lg.render(f"{int(math.ceil(room.puzzle_timer))}s", True, t_col)
            self.screen.blit(timer_t, timer_t.get_rect(center=(cx, 78)))
        elif room.room_type == "MINIGAME" and not room.cleared:
            if room.minigame_variant == "WHACK_MOLE":
                mt = self.font_md.render(f"WHACK SLIMES: {room.mole_score} / {room.mole_goal}", True, GOLD)
                sub_m = self.font_xs.render("Hit or stomp pop-up moles! (Golden Crown = +2!)", True, CYAN)
                self.screen.blit(mt, mt.get_rect(center=(cx, 50)))
                self.screen.blit(sub_m, sub_m.get_rect(center=(cx, 78)))
            elif room.minigame_variant == "COIN_RUSH":
                mt = self.font_xs.render("GOLD FEVER! GRAB COINS & DODGE RED BOMBS!", True, CYAN)
                tm = self.font_lg.render(f"{int(math.ceil(room.rush_timer))}s", True, GOLD if room.rush_timer > 4 else RED)
                self.screen.blit(mt, mt.get_rect(center=(cx, 46)))
                self.screen.blit(tm, tm.get_rect(center=(cx, 78)))
            elif room.minigame_variant == "ARCADE_GOAL":
                mt = self.font_md.render(f"ARCANE STRIKER  •  GOALS: {room.goal_score} / {room.goal_target}", True, GOLD)
                sub_m = self.font_xs.render("Hit or kick the glowing ball into the right GOAL!", True, CYAN)
                self.screen.blit(mt, mt.get_rect(center=(cx, 50)))
                self.screen.blit(sub_m, sub_m.get_rect(center=(cx, 78)))
            elif room.minigame_variant == "LASER_JUMPER":
                mt = self.font_xs.render("DODGE ROTATING LASERS & GRAB BONUS COINS!", True, CYAN)
                tm = self.font_lg.render(f"{int(math.ceil(room.sweeper_timer))}s", True, GOLD if room.sweeper_timer > 4 else GREEN)
                self.screen.blit(mt, mt.get_rect(center=(cx, 46)))
                self.screen.blit(tm, tm.get_rect(center=(cx, 78)))
        elif room.room_type == "MAZE" and not room.cleared:
            got = sum(1 for k in room.maze_keys if k["collected"])
            tot = len(room.maze_keys)
            kt = self.font_md.render(f"FIND GOLDEN KEYS: {got} / {tot}", True, GOLD)
            self.screen.blit(kt, kt.get_rect(center=(cx, 52)))
            sub_k = self.font_xs.render("Grab coins (whoever eats keeps!) & unlock Exit!", True, CYAN)
            self.screen.blit(sub_k, sub_k.get_rect(center=(cx, 78)))
        elif room.room_type == "VENDING":
            must_rev, _ = self._must_revive_before_leaving(room)
            ct = self.font_md.render("VENDING SHOP  •  [E / O / B] BUY", True, CYAN)
            self.screen.blit(ct, ct.get_rect(center=(cx, 52)))
            sub_v = "ALLY DOWN! Buy Revive at Machine!" if must_rev else "Heal, Revive & Upgrade   •   Walk to Exit"
            sh = self.font_xs.render(sub_v, True, RED if must_rev else GOLD)
            self.screen.blit(sh, sh.get_rect(center=(cx, 78)))
        elif room.cleared:
            must_rev, rev_msg = self._must_revive_before_leaving(room)
            if must_rev:
                ct = self.font_sm.render("ALLY DOWN! REVIVE BEFORE LEAVING!", True, RED)
                self.screen.blit(ct, ct.get_rect(center=(cx, 52)))
                sh = self.font_xs.render(rev_msg, True, GOLD)
                self.screen.blit(sh, sh.get_rect(center=(cx, 78)))
            else:
                ct = self.font_md.render("CLEAR!  WALK TO EXIT", True, GREEN)
                self.screen.blit(ct, ct.get_rect(center=(cx, 56)))
                if room.shrine_pos and not room.shrine_used:
                    sh = self.font_xs.render("Touch Shrine [E/O] for Blessing", True, PURPLE)
                    self.screen.blit(sh, sh.get_rect(center=(cx, 82)))
                elif room.vending_rect or room.merchant_pos:
                    sh = self.font_xs.render("[B] or [E/O] Buy Potions & Upgrades", True, CYAN)
                    self.screen.blit(sh, sh.get_rect(center=(cx, 82)))
        else:
            alive_cnt = sum(1 for e in room.enemies if e.alive)
            mt = self.font_md.render(f"{alive_cnt} FOES LEFT", True, RED)
            self.screen.blit(mt, mt.get_rect(center=(cx, 52)))

        # Live Team Combo badge
        if self.combo_count >= 2:
            cb = self.font_sm.render(f"COMBO x{self.combo_count}", True, GOLD)
            self.screen.blit(cb, cb.get_rect(center=(cx, 92)))

    def _draw_bottom_bar(self):
        y = SCREEN_H - BOTTOM_BAR_H
        pygame.draw.rect(self.screen, PANEL_BG, (0, y, SCREEN_W, BOTTOM_BAR_H))
        pygame.draw.line(self.screen, PANEL_BORDER, (0, y), (SCREEN_W, y), 2)

        bgm_st = "OFF" if self.sound.bgm_muted else f"{int(round(self.sound.bgm_volume * 100))}%"
        t1 = self.font_xs.render("P1: WASD  [Q/C] Dash  [F] Atk  [G/H] Skill  [E] Act  [R] Heal  [T] MP", True, P1_COLOR)
        t2 = self.font_xs.render(f"P2: Arrows  [P//] Dash  [J] Atk  [K/L] Skill  [O] Act  [U] Heal  [I] MP   |   [F5] Save  [ESC] Settings  [M] BGM:{bgm_st}", True, P2_COLOR)
        self.screen.blit(t1, (18, y + 6))
        self.screen.blit(t2, (18, y + 25))

    def _draw_shop_overlay(self):
        # Dim background
        dim = pygame.Surface((SCREEN_W, SCREEN_H), pygame.SRCALPHA)
        dim.fill((0, 0, 0, 175))
        self.screen.blit(dim, (0, 0))

        panel = pygame.Rect(74, 108, SCREEN_W - 148, 536)
        pygame.draw.rect(self.screen, PANEL_BG, panel, border_radius=18)
        accent = CYAN if self.shop_mode == "VENDING" else ORANGE
        pygame.draw.rect(self.screen, accent, panel, 3, border_radius=18)

        title_txt = "VENDING MACHINE  •  POTIONS & UPGRADES" if self.shop_mode == "VENDING" else "MYSTERIOUS DEALER"
        t = self.font_lg.render(title_txt, True, accent)
        self.screen.blit(t, t.get_rect(center=(panel.centerx, panel.y + 30)))

        # Center divider line between P1 Shop & P2 Shop
        pygame.draw.line(self.screen, PANEL_BORDER, (panel.centerx, panel.y + 58), (panel.centerx, panel.bottom - 54), 2)

        items = VENDING_ITEMS if self.shop_mode == "VENDING" else MERCHANT_ITEMS
        col_w = (panel.w - 72) // 2
        row_pitch = 78 if len(items) <= 4 else 58
        row_h = 68 if len(items) <= 4 else 48

        for p_idx, p in enumerate(self.players):
            col_x = panel.x + 24 + p_idx * (col_w + 24)
            p_col = P1_COLOR if p_idx == 0 else P2_COLOR

            # Player Header Banner
            hdr_rect = pygame.Rect(col_x, panel.y + 58, col_w, 44)
            pygame.draw.rect(self.screen, (30, 35, 52), hdr_rect, border_radius=10)
            pygame.draw.rect(self.screen, p_col, hdr_rect, 2, border_radius=10)

            p_name = self.font_md.render(f"{p.label} {p.class_name}", True, p_col)
            p_gold = self.font_md.render(f"{p.coins}G", True, GOLD)
            ctrl_lbl = "[W/S]  [F] Buy" if p_idx == 0 else "[↑/↓]  [J] Buy"
            p_ctrl = self.font_xs.render(ctrl_lbl, True, GRAY)

            self.screen.blit(p_name, (hdr_rect.x + 14, hdr_rect.y + 9))
            self.screen.blit(p_ctrl, p_ctrl.get_rect(center=(hdr_rect.centerx + 16, hdr_rect.centery)))
            self.screen.blit(p_gold, p_gold.get_rect(topright=(hdr_rect.right - 14, hdr_rect.y + 9)))

            # Independent item list for this player!
            for i, item in enumerate(items):
                row = pygame.Rect(col_x, panel.y + 116 + i * row_pitch, col_w, row_h)
                self.ui_rects[f"shop_p{p_idx}_item_{i}"] = row
                selected = (i == self.shop_cursors[p_idx])
                cur_cost = self._get_shop_item_cost(p, item)
                buys = p.shop_buys.get(item["id"], 0)
                affordable = p.coins >= cur_cost

                bg = (42, 48, 70) if selected else (26, 30, 44)
                pygame.draw.rect(self.screen, bg, row, border_radius=12)
                pygame.draw.rect(self.screen, p_col if selected else PANEL_BORDER, row, 3 if selected else 1, border_radius=12)

                nm_font = self.font_md if len(items) <= 4 else self.font_sm
                ds_font = self.font_sm if len(items) <= 4 else self.font_xs
                title_label = f"{item['name']}  (+{buys})" if buys > 0 else item["name"]
                nm = nm_font.render(title_label, True, item["color"] if affordable else GRAY)
                ds = ds_font.render(item["desc"], True, WHITE if affordable else GRAY)
                pr = self.font_lg.render(f"{cur_cost}G", True, GOLD if affordable else RED)

                self.screen.blit(nm, (row.x + 16, row.y + (9 if len(items) <= 4 else 4)))
                self.screen.blit(ds, (row.x + 16, row.y + (36 if len(items) <= 4 else 24)))
                self.screen.blit(pr, pr.get_rect(midright=(row.right - 16, row.centery)))

            # Individual purchase feedback per player
            if self.shop_feedback_timers[p_idx] > 0:
                fb = self.font_sm.render(self.shop_feedbacks[p_idx], True, p_col)
                self.screen.blit(fb, fb.get_rect(center=(col_x + col_w // 2, panel.bottom - 62)))

        # Close button
        close_btn = pygame.Rect(panel.centerx - 95, panel.bottom - 44, 190, 34)
        pygame.draw.rect(self.screen, RED, close_btn, border_radius=8)
        ct = self.font_sm.render("DONE  [SPACE / ESC]", True, WHITE)
        self.screen.blit(ct, ct.get_rect(center=close_btn.center))
        self.ui_rects["shop_close"] = close_btn

    def _draw_mvp_crown_badge(self, cx, cy, label="MVP"):
        """Draw a gleaming golden vector crown + MVP ribbon pill (no missing emoji glyphs!)."""
        txt = self.font_xs.render(label, True, BLACK)
        pw = max(112, txt.get_width() + 50)
        pill = pygame.Rect(cx - pw // 2, cy - 13, pw, 26)
        pygame.draw.rect(self.screen, GOLD, pill, border_radius=13)
        pygame.draw.rect(self.screen, WHITE, pill, 2, border_radius=13)
        # Mini 3-peak royal crown on left of pill
        kx, ky = pill.x + 20, pill.centery + 4
        crown_pts = [(kx - 9, ky), (kx - 10, ky - 9), (kx - 4, ky - 4), (kx, ky - 11), (kx + 4, ky - 4), (kx + 10, ky - 9), (kx + 9, ky)]
        pygame.draw.polygon(self.screen, (42, 28, 12), crown_pts)
        self.screen.blit(txt, txt.get_rect(center=(pill.centerx + 11, pill.centery)))

    def _get_mvp_winner_indices(self):
        if len(self.players) < 2:
            return {0}
        s0, s1 = self.players[0].mvp_score, self.players[1].mvp_score
        if s0 > s1:
            return {0}
        elif s1 > s0:
            return {1}
        return {0, 1}

    def _draw_level_clear(self):
        """Dedicated Stage/Floor Clear celebration screen shown after defeating Floors 1-4 Bosses (no MVP here; MVP is final-only!)."""
        draw_menu_backdrop(self.screen, self.time_sec, theme_level=self.current_level)
        card = pygame.Rect(160, 78, SCREEN_W - 320, 604)
        pygame.draw.rect(self.screen, PANEL_BG, card, border_radius=20)
        pygame.draw.rect(self.screen, GOLD, card, 3, border_radius=20)

        cur_cfg = LEVEL_CONFIGS[self.current_level]
        nxt_lvl = min(5, self.current_level + 1)
        nxt_cfg = LEVEL_CONFIGS[nxt_lvl]

        # Celebration Header
        badge = pygame.Rect(card.centerx - 175, card.y + 20, 350, 32)
        pygame.draw.rect(self.screen, (36, 86, 58), badge, border_radius=16)
        pygame.draw.rect(self.screen, GREEN, badge, 2, border_radius=16)
        bt_top = self.font_sm.render(f"{cur_cfg['boss_name'].upper()} DEFEATED!", True, GREEN)
        self.screen.blit(bt_top, bt_top.get_rect(center=badge.center))

        hdr = self.font_xl.render(f"FLOOR {self.current_level} CLEARED!", True, GOLD)
        self.screen.blit(hdr, hdr.get_rect(center=(card.centerx, card.y + 84)))

        # Side-by-side Hero Status Cards (clean HP/MP/Coins/ATK/DEF summary — MVP saved for the grand finale!)
        for idx, p in enumerate(self.players):
            hx = card.centerx - 196 + idx * 392
            pcol = P1_COLOR if idx == 0 else P2_COLOR
            pbox = pygame.Rect(hx - 172, card.y + 128, 344, 244)
            pygame.draw.rect(self.screen, (24, 28, 42), pbox, border_radius=16)
            pygame.draw.rect(self.screen, pcol, pbox, 2, border_radius=16)

            draw_character_figure(
                self.screen, hx, pbox.y + 72, p.class_name,
                facing=(1 if idx == 0 else -1, 0),
                walk_phase=self.time_sec * 5.0 + idx,
                scale=1.42, downed=p.downed, player_index=idx, time_sec=self.time_sec
            )
            nm = self.font_md.render(f"{p.label} {p.class_name}", True, pcol)
            self.screen.blit(nm, nm.get_rect(center=(hx, pbox.y + 132)))

            st1 = self.font_xs.render(f"Wallet: {p.coins}G   •   ATK: {p.atk}   •   DEF: {p.defense}", True, GOLD)
            self.screen.blit(st1, st1.get_rect(center=(hx, pbox.y + 160)))
            self._draw_bar(pbox.x + 28, pbox.y + 184, pbox.w - 56, 16, p.hp, p.max_hp, RED, f"HP {int(p.hp)}/{p.max_hp}")
            self._draw_bar(pbox.x + 28, pbox.y + 208, pbox.w - 56, 16, p.mp, p.max_mp, BLUE, f"MP {int(p.mp)}/{p.max_mp}")

        # Next Floor Teaser Card
        next_box = pygame.Rect(card.x + 74, card.y + 394, card.w - 148, 82)
        pygame.draw.rect(self.screen, (28, 24, 46), next_box, border_radius=14)
        pygame.draw.rect(self.screen, PURPLE, next_box, 2, border_radius=14)
        nt1 = self.font_md.render(f"NEXT STAGE  •  {nxt_cfg['title']}", True, CYAN)
        nt2 = self.font_sm.render(f"Rooms: {nxt_cfg['total_rooms']}   •   Guardian Boss: {nxt_cfg['boss_name']}", True, WHITE)
        self.screen.blit(nt1, nt1.get_rect(center=(next_box.centerx, next_box.y + 26)))
        self.screen.blit(nt2, nt2.get_rect(center=(next_box.centerx, next_box.y + 54)))

        # Continue to Next Floor Button
        btn = pygame.Rect(card.centerx - 175, card.y + 498, 350, 60)
        pygame.draw.rect(self.screen, GREEN, btn, border_radius=14)
        pygame.draw.rect(self.screen, WHITE, btn, 2, border_radius=14)
        gt = self.font_lg.render(f"ENTER FLOOR {nxt_lvl}  [SPACE]", True, BLACK)
        self.screen.blit(gt, gt.get_rect(center=btn.center))
        self.ui_rects["level_clear_next"] = btn

    def _draw_end_screen(self, victory):
        draw_menu_backdrop(self.screen, self.time_sec, theme_level=2 if victory else 4)
        card = pygame.Rect(170, 92, SCREEN_W - 340, 576)
        pygame.draw.rect(self.screen, PANEL_BG, card, border_radius=18)
        border = GOLD if victory else RED
        pygame.draw.rect(self.screen, border, card, 3, border_radius=18)

        hdr_txt = "VICTORY! YOU ESCAPED THE DUNGEON!" if victory else "GAME OVER - BOTH HEROES FALLEN"
        hdr = self.font_lg.render(hdr_txt, True, border)
        self.screen.blit(hdr, hdr.get_rect(center=(card.centerx, card.y + 48)))

        mvp_set = self._get_mvp_winner_indices()
        mvp_lbl = "CO-MVP" if len(mvp_set) == 2 else "MATCH MVP"
        mvp_names = " & ".join(f"{self.players[i].label} {self.players[i].class_name}" for i in sorted(mvp_set))
        sub_txt = f"MVP: {mvp_names}!" if victory else f"Reached Floor {self.current_level}/5   •   MVP: {mvp_names}"
        sub = self.font_md.render(sub_txt, True, GOLD if victory else WHITE)
        self.screen.blit(sub, sub.get_rect(center=(card.centerx, card.y + 88)))

        # Draw both heroes with MVP Crown & full match stats!
        for idx, p in enumerate(self.players):
            hx = card.centerx - 190 + idx * 380
            is_mvp = idx in mvp_set
            pcol = P1_COLOR if idx == 0 else P2_COLOR
            pbox = pygame.Rect(hx - 164, card.y + 132, 328, 224)
            pygame.draw.rect(self.screen, (32, 36, 56) if is_mvp else (24, 28, 42), pbox, border_radius=16)
            pygame.draw.rect(self.screen, GOLD if is_mvp else pcol, pbox, 3 if is_mvp else 2, border_radius=16)

            if is_mvp:
                self._draw_mvp_crown_badge(hx, pbox.top - 2, mvp_lbl)

            draw_character_figure(
                self.screen, hx, pbox.y + 76, p.class_name, facing=(1, 0),
                walk_phase=self.time_sec * 4.0 if victory else 0.0,
                scale=1.45, downed=(not victory), player_index=idx, time_sec=self.time_sec
            )
            lbl = self.font_md.render(f"{p.label} {p.class_name}  ({p.mvp_score} pts)", True, GOLD if is_mvp else WHITE)
            self.screen.blit(lbl, lbl.get_rect(center=(hx, pbox.y + 144)))
            st_line = self.font_xs.render(
                f"DMG:{p.mvp_damage}  •  Kills:{p.mvp_kills}  •  Puzzles:{p.mvp_puzzles}  •  Rev:{p.mvp_revives}",
                True, CYAN
            )
            self.screen.blit(st_line, st_line.get_rect(center=(hx, pbox.y + 174)))
            st_coin = self.font_xs.render(f"Gold Collected: {p.mvp_coins}G   (Wallet: {p.coins}G)", True, GOLD)
            self.screen.blit(st_coin, st_coin.get_rect(center=(hx, pbox.y + 198)))

        summary = f"Floor Reached: {self.current_level}/5   |   Rooms Cleared: {self.rooms_cleared_total}   |   Total Foes Defeated: {self.enemies_defeated}"
        st = self.font_sm.render(summary, True, CYAN)
        self.screen.blit(st, st.get_rect(center=(card.centerx, card.y + 392)))

        btn = pygame.Rect(card.centerx - 165, card.y + 436, 330, 58)
        pygame.draw.rect(self.screen, GREEN, btn, border_radius=14)
        pygame.draw.rect(self.screen, WHITE, btn, 2, border_radius=14)
        bt = self.font_lg.render("PLAY AGAIN [ENTER]", True, BLACK)
        self.screen.blit(bt, bt.get_rect(center=btn.center))
        self.ui_rects["end_replay"] = btn

    # ------------------------------------------------------------------
    # Drawing Helpers
    # ------------------------------------------------------------------
    def _draw_bar(self, x, y, w, h, cur, mx, color, text):
        pygame.draw.rect(self.screen, (18, 20, 28), (x, y, w, h), border_radius=4)
        ratio = max(0.0, min(1.0, cur / max(1, mx)))
        if ratio > 0:
            pygame.draw.rect(self.screen, color, (x, y, int(w * ratio), h), border_radius=4)
        pygame.draw.rect(self.screen, (92, 98, 120), (x, y, w, h), 1, border_radius=4)
        t_sh = self.font_xs.render(text, True, (12, 14, 22))
        t = self.font_xs.render(text, True, WHITE)
        tr = t.get_rect(center=(x + w // 2, y + h // 2))
        self.screen.blit(t_sh, (tr.x + 1, tr.y + 1))
        self.screen.blit(t, tr)

    def _draw_wrapped(self, text, x, y, max_w, font, color):
        words = text.split(" ")
        line = ""
        cy = y
        for w in words:
            test = (line + " " + w).strip()
            if font.size(test)[0] <= max_w:
                line = test
            else:
                self.screen.blit(font.render(line, True, color), (x, cy))
                cy += 17
                line = w
        if line:
            self.screen.blit(font.render(line, True, color), (x, cy))


if __name__ == "__main__":
    Game().run()
