"""
rooms.py
Implements all 6 Room Types (Puzzle, Monster, Boss, Rest, Merchant, Vending Machine),
3 cooperative puzzle mechanics, floor spike traps (Level 3+), and the 5-Level
DungeonFloor generator matching Proposal Sections 5, 6, 7, and 10.
"""

import math
import random
import pygame
from settings import (
    ARENA_RECT, LEVEL_CONFIGS, ROOM_LABELS, ROOM_COLORS,
    WHITE, BLACK, GRAY, GOLD, RED, GREEN, BLUE, CYAN, PURPLE, ORANGE,
    P1_COLOR, P2_COLOR,
)
from entities import AreaEffect, DroppedItem, FloatingText, Particle
from enemies import Enemy, Boss
from sprites import (
    draw_exit_door, draw_vending_machine, draw_merchant_npc, draw_healing_fountain,
    draw_treasure_chest, draw_explosive_barrel, draw_speed_pad,
    draw_golden_key, draw_maze_wall, draw_shrine_altar, get_dungeon_tile,
    STAGE10_COLORS, STAGE10_COLOR_RGB,
)


# 12 Signature Cooperative Puzzles — evenly distributed (2+2+2+3+3 = 12 across Floors 1-5)
# so EVERY SINGLE PUZZLE is 100% guaranteed to be played once before Level 5 ends with ZERO repeats!
ALL_PUZZLE_VARIANTS = [
    "FIREWATER_MAZE",
    "TRAP_FORTRESS",
    "VAULT_RESCUE",
    "BOULDER_GAUNTLET",
    "RIVER_SWAP",
    "LAVA_BRIDGES",
    "BULB_ORDER",
    "COLOR_PREVIEW",
    "PRISM_SPLIT",
    "RICOCHET_CANNON",
    "CONSTELLATION",
    "ICE_CRATES",
]

ALL_MINIGAME_VARIANTS = [
    "WHACK_MOLE",
    "COIN_RUSH",
    "ARCADE_GOAL",
    "LASER_JUMPER",
]


class MoleTarget:
    """Pop-up dungeon mole / golden slime for the WHACK_MOLE arcade mini-game (auto-aimable!)."""

    def __init__(self, burrow_idx, x, y, golden=False, duration=1.85):
        self.burrow_idx = burrow_idx
        self.x = float(x)
        self.y = float(y)
        self.radius = 26
        self.golden = golden
        self.timer = duration
        self.max_timer = duration
        self.alive = True


class ArcaneBall:
    """Bouncy glowing energy ball for the ARCADE_GOAL soccer mini-game (auto-aimable!)."""

    def __init__(self, x, y):
        self.x = float(x)
        self.y = float(y)
        self.vx = 0.0
        self.vy = 0.0
        self.radius = 22
        self.alive = True
        self.last_hitter = None


class PuzzleTarget:
    """Floating crystal bullseye target for the TARGET_ORBS shooting/slashing puzzle."""

    def __init__(self, x, y, vx=0.0, phase=0.0):
        self.x = float(x)
        self.y = float(y)
        self.base_y = float(y)
        self.vx = float(vx)
        self.phase = phase
        self.radius = 22
        self.alive = True

    def update(self, dt, time_acc, arena_rect):
        if not self.alive:
            return
        ax, ay, aw, ah = arena_rect
        self.x += self.vx * dt
        if self.x < ax + 110:
            self.x = ax + 110
            self.vx = abs(self.vx)
        elif self.x > ax + aw - 110:
            self.x = ax + aw - 110
            self.vx = -abs(self.vx)
        self.y = self.base_y + math.sin(time_acc * 3.2 + self.phase) * 22.0

    def shatter(self, sound, floating_texts, particles):
        if not self.alive:
            return
        self.alive = False
        sound.play("coin")
        floating_texts.append(FloatingText(self.x, self.y - 24, "TARGET HIT!", CYAN, 0.8))
        for _ in range(14):
            ang = random.uniform(0, math.tau)
            spd = random.uniform(60, 170)
            particles.append(Particle(self.x, self.y, math.cos(ang) * spd, math.sin(ang) * spd, CYAN, 4, 0.4))

    def draw(self, surface):
        if not self.alive:
            return
        cx, cy = int(self.x), int(self.y)
        pygame.draw.circle(surface, (42, 72, 116), (cx, cy), self.radius)
        pygame.draw.circle(surface, CYAN, (cx, cy), self.radius, 3)
        pygame.draw.circle(surface, WHITE, (cx, cy), 13, 2)
        pygame.draw.circle(surface, GOLD, (cx, cy), 6)


class TreasureChest:
    """Smashable dungeon treasure chest that bursts into coins and powerup orbs!"""

    def __init__(self, x, y):
        self.x = float(x)
        self.y = float(y)
        self.radius = 22
        self.hp = 2
        self.opened = False
        self.hit_flash = 0.0

    def hit(self, level, sound, floating_texts, particles, drops):
        if self.opened:
            return False
        self.hp -= 1
        self.hit_flash = 0.16
        if self.hp > 0:
            sound.play("hit_enemy")
            return False
        self.opened = True
        sound.play("coin")
        each_val = 4 + level
        for ox, oy in ((-22, 6), (0, -8), (22, 6)):
            drops.append(DroppedItem(self.x + ox, self.y + oy, "coin", each_val))
        floating_texts.append(FloatingText(self.x, self.y - 24, "CHEST! COINS!", GOLD, 1.0))
        for _ in range(16):
            ang = random.uniform(0, math.tau)
            spd = random.uniform(60, 175)
            particles.append(Particle(self.x, self.y, math.cos(ang) * spd, math.sin(ang) * spd, GOLD, 4, 0.45))
        return True


class ExplosiveBarrel:
    """Red powder barrel: hit once to ignite a short fuse, then KABOOM AoE blast!"""

    def __init__(self, x, y):
        self.x = float(x)
        self.y = float(y)
        self.radius = 19
        self.fuse_timer = 0.0
        self.exploded = False

    def ignite(self, sound, floating_texts):
        if self.exploded or self.fuse_timer > 0:
            return
        self.fuse_timer = 0.36
        sound.play("switch")
        floating_texts.append(FloatingText(self.x, self.y - 24, "!", ORANGE, 0.45))

    def update(self, dt, level, sound, area_effects, particles, other_barrels, floating_texts):
        if self.exploded or self.fuse_timer <= 0:
            return False
        self.fuse_timer -= dt
        if self.fuse_timer <= 0:
            self.exploded = True
            sound.play("explode")
            dmg = 48 + level * 14
            area_effects.append(AreaEffect(self.x, self.y, 114, dmg, "player", ORANGE, duration=0.34, kind="meteor"))
            floating_texts.append(FloatingText(self.x, self.y - 28, "BOOM!", ORANGE, 1.0))
            for _ in range(24):
                ang = random.uniform(0, math.tau)
                spd = random.uniform(80, 240)
                col = GOLD if random.random() < 0.45 else ORANGE
                particles.append(Particle(self.x, self.y, math.cos(ang) * spd, math.sin(ang) * spd, col, 5, 0.48))
            # Chain-ignite nearby barrels!
            for ob in other_barrels:
                if ob is not self and not ob.exploded and math.hypot(ob.x - self.x, ob.y - self.y) <= 135:
                    ob.ignite(sound, floating_texts)
            return True
        return False


class SpikeTrap:
    """Timed floor spike trap active in Level 3+ Monster and Boss rooms."""

    def __init__(self, x, y, w=54, h=54, phase_offset=0.0):
        self.rect = pygame.Rect(int(x), int(y), w, h)
        self.timer = phase_offset % 4.5
        self.state = "SAFE"  # SAFE (0..2.4), WARN (2.4..3.2), ACTIVE (3.2..4.5)

    def update(self, dt, players, sound, floating_texts):
        self.timer = (self.timer + dt) % 4.5
        prev = self.state
        if self.timer < 2.4:
            self.state = "SAFE"
        elif self.timer < 3.2:
            self.state = "WARN"
        else:
            self.state = "ACTIVE"
            if prev != "ACTIVE":
                sound.play("trap")

        if self.state == "ACTIVE":
            for p in players:
                if p.alive and self.rect.collidepoint(p.x, p.y):
                    p.take_damage(12, sound, floating_texts)

    def draw(self, surface):
        tile_key = "spikes_off" if self.state == "SAFE" else ("spikes_warn" if self.state == "WARN" else "spikes_on")
        img = get_dungeon_tile(tile_key, (self.rect.w, self.rect.h), keep_aspect=False)
        if img is not None:
            surface.blit(img, self.rect.topleft)
            border_c = (72, 76, 94) if self.state == "SAFE" else (ORANGE if self.state == "WARN" else RED)
            pygame.draw.rect(surface, border_c, self.rect, 2, border_radius=5)
            return

        if self.state == "SAFE":
            pygame.draw.rect(surface, (42, 42, 54), self.rect, border_radius=5)
            pygame.draw.rect(surface, (68, 68, 84), self.rect, 2, border_radius=5)
            for ox in (14, 27, 40):
                for oy in (14, 27, 40):
                    pygame.draw.circle(surface, (24, 24, 32), (self.rect.x + ox, self.rect.y + oy), 3)
        elif self.state == "WARN":
            pygame.draw.rect(surface, (92, 58, 34), self.rect, border_radius=5)
            pygame.draw.rect(surface, ORANGE, self.rect, 2, border_radius=5)
            for ox in (14, 27, 40):
                for oy in (14, 27, 40):
                    pygame.draw.circle(surface, GOLD, (self.rect.x + ox, self.rect.y + oy), 4)
        else:
            pygame.draw.rect(surface, (112, 34, 42), self.rect, border_radius=5)
            pygame.draw.rect(surface, RED, self.rect, 2, border_radius=5)
            for ox in (14, 27, 40):
                for oy in (14, 27, 40):
                    sx, sy = self.rect.x + ox, self.rect.y + oy
                    pygame.draw.polygon(surface, (230, 232, 242), [(sx, sy - 7), (sx - 4, sy + 4), (sx + 4, sy + 4)])


class Crate:
    """Pushable pixel-art wooden crate for Sokoban & Ice-Slide puzzles."""

    def __init__(self, x, y, size=46):
        self.start_x = float(x)
        self.start_y = float(y)
        self.x = float(x)
        self.y = float(y)
        self.vx = 0.0
        self.vy = 0.0
        self.size = size

    def reset(self):
        self.x = self.start_x
        self.y = self.start_y
        self.vx = 0.0
        self.vy = 0.0

    @property
    def rect(self):
        return pygame.Rect(int(self.x - self.size // 2), int(self.y - self.size // 2), self.size, self.size)

    def push(self, dx, dy, arena_rect, other_crates, wall_rects=None):
        ax, ay, aw, ah = arena_rect
        half = self.size // 2
        nx = max(ax + half + 60, min(ax + aw - half - 60, self.x + dx))
        ny = max(ay + half + 60, min(ay + ah - half - 60, self.y + dy))
        test = pygame.Rect(int(nx - half), int(ny - half), self.size, self.size)
        for oc in other_crates:
            if oc is not self and test.colliderect(oc.rect):
                self.vx = 0.0
                self.vy = 0.0
                return False
        if wall_rects:
            for wr in wall_rects:
                if test.colliderect(wr):
                    self.vx = 0.0
                    self.vy = 0.0
                    return False
        moved = (abs(nx - self.x) > 0.05 or abs(ny - self.y) > 0.05)
        if not moved:
            self.vx = 0.0
            self.vy = 0.0
        self.x, self.y = nx, ny
        return moved

    def push_from_player(self, p, arena_rect, other_crates, wall_rects=None):
        # Use the actual movement direction, not the radial contact vector.
        if not p.alive or not p.is_moving:
            return False
        dx, dy = self.x - p.x, self.y - p.y
        fx, fy = p.dash_dir if p.dash_timer > 0 else p.facing
        if abs(fx) >= abs(fy):
            ux, uy = (1 if fx > 0 else -1), 0
        else:
            ux, uy = 0, (1 if fy > 0 else -1)
        along = dx * ux + dy * uy
        across = abs(dx * uy - dy * ux)
        reach = p.radius + self.size * 0.56
        if along <= 0 or along >= reach or across >= self.size / 2 + p.radius * 0.65:
            return False
        push = (reach - along) * 1.35
        return self.push(ux * push, uy * push, arena_rect, other_crates, wall_rects)

    def draw(self, surface, on_target=False):
        r = self.rect
        img = get_dungeon_tile("crate", (self.size, self.size), keep_aspect=False)
        if img is not None:
            if on_target:
                glow = pygame.Surface((self.size + 12, self.size + 12), pygame.SRCALPHA)
                pygame.draw.rect(glow, (80, 235, 145, 95), glow.get_rect(), border_radius=8)
                surface.blit(glow, (r.x - 6, r.y - 6))
            surface.blit(img, r.topleft)
            if on_target:
                pygame.draw.rect(surface, GREEN, r, 3, border_radius=5)
            return

        fill = (164, 124, 62) if not on_target else (94, 186, 118)
        border = (218, 174, 96) if not on_target else GOLD
        pygame.draw.rect(surface, fill, r, border_radius=6)
        pygame.draw.rect(surface, border, r, 3, border_radius=6)
        pygame.draw.line(surface, (96, 66, 32), r.topleft, r.bottomright, 2)
        pygame.draw.line(surface, (96, 66, 32), r.topright, r.bottomleft, 2)


class Room:
    """Represents one room inside a dungeon floor."""

    def __init__(self, room_id, room_type, level, revealed=True, puzzle_variant=None, minigame_variant=None):
        self.room_id = room_id
        self.room_type = room_type  # PUZZLE, MONSTER, BOSS, REST, MERCHANT, VENDING, MINIGAME
        self.level = level
        self.revealed = revealed
        self.visited = False
        self.cleared = False
        self.minigame_variant = minigame_variant

        ax, ay, aw, ah = ARENA_RECT
        self.exit_rect = pygame.Rect(ax + aw // 2 - 74, ay + 6, 148, 34)

        # Combat entities & interactive arcade props
        self.enemies = []
        self.boss = None
        self.traps = []
        self.drops = []
        self.chests = []
        self.barrels = []
        self.speed_pads = []
        self.just_exploded = False

        # Puzzle state (6 varied, casual, forgiving cooperative puzzles!)
        self.puzzle_variant = puzzle_variant
        self.puzzle_timer = 75.0
        self.puzzle_time_acc = 0.0
        self.puzzle_failed = False
        self.crates = []
        self.crate_targets = []
        self.seq_switches = []
        self.seq_next = 1
        self.coop_plates = []
        self.coop_gate_rect = None
        self.coop_gate_open_timer = 0.0
        self.coop_crystals = []
        self.sync_rings = []
        self.sync_progress = 0.0
        self.puzzle_targets = []
        self.light_tiles = []
        self.teleporters = []      # [{"ax", "ay", "bx", "by", "tile", "col"}]
        self.tp_cooldowns = [0.0, 0.0]
        self.color_switches = []   # [{"x", "y", "color", "pressed"}]
        self.color_gates = []      # [{"rect", "color", "open"}]
        self.gate_keys = []        # [{"x", "y", "color", "collected"}]
        self.ice_rect = None

        # New diverse puzzle states: MIRROR_BEAM, COLOR_BREW, LAVA_BRIDGES, MEMORY_CHIMES
        self.mirror_emitter = None     # (x, y)
        self.mirror_receiver = None    # (x, y)
        self.mirrors = []              # [{"x", "y", "state": 0('/' ) or 1('\\'), "cd": 0.0, "inside": set()}]
        self.laser_points = []
        self.laser_hit_timer = 0.0

        self.brew_cauldron = None      # (x, y)
        self.brew_sources = []         # [{"x", "y", "name", "col", "tile"}]
        self.brew_recipe = []          # [{"name", "col"}, ...]
        self.brew_step = 0
        self.brew_carrying = [None, None]
        self.brew_liquid_col = PURPLE

        self.lava_rivers = []          # [pygame.Rect, ...]
        self.lava_bridges = []         # [{"rect", "open", "id"}]

        self.chime_pads = []           # [{"x", "y", "name", "col", "tile", "flash"}]
        self.chime_seq = []
        self.chime_round = 1
        self.chime_playback_idx = 0
        self.chime_playback_timer = 0.0
        self.chime_input_idx = 0
        self.chime_inside = set()

        # PRISM_SPLIT (Dual-color splitter mirror puzzle)
        self.splitter_pos = None       # (x, y)
        self.split_receivers = []      # [{"x", "y", "col", "hit"}]
        self.split_beams = []          # [(col, [(x, y), ...]), ...]
        self.split_hit_timer = 0.0

        # RICOCHET_CANNON (Rotating laser-sight bounce turret)
        self.cannon_pos = None         # (x, y)
        self.cannon_angles = [-52, -28, 0, 28, 52]
        self.cannon_idx = 2            # Starts aiming 0° straight up
        self.cannon_gears = []         # [{"x", "y", "dir", "inside", "cd"}]
        self.cannon_fire_pad = None    # {"x", "y", "inside", "cd"}
        self.cannon_balls = []         # [{"x", "y", "vx", "vy", "bounces", "alive"}]
        self.cannon_targets = []       # [{"x", "y", "alive"}]
        self.cannon_preview = []

        # CONSTELLATION (Live starlight laser constellation link)
        self.star_nodes = []           # [{"x", "y", "num", "lit"}]
        self.star_next = 1
        self.star_carrier = None       # player_index holding live starlight thread

        # Ported `new dungeon` Puzzle Mechanics (BULB_ORDER, COLOR_PREVIEW, VAULT_RESCUE, BOULDER_GAUNTLET, RIVER_SWAP)
        self.nd_switches = []          # [{"rect", "color", "color_key", "target", "hold", "label", "activated", "down"}]
        self.nd_target_seq = []        # ["red", "cyan", ...]
        self.nd_display_order = []     # ["blue", "red", ...]
        self.nd_lit_colors = []        # ["red", ...]
        self.nd_prev_touched = set()
        self.nd_preview_timer = 0.0
        self.nd_feedback = ""
        self.nd_feedback_timer = 0.0
        self.nd_rivers = []            # [pygame.Rect, ...]
        self.nd_bridges = []           # [{"rect", "color", "active", "label"}]
        self.nd_hazards = []           # [{"rect", "kind", "phase", "dmg", "hit_cd"}]
        self.nd_hidden_traps = []      # [{"trig", "spawn", "vx", "vy", "kind", "dmg", "cd", "shots"}]
        self.nd_teleporters = []       # [{"a", "b", "color", "tile", "id", "active", "one_way", "label", "cd"}]
        self.custom_spawns = None      # Optional [(x1, y1), (x2, y2)] for split-lane co-op mazes!

        # Arcade Mini-Games state (WHACK_MOLE, COIN_RUSH, ARCADE_GOAL, LASER_JUMPER)
        self.mole_burrows = []         # [(x, y), ...]
        self.moles = []                # [MoleTarget, ...]
        self.mole_score = 0
        self.mole_goal = 10
        self.mole_spawn_cd = 0.25

        self.rush_timer = 14.0
        self.rush_coin_cd = 0.35
        self.rush_bomb_cd = 0.90
        self.rush_bombs = []           # [{"x", "y", "fuse", "max_fuse", "radius"}]

        self.goal_ball = None          # ArcaneBall
        self.goal_rect = None          # pygame.Rect on East wall
        self.goal_keeper = None        # {"x", "y", "vy", "w", "h"}
        self.goal_score = 0
        self.goal_target = 3

        self.sweeper_timer = 12.0
        self.sweeper_angle = 0.0
        self.sweeper_coin_cd = 0.85
        self.sweeper_zap_cd = [0.0, 0.0]

        # Safe / Shop / Maze / Shrine room props
        self.fountain_pos = None
        self.fountain_used = False
        self.vending_rect = None
        self.merchant_pos = None
        self.shrine_pos = None
        self.shrine_used = False
        self.wall_rects = []
        self.maze_keys = []

        self._setup_room()

    def _setup_room(self):
        ax, ay, aw, ah = ARENA_RECT
        cx, cy = ax + aw // 2, ay + ah // 2

        if self.room_type == "PUZZLE":
            if self.puzzle_variant is None:
                self.puzzle_variant = random.choice(ALL_PUZZLE_VARIANTS)
            self._setup_puzzle(ax, ay, aw, ah, cx, cy)

        elif self.room_type == "MINIGAME":
            if self.minigame_variant is None:
                self.minigame_variant = random.choice(ALL_MINIGAME_VARIANTS)
            self._setup_minigame(ax, ay, aw, ah, cx, cy)

        elif self.room_type == "MONSTER":
            # Randomized tactical stone pillar layouts so battle arenas vary!
            pillar_layouts = [
                [],
                [pygame.Rect(cx - 190, cy - 26, 52, 52), pygame.Rect(cx + 138, cy - 26, 52, 52)],
                [pygame.Rect(cx - 210, cy - 110, 48, 48), pygame.Rect(cx + 162, cy - 110, 48, 48),
                 pygame.Rect(cx - 210, cy + 62, 48, 48), pygame.Rect(cx + 162, cy + 62, 48, 48)],
            ]
            self.wall_rects = random.choice(pillar_layouts)

            count = 3 + self.level
            pool = ["goblin", "skeleton", "slime"]
            if self.level >= 2:
                pool.append("magma_mage")
            if self.level >= 3:
                pool.append("shadow_knight")
            for i in range(count):
                for _ in range(12):
                    ex = random.randint(ax + 140, ax + aw - 120)
                    ey = random.randint(ay + 90, ay + ah - 120)
                    er = pygame.Rect(ex - 22, ey - 22, 44, 44)
                    if not any(er.colliderect(w) for w in self.wall_rects):
                        break
                self.enemies.append(Enemy(ex, ey, random.choice(pool), self.level))
            # Cleanly placed loot chest (guaranteed heal heart!) & 1 explosive barrel
            self.chests.append(TreasureChest(ax + 96, ay + 88))
            self.barrels.append(ExplosiveBarrel(cx, cy - 20))
            if LEVEL_CONFIGS[self.level]["has_traps"]:
                self._spawn_traps(ax, ay, aw, ah, 3 + self.level - 2)

        elif self.room_type == "MAZE":
            self._setup_maze(ax, ay, aw, ah, cx, cy)

        elif self.room_type == "TREASURE":
            # Secret Coin Vault: chests, scattered gold coins, and Vault Guards (no machine inside!)
            self.chests.append(TreasureChest(cx - 160, cy - 40))
            self.chests.append(TreasureChest(cx + 160, cy - 40))
            self.chests.append(TreasureChest(cx, ay + 96))
            for ox in (-90, -30, 30, 90):
                self.drops.append(DroppedItem(cx + ox, cy + 28, "coin", 4 + self.level))
            self.enemies.append(Enemy(cx - 210, cy - 20, "goblin", self.level))
            self.enemies.append(Enemy(cx + 210, cy - 20, "magma_mage" if self.level >= 2 else "skeleton", self.level))

        elif self.room_type == "SHRINE":
            self.shrine_pos = (cx, cy - 10)

        elif self.room_type == "BOSS":
            self.boss = Boss(cx, ay + 150, self.level)
            self.enemies.append(self.boss)
            self.chests.append(TreasureChest(ax + 186, ay + ah - 74))
            self.chests.append(TreasureChest(ax + aw - 186, ay + ah - 74))

            # Distinct tactical arena features matching each of the 5 unique Boss Scenes!
            if self.level == 1:
                # Stone Golem Colosseum: 4 symmetrical stone cover pillars + 2 flank speed pads
                self.wall_rects = [
                    pygame.Rect(cx - 214, cy - 114, 48, 48),
                    pygame.Rect(cx + 166, cy - 114, 48, 48),
                    pygame.Rect(cx - 214, cy + 66, 48, 48),
                    pygame.Rect(cx + 166, cy + 66, 48, 48),
                ]
                self.speed_pads = [
                    pygame.Rect(ax + 54, cy - 24, 54, 48),
                    pygame.Rect(ax + aw - 108, cy - 24, 54, 48),
                ]
            elif self.level == 2:
                # Crypt Warden's Soul Sanctum: Twin Soulfire Warp Portals to flank the Scythe Lord!
                self.teleporters = [
                    {
                        "ax": ax + 132, "ay": ay + ah - 118,
                        "bx": ax + aw - 132, "by": ay + 108,
                        "tile": "tp_cyan", "col": CYAN,
                    },
                    {
                        "ax": ax + aw - 132, "ay": ay + ah - 118,
                        "bx": ax + 132, "by": ay + 108,
                        "tile": "tp_cyan", "col": CYAN,
                    },
                ]
            elif self.level == 3:
                # Venom Queen's Webbed Lair: Volatile poison-clearing barrels + flank escape pads + web traps
                self.barrels = [
                    ExplosiveBarrel(cx - 196, cy - 10),
                    ExplosiveBarrel(cx + 196, cy - 10),
                ]
                self.speed_pads = [
                    pygame.Rect(ax + 68, cy - 24, 54, 48),
                    pygame.Rect(ax + aw - 122, cy - 24, 54, 48),
                ]
                self._spawn_traps(ax, ay, aw, ah, 2)
            elif self.level == 4:
                # Abyssal Warlord's Magma Forge: Obsidian anvil cover + 3 chain-explosive barrels + flame grates
                self.wall_rects = [
                    pygame.Rect(cx - 210, cy - 25, 50, 50),
                    pygame.Rect(cx + 160, cy - 25, 50, 50),
                ]
                self.barrels = [
                    ExplosiveBarrel(cx, cy + 44),
                    ExplosiveBarrel(cx - 150, ay + 112),
                    ExplosiveBarrel(cx + 150, ay + 112),
                ]
                self._spawn_traps(ax, ay, aw, ah, 3)
            else:
                # Shadow Dragon's Astral Void Throne: Void Warp Portals + Astral Turbo Pads + Star Barrels!
                self.teleporters = [
                    {
                        "ax": ax + 150, "ay": cy + 108,
                        "bx": ax + aw - 150, "by": cy - 108,
                        "tile": "tp_purple", "col": PURPLE,
                    },
                ]
                self.speed_pads = [
                    pygame.Rect(ax + 118, cy - 24, 54, 48),
                    pygame.Rect(ax + aw - 172, cy - 24, 54, 48),
                ]
                self.barrels = [
                    ExplosiveBarrel(cx - 185, cy + 48),
                    ExplosiveBarrel(cx + 185, cy + 48),
                ]

        elif self.room_type == "REST":
            self.fountain_pos = (cx, cy - 10)

        elif self.room_type == "MERCHANT":
            self.merchant_pos = (cx, cy - 25)

        elif self.room_type == "VENDING":
            # Dedicated standalone Vending Machine Shopping Stage (marked cleared upon entering, never before!)
            self.vending_rect = pygame.Rect(cx - 42, cy - 52, 84, 104)

    def _setup_maze(self, ax, ay, aw, ah, cx, cy):
        """
        Generate a randomized 7x3 wide-corridor stone maze with:
        - 1-2 Golden Keys hidden in deep alcoves to unlock the Exit Door
        - Scattered Gold Coins & Healing Heart along winding corridors
        - Built-in Vending Machine or Upgrade Dealer in the North Plaza!
        """
        cols, rows = 7, 3
        mz_x = ax
        mz_y = ay + 98
        mz_w = aw
        mz_h = ah - 182  # Leaves 98px North Plaza (Exit + Shop) and 84px South Entrance Hall
        cw = mz_w / cols
        ch = mz_h / rows
        wt = 14

        # Each cell tracks walls: [top, right, bottom, left]
        walls = [[[True, True, True, True] for _ in range(cols)] for _ in range(rows)]
        visited = [[False] * cols for _ in range(rows)]

        # Randomized DFS maze carver starting at South-Center entrance (col=3, row=2)
        stack = [(3, rows - 1)]
        visited[rows - 1][3] = True
        dirs = [(0, -1, 0, 2), (1, 0, 1, 3), (0, 1, 2, 0), (-1, 0, 3, 1)]
        while stack:
            c, r = stack[-1]
            neighbors = []
            for dc, dr, w_self, w_nb in dirs:
                nc, nr = c + dc, r + dr
                if 0 <= nc < cols and 0 <= nr < rows and not visited[nr][nc]:
                    neighbors.append((nc, nr, w_self, w_nb))
            if neighbors:
                nc, nr, w_self, w_nb = random.choice(neighbors)
                walls[r][c][w_self] = False
                walls[nr][nc][w_nb] = False
                visited[nr][nc] = True
                stack.append((nc, nr))
            else:
                stack.pop()

        # Knock down 2 extra random internal walls so players have fun loops & split routes
        for _ in range(2):
            rc = random.randint(0, cols - 2)
            rr = random.randint(0, rows - 1)
            walls[rr][rc][1] = False
            walls[rr][rc + 1][3] = False

        # Open South Entrance gate at (3, rows-1) and North Plaza exit gate at (3, 0)
        walls[rows - 1][3][2] = False
        exit_col = random.choice([2, 3, 4])
        walls[0][exit_col][0] = False

        # Convert active grid walls into merged pygame.Rect stone obstacles
        self.wall_rects = []
        # Horizontal wall segments (rows + 1 boundaries)
        for r in range(rows + 1):
            wy = int(round(mz_y + r * ch - wt // 2))
            for c in range(cols):
                has_w = walls[r][c][0] if r < rows else walls[rows - 1][c][2]
                if has_w:
                    wx = int(round(mz_x + c * cw - wt // 2))
                    ww = int(round(cw + wt))
                    self.wall_rects.append(pygame.Rect(wx, wy, ww, wt))

        # Internal vertical wall segments (skip outer left c=0 and outer right c=cols)
        for r in range(rows):
            wy = int(round(mz_y + r * ch - wt // 2))
            wh = int(round(ch + wt))
            for c in range(1, cols):
                if walls[r][c][3]:
                    wx = int(round(mz_x + c * cw - wt // 2))
                    self.wall_rects.append(pygame.Rect(wx, wy, wt, wh))

        # BFS distances from entrance (3, rows-1) to place Keys in deep maze pockets!
        dist_map = {(3, rows - 1): 0}
        queue = [(3, rows - 1)]
        while queue:
            c, r = queue.pop(0)
            d = dist_map[(c, r)]
            for dc, dr, w_self, _ in dirs:
                nc, nr = c + dc, r + dr
                if 0 <= nc < cols and 0 <= nr < rows and not walls[r][c][w_self]:
                    if (nc, nr) not in dist_map:
                        dist_map[(nc, nr)] = d + 1
                        queue.append((nc, nr))

        def cell_center(c, r):
            return (mz_x + (c + 0.5) * cw, mz_y + (r + 0.5) * ch)

        # Pick 1 key on Lv1, 2 keys on Lv2+ (split left wing & right wing!)
        sorted_cells = sorted(dist_map.keys(), key=lambda cr: dist_map[cr], reverse=True)
        key_count = 1 if self.level == 1 else 2
        key_cells = []
        if key_count == 1:
            key_cells.append(sorted_cells[0])
        else:
            left_far = [cr for cr in sorted_cells if cr[0] <= 2]
            right_far = [cr for cr in sorted_cells if cr[0] >= 4]
            if left_far and right_far:
                key_cells = [left_far[0], right_far[0]]
            else:
                key_cells = sorted_cells[:2]

        self.maze_keys = []
        for kc, kr in key_cells:
            kx, ky = cell_center(kc, kr)
            self.maze_keys.append({"x": kx, "y": ky, "collected": False})

        # Scatter individual gold coins & a coin chest in maze corridors (no machine inside Maze!)
        free_cells = [cr for cr in sorted_cells if cr not in key_cells and cr != (3, rows - 1)]
        random.shuffle(free_cells)
        coin_spots = free_cells[:8]
        for cc, cr in coin_spots:
            px, py = cell_center(cc, cr)
            self.drops.append(DroppedItem(px, py, "coin", 4 + self.level // 2))

        if len(free_cells) > 8:
            chx, chy = cell_center(*free_cells[8])
            self.chests.append(TreasureChest(chx, chy))

        # 1-2 roaming maze slimes/goblins for fun dungeon spice (optional to kill; keys unlock exit!)
        if len(free_cells) > 9:
            ex, ey = cell_center(*free_cells[9])
            self.enemies.append(Enemy(ex, ey, "slime", self.level))
        if self.level >= 3 and len(free_cells) > 10:
            ex2, ey2 = cell_center(*free_cells[10])
            self.enemies.append(Enemy(ex2, ey2, "goblin", self.level))

    def _spawn_traps(self, ax, ay, aw, ah, count):
        positions = [
            (ax + 240, ay + 180), (ax + aw - 294, ay + 180),
            (ax + 240, ay + ah - 220), (ax + aw - 294, ay + ah - 220),
            (ax + aw // 2 - 27, ay + ah // 2 - 27),
        ]
        random.shuffle(positions)
        for i in range(min(count, len(positions))):
            tx, ty = positions[i]
            self.traps.append(SpikeTrap(tx, ty, phase_offset=i * 0.9))

    def _setup_puzzle(self, ax, ay, aw, ah, cx, cy):
        if self.puzzle_variant == "MIRROR_BEAM":
            # Arcane Laser Prism Refraction (2 distinct multi-mirror layouts!)
            if random.random() < 0.5:
                y_low, y_high = cy + 78, cy - 88
                x_m1, x_m3 = cx - 95, cx + 115
                self.mirror_emitter = (cx - 285, y_low)
                self.mirror_receiver = (x_m3, y_low)
                # Solution: [0 ('/'), 0 ('/'), 1 ('\\')]
                self.mirrors = [
                    {"x": x_m1, "y": y_low, "state": 1, "cd": 0.0, "inside": set()},
                    {"x": x_m1, "y": y_high, "state": 0, "cd": 0.0, "inside": set()},
                    {"x": x_m3, "y": y_high, "state": 0, "cd": 0.0, "inside": set()},
                ]
            else:
                # 4-Mirror Zig-Zag S-Curve Refraction!
                y_top, y_mid, y_bot = cy - 108, cy - 4, cy + 96
                x1, x2, x3 = cx - 150, cx + 20, cx + 190
                self.mirror_emitter = (cx - 310, y_top)
                self.mirror_receiver = (x3, y_top)
                # East -> M1('\\'=1) South -> M2('\\'=1) East -> M3('/'=0) North -> Receiver!
                # Add M4 decoy/relay: East -> M1(1) South -> M2(1) East -> M3(0) North -> M4 at y_top!
                self.mirror_receiver = (cx + 320, y_top)
                # Solution: M1=(x1,y_top)->1('\\' South), M2=(x1,y_bot)->1('\\' East), M3=(x3,y_bot)->0('/' North), M4=(x3,y_top)->0('/' East)
                self.mirrors = [
                    {"x": x1, "y": y_top, "state": 0, "cd": 0.0, "inside": set()},
                    {"x": x1, "y": y_bot, "state": 1, "cd": 0.0, "inside": set()},
                    {"x": x3, "y": y_bot, "state": 1, "cd": 0.0, "inside": set()},
                    {"x": x3, "y": y_top, "state": 1, "cd": 0.0, "inside": set()},
                ]
            self.laser_hit_timer = 0.0
            self._recompute_laser_path()

        elif self.puzzle_variant == "PRISM_SPLIT":
            # Dual-Color Splitter Mirror Puzzle: Center prism splits Red Beam West & Cyan Beam East!
            y_top, y_bot = cy - 88, cy + 74
            self.splitter_pos = (cx, y_top)
            # Left wing (Red Beam going West): M0 at (cx-170, y_top) needs '/' (0) -> South; M1 at (cx-170, y_bot) needs '/' (0) -> West into Red Crystal
            # Right wing (Cyan Beam going East): M2 at (cx+170, y_top) needs '\\' (1) -> South; M3 at (cx+170, y_bot) needs '\\' (1) -> East into Cyan Crystal
            self.mirrors = [
                {"x": cx - 170, "y": y_top, "state": 1, "cd": 0.0, "inside": set()},
                {"x": cx - 170, "y": y_bot, "state": 1, "cd": 0.0, "inside": set()},
                {"x": cx + 170, "y": y_top, "state": 0, "cd": 0.0, "inside": set()},
                {"x": cx + 170, "y": y_bot, "state": 0, "cd": 0.0, "inside": set()},
            ]
            self.split_receivers = [
                {"x": cx - 330, "y": y_bot, "col": RED, "hit": False},
                {"x": cx + 330, "y": y_bot, "col": CYAN, "hit": False},
            ]
            self.split_hit_timer = 0.0
            self._recompute_split_lasers()

        elif self.puzzle_variant == "RICOCHET_CANNON":
            # Rotating Laser-Sight Turret: Bank plasma shots off the top mirror wall behind 2 stone shields!
            self.cannon_pos = (cx, cy + 84)
            self.cannon_angles = [-48, -28, 0, 28, 48]
            self.cannon_idx = 2
            self.cannon_gears = [
                {"x": cx - 108, "y": cy + 84, "dir": -1, "inside": set(), "cd": 0.0},
                {"x": cx + 108, "y": cy + 84, "dir": 1, "inside": set(), "cd": 0.0},
            ]
            self.cannon_fire_pad = {"x": cx, "y": cy + 148, "inside": set(), "cd": 0.0}
            self.cannon_balls = []
            # Stone shields block direct frontal shots; bank -28° and +28° off top mirror bar (ay + 70)!
            dy_up = (cy + 64) - (ay + 70)
            tan28 = math.tan(math.radians(28))
            tx_off = int(round((dy_up + 108) * tan28))
            ty_pos = ay + 70 + 108
            self.cannon_targets = [
                {"x": cx - tx_off, "y": ty_pos, "alive": True},
                {"x": cx + tx_off, "y": ty_pos, "alive": True},
            ]
            # Protective stone shields right below the 2 crystal targets (blocks straight shots, open from top!)
            self.wall_rects = [
                pygame.Rect(cx - tx_off - 44, ty_pos + 34, 88, 20),
                pygame.Rect(cx + tx_off - 44, ty_pos + 34, 88, 20),
            ]
            self._recompute_cannon_preview()

        elif self.puzzle_variant == "CONSTELLATION":
            # Starlight Constellation Link: Connect 5 glowing stars in order with a live laser beam!
            pts = [
                (cx - 210, cy + 75),
                (cx - 115, cy - 95),
                (cx, cy + 25),
                (cx + 115, cy - 95),
                (cx + 210, cy + 75),
            ]
            self.star_nodes = [
                {"x": px, "y": py, "num": i + 1, "lit": False}
                for i, (px, py) in enumerate(pts)
            ]
            self.star_next = 1
            self.star_carrier = None

        elif self.puzzle_variant == "COLOR_BREW":
            # Alchemy Cauldron: Deliver 3 requested Elemental Gems into the bubbling center Cauldron!
            self.brew_cauldron = (cx, cy + 4)
            palette = [
                {"name": "RUBY", "col": RED, "tile": "sw_red", "x": cx - 255, "y": cy - 95},
                {"name": "SAPPHIRE", "col": CYAN, "tile": "sw_blue", "x": cx + 255, "y": cy - 95},
                {"name": "EMERALD", "col": GREEN, "tile": "sw_green", "x": cx - 255, "y": cy + 102},
                {"name": "AMETHYST", "col": PURPLE, "tile": "sw_purple", "x": cx + 255, "y": cy + 102},
            ]
            self.brew_sources = palette
            self.brew_recipe = [random.choice(palette) for _ in range(3)]
            self.brew_step = 0
            self.brew_carrying = [None, None]
            self.brew_liquid_col = PURPLE

        elif self.puzzle_variant == "LAVA_BRIDGES":
            # Full-span wall-to-wall Molten Lava Rivers (ZERO top/bottom gap; burns & bounces if stepped in!)
            r1 = pygame.Rect(cx - 216, ay, 48, ah)
            r2 = pygame.Rect(cx + 168, ay, 48, ah)
            self.lava_rivers = [r1, r2]
            self.lava_bridges = [
                {"rect": pygame.Rect(r1.x - 6, cy - 44, r1.w + 12, 88), "open": True, "river_idx": 0},
                {"rect": pygame.Rect(r2.x - 6, cy - 44, r2.w + 12, 88), "open": False, "river_idx": 1},
            ]
            self.color_switches = [
                {"x": ax + 138, "y": cy - 86, "color": "yellow", "pressed": False},
            ]
            self.gate_keys = [
                {"x": ax + 138, "y": cy + 86, "color": "blue", "collected": False},
                {"x": ax + aw - 138, "y": cy, "color": "red", "collected": False},
            ]

        elif self.puzzle_variant == "MEMORY_CHIMES":
            # Musical Starlight Simon-Says Chimes (2 quick rounds: 2 notes -> 3 notes!)
            self.chime_pads = [
                {"x": cx, "y": cy - 92, "name": "CYAN", "col": CYAN, "tile": "sw_blue", "flash": 0.0},
                {"x": cx + 148, "y": cy + 8, "name": "GOLD", "col": GOLD, "tile": "sw_yellow", "flash": 0.0},
                {"x": cx, "y": cy + 108, "name": "GREEN", "col": GREEN, "tile": "sw_green", "flash": 0.0},
                {"x": cx - 148, "y": cy + 8, "name": "RED", "col": RED, "tile": "sw_red", "flash": 0.0},
            ]
            self.chime_seq = [random.randint(0, 3) for _ in range(3)]
            if self.chime_seq[1] == self.chime_seq[0]:
                self.chime_seq[1] = (self.chime_seq[0] + 1) % 4
            self.chime_round = 1
            self.chime_playback_idx = 0
            self.chime_playback_timer = 0.55
            self.chime_input_idx = 0
            self.chime_inside = set()

        elif self.puzzle_variant == "TELEPORT_GATE":
            # Signature copy-style Swirl Teleporters + Gem Switches + Colored Iron Gates + Keys!
            lv_x, lv_y, lv_w, lv_h = ax + 70, ay + 74, 290, 224
            rv_x, rv_y, rv_w, rv_h = ax + aw - 360, ay + 74, 290, 224
            wt = 18
            self.wall_rects = [
                # Left Vault walls (leaving an 82px bottom gate opening at lv_x + 104..186)
                pygame.Rect(lv_x, lv_y, lv_w, wt),
                pygame.Rect(lv_x, lv_y, wt, lv_h),
                pygame.Rect(lv_x + lv_w - wt, lv_y, wt, lv_h),
                pygame.Rect(lv_x, lv_y + lv_h - wt, 104, wt),
                pygame.Rect(lv_x + 186, lv_y + lv_h - wt, lv_w - 186, wt),
                # Right Vault walls (leaving an 82px bottom gate opening at rv_x + 104..186)
                pygame.Rect(rv_x, rv_y, rv_w, wt),
                pygame.Rect(rv_x, rv_y, wt, rv_h),
                pygame.Rect(rv_x + rv_w - wt, rv_y, wt, rv_h),
                pygame.Rect(rv_x, rv_y + rv_h - wt, 104, wt),
                pygame.Rect(rv_x + 186, rv_y + rv_h - wt, rv_w - 186, wt),
            ]
            self.color_gates = [
                {"rect": pygame.Rect(lv_x + 104, lv_y + lv_h - wt - 4, 82, wt + 8), "color": "blue", "open": False},
                {"rect": pygame.Rect(rv_x + 104, rv_y + rv_h - wt - 4, 82, wt + 8), "color": "red", "open": False},
            ]
            self.teleporters = [
                {
                    "ax": ax + 145, "ay": ay + ah - 108,
                    "bx": lv_x + 76, "by": lv_y + 82,
                    "tile": "tp_cyan", "col": CYAN,
                },
                {
                    "ax": cx, "ay": ay + ah - 108,
                    "bx": ax + aw - 145, "by": ay + ah - 108,
                    "tile": "tp_purple", "col": PURPLE,
                },
            ]
            self.color_switches = [
                {"x": lv_x + lv_w - 76, "y": lv_y + 82, "color": "red", "pressed": False},
                {"x": rv_x + 76, "y": rv_y + 82, "color": "blue", "pressed": False},
            ]
            self.gate_keys = [
                {"x": lv_x + 145, "y": lv_y + 150, "color": "blue", "collected": False},
                {"x": rv_x + 185, "y": rv_y + 135, "color": "red", "collected": False},
            ]

        elif self.puzzle_variant == "ICE_CRATES":
            # Gleaming Pixel-Art Ice Rink where crates glide smoothly onto Crystal Pads ([X] Reset)!
            self.ice_rect = pygame.Rect(cx - 290, cy - 160, 580, 310)
            self.crate_targets = [(cx - 155, cy - 92), (cx + 155, cy - 92)]
            self.wall_rects = [
                pygame.Rect(cx - 187, cy - 156, 64, 20),
                pygame.Rect(cx + 123, cy - 156, 64, 20),
            ]
            self.crates = [Crate(cx - 155, cy + 78), Crate(cx + 155, cy + 78)]

        elif self.puzzle_variant == "CRATES":
            # Simple 2 crates aligned straight below their target pads (short straight push!)
            self.crates = [Crate(cx - 150, cy + 55), Crate(cx + 150, cy + 55)]
            self.crate_targets = [(cx - 150, cy - 65), (cx + 150, cy - 65)]

        elif self.puzzle_variant == "SEQUENCE":
            # 3 switches on Lv1-2, 4 switches on Lv3-5, compact around center
            n = 3 if self.level <= 2 else 4
            spots = [
                (cx - 175, cy - 80), (cx + 175, cy - 80),
                (cx - 175, cy + 80), (cx + 175, cy + 80),
            ][:n]
            nums = list(range(1, n + 1))
            random.shuffle(nums)
            self.seq_switches = []
            for (sx, sy), num in zip(spots, nums):
                self.seq_switches.append({
                    "x": sx, "y": sy, "num": num, "activated": False, "cooldown": 0.0
                })
            self.seq_next = 1

        elif self.puzzle_variant == "COOP_GATE":
            # East Crystal Vault at cx + 150 (full wall-to-wall span from ay to ay + ah — ZERO top/bottom gap!)
            vx = cx + 150
            door_h = 104
            top_h = (cy - door_h // 2) - ay
            bot_y = cy + door_h // 2
            bot_h = (ay + ah) - bot_y
            self.wall_rects = [
                pygame.Rect(vx, ay, 22, max(24, top_h)),
                pygame.Rect(vx, bot_y, 22, max(24, bot_h)),
            ]
            self.coop_gate_rect = pygame.Rect(vx, cy - door_h // 2, 22, door_h)
            self.coop_plates = [
                {"x": cx - 95, "y": cy, "pressed": False},
            ]
            self.coop_crystals = [
                {"x": cx + 295, "y": cy, "collected": False},
            ]

        elif self.puzzle_variant == "DUAL_SYNC":
            # Both players stand inside their glowing magic circles simultaneously for 1.8s!
            self.sync_rings = [
                {"x": cx - 155, "y": cy, "col": P1_COLOR, "label": "P1", "active": False},
                {"x": cx + 155, "y": cy, "col": P2_COLOR, "label": "P2", "active": False},
            ]
            self.sync_progress = 0.0

        elif self.puzzle_variant == "TARGET_ORBS":
            # Shoot / slash 4 gently floating crystal bullseyes!
            spots = [
                (cx - 210, cy - 95, 75.0, 0.0),
                (cx + 210, cy - 95, -75.0, 1.6),
                (cx - 140, cy + 55, 60.0, 3.1),
                (cx + 140, cy + 55, -60.0, 4.7),
            ]
            count = 3 if self.level <= 2 else 4
            self.puzzle_targets = [PuzzleTarget(x, y, vx, ph) for (x, y, vx, ph) in spots[:count]]

        elif self.puzzle_variant == "LIGHT_TILES":
            # Walk / dash over all floor rune tiles to light them up emerald-gold!
            cols = 3 if self.level <= 2 else 4
            rows = 2
            gap_x, gap_y = 116, 116
            sx = cx - ((cols - 1) * gap_x) // 2
            sy = cy - ((rows - 1) * gap_y) // 2 - 10
            self.light_tiles = []
            for r in range(rows):
                for c in range(cols):
                    tx = sx + c * gap_x
                    ty = sy + r * gap_y
                    self.light_tiles.append({"x": tx, "y": ty, "lit": False})

        elif self.puzzle_variant == "BULB_ORDER":
            # Ported from `new dungeon` Stage 10: 6 Light Bulbs & Colored Switches Hidden Order Deduction!
            self.puzzle_timer = 85.0
            cols_6 = list(STAGE10_COLORS[:6])
            self.nd_target_seq = list(cols_6)
            random.shuffle(self.nd_target_seq)
            self.nd_display_order = list(cols_6)
            random.shuffle(self.nd_display_order)
            if self.nd_display_order == self.nd_target_seq:
                self.nd_display_order[0], self.nd_display_order[-1] = self.nd_display_order[-1], self.nd_display_order[0]
            self.nd_lit_colors = []
            self.nd_prev_touched = set()
            self.nd_feedback = "Step colored switches to find the 6-bulb secret order!"
            self.nd_feedback_timer = 3.5

            gap_x, gap_y = 148, 118
            sx0 = cx - gap_x
            sy0 = cy - 30
            self.nd_switches = []
            for idx_c, cname in enumerate(cols_6):
                r_i, c_i = idx_c // 3, idx_c % 3
                rx = sx0 + c_i * gap_x - 24
                ry = sy0 + r_i * gap_y - 24
                self.nd_switches.append({
                    "rect": pygame.Rect(rx, ry, 48, 48),
                    "color": STAGE10_COLOR_RGB[cname],
                    "color_key": cname,
                    "target": "bulb_seq",
                    "hold": False,
                    "label": cname[:3].upper(),
                    "activated": False,
                    "down": False,
                })

        elif self.puzzle_variant == "COLOR_PREVIEW":
            # Ported from `new dungeon` Stage 03: Multi-Color 4.5s Preview Sequence Memory!
            self.puzzle_timer = 85.0
            n_cols = 6 if self.level <= 2 else 8
            pool_c = list(STAGE10_COLORS[:n_cols])
            self.nd_target_seq = list(pool_c)
            random.shuffle(self.nd_target_seq)
            self.nd_lit_colors = []
            self.nd_prev_touched = set()
            self.nd_preview_timer = 4.5
            self.nd_feedback = "Memorize the color sequence! Switches unlock after preview!"
            self.nd_feedback_timer = 4.5

            cols_per_row = 3 if n_cols == 6 else 4
            gap_x = 136 if n_cols == 6 else 122
            gap_y = 116
            grid_w = (cols_per_row - 1) * gap_x
            sx0 = cx - grid_w // 2
            sy0 = cy - 26
            self.nd_switches = []
            for idx_c, cname in enumerate(pool_c):
                r_i, c_i = idx_c // cols_per_row, idx_c % cols_per_row
                rx = sx0 + c_i * gap_x - 24
                ry = sy0 + r_i * gap_y - 24
                self.nd_switches.append({
                    "rect": pygame.Rect(rx, ry, 48, 48),
                    "color": STAGE10_COLOR_RGB[cname],
                    "color_key": cname,
                    "target": "preview_seq",
                    "hold": False,
                    "label": cname[:3].upper(),
                    "activated": False,
                    "down": False,
                })

        elif self.puzzle_variant == "VAULT_RESCUE":
            # Ported from `new dungeon` Stage 07: Sealed Vault 1-Way Teleport Rescue + Crate Hold!
            self.puzzle_timer = 85.0
            vx_l, vy_t, vw, vh = cx - 135, ay + 82, 250, 224
            wt = 20
            gate_x = cx + 235
            door_h = 104
            self.wall_rects = [
                # Sealed Central Vault (4 closed stone walls!)
                pygame.Rect(vx_l, vy_t, vw, wt),
                pygame.Rect(vx_l, vy_t + vh - wt, vw, wt),
                pygame.Rect(vx_l, vy_t, wt, vh),
                pygame.Rect(vx_l + vw - wt, vy_t, wt, vh),
                # Full wall-to-wall East Gate Barrier (ay to ay + ah — ZERO top/bottom gap!)
                pygame.Rect(gate_x, ay, 22, (cy - door_h // 2) - ay),
                pygame.Rect(gate_x, cy + door_h // 2, 22, (ay + ah) - (cy + door_h // 2)),
            ]
            self.color_gates = [
                {"rect": pygame.Rect(gate_x, cy - door_h // 2, 22, door_h), "color": "green", "id": "g_exit", "open": False},
            ]
            self.nd_teleporters = [
                {
                    "a": pygame.Rect(cx - 320, cy - 120, 48, 48),
                    "b": pygame.Rect(vx_l + 44, vy_t + 44, 48, 48),
                    "color": CYAN, "tile": "tp_cyan", "id": "tp_in",
                    "active": True, "one_way": True, "label": "VAULT IN", "cd": [0.0, 0.0],
                },
                {
                    "a": pygame.Rect(vx_l + vw - 92, vy_t + vh - 88, 48, 48),
                    "b": pygame.Rect(cx - 320, cy + 75, 48, 48),
                    "color": PURPLE, "tile": "tp_purple", "id": "tp_rescue",
                    "active": False, "one_way": True, "label": "RESCUE", "cd": [0.0, 0.0],
                },
            ]
            self.nd_switches = [
                {
                    "rect": pygame.Rect(cx - 230, cy - 22, 46, 46),
                    "color": PURPLE, "color_key": "purple", "target": "tp_rescue",
                    "hold": True, "label": "Power Rescue", "activated": False, "down": False,
                },
                {
                    "rect": pygame.Rect(cx + 150, cy - 135, 46, 46),
                    "color": GREEN, "color_key": "green", "target": "g_exit",
                    "hold": True, "label": "Open Gate", "activated": False, "down": False,
                },
            ]
            self.crates = [
                Crate(cx - 315, cy - 1, size=44),
                Crate(cx + 173, cy + 105, size=44),
            ]
            self.nd_hazards = [
                {"rect": pygame.Rect(vx_l + 90, vy_t + 92, 72, 44), "kind": "flame", "phase": 0.0, "dmg": 12, "hit_cd": [0.0, 0.0]},
            ]
            self.gate_keys = [
                {"x": vx_l + vw - 66, "y": vy_t + 64, "color": "gold", "collected": False},
                {"x": gate_x + 115, "y": cy, "color": "blue", "collected": False},
            ]

        elif self.puzzle_variant == "BOULDER_GAUNTLET":
            # Ported from `new dungeon` Stages 04/06: Rolling Boulder & Fireball Hidden Traps + Dual Crate Gate!
            self.puzzle_timer = 85.0
            gate_x = cx + 225
            door_h = 108
            self.wall_rects = [
                pygame.Rect(gate_x, ay, 22, (cy - door_h // 2) - ay),
                pygame.Rect(gate_x, cy + door_h // 2, 22, (ay + ah) - (cy + door_h // 2)),
            ]
            self.color_gates = [
                {"rect": pygame.Rect(gate_x, cy - door_h // 2, 22, door_h), "color": "blue", "id": "g_sync", "open": False},
            ]
            self.nd_switches = [
                {
                    "rect": pygame.Rect(cx - 110, cy - 140, 46, 46),
                    "color": BLUE, "color_key": "blue", "target": "g_sync",
                    "hold": True, "label": "Box 1", "activated": False, "down": False,
                },
                {
                    "rect": pygame.Rect(cx - 110, cy + 94, 46, 46),
                    "color": RED, "color_key": "red", "target": "g_sync",
                    "hold": True, "label": "Box 2", "activated": False, "down": False,
                },
            ]
            self.crates = [
                Crate(cx - 260, cy - 117, size=44),
                Crate(cx - 260, cy + 117, size=44),
            ]
            self.nd_hazards = [
                {"rect": pygame.Rect(cx - 205, cy - 28, 78, 56), "kind": "flame", "phase": 0.0, "dmg": 12, "hit_cd": [0.0, 0.0]},
                {"rect": pygame.Rect(cx + 25, cy - 8, 150, 16), "kind": "laser", "phase": 0.7, "dmg": 12, "hit_cd": [0.0, 0.0]},
            ]
            self.nd_hidden_traps = [
                {
                    "trig": pygame.Rect(cx + 40, cy - 165, 76, 330),
                    "spawn": (cx + 78, ay + 24), "vx": 0.0, "vy": 320.0,
                    "kind": "boulder", "dmg": 14, "cd": 0.0, "shots": [],
                },
                {
                    "trig": pygame.Rect(cx - 95, cy - 64, 70, 128),
                    "spawn": (gate_x - 26, cy), "vx": -350.0, "vy": 0.0,
                    "kind": "fireball", "dmg": 13, "cd": 0.0, "shots": [],
                },
            ]
            self.gate_keys = [
                {"x": gate_x + 120, "y": cy, "color": "gold", "collected": False},
            ]

        elif self.puzzle_variant == "RIVER_SWAP":
            # Ported from `new dungeon` Stage 05: Full-Span Flowing River, Toggle Bridges & Crate Gate!
            self.puzzle_timer = 85.0
            rv_rect = pygame.Rect(cx - 175, ay, 72, ah)
            self.nd_rivers = [rv_rect]
            self.custom_spawns = [(cx - 330, cy + 110), (cx - 260, cy + 110)]
            self.nd_bridges = [
                {"rect": pygame.Rect(rv_rect.x - 4, cy - 148, rv_rect.w + 8, 82), "color": ORANGE, "active": False, "label": "Bridge A"},
                {"rect": pygame.Rect(rv_rect.x - 4, cy + 66, rv_rect.w + 8, 82), "color": CYAN, "active": False, "label": "Bridge B"},
            ]
            gate_x = cx + 230
            door_h = 104
            self.wall_rects = [
                pygame.Rect(gate_x, ay, 22, (cy - door_h // 2) - ay),
                pygame.Rect(gate_x, cy + door_h // 2, 22, (ay + ah) - (cy + door_h // 2)),
            ]
            self.color_gates = [
                {"rect": pygame.Rect(gate_x, cy - door_h // 2, 22, door_h), "color": "green", "id": "g_river", "open": False},
            ]
            # Swap switches on BOTH banks so nobody can ever get stranded!
            self.nd_switches = [
                {
                    "rect": pygame.Rect(cx - 310, cy - 23, 46, 46),
                    "color": ORANGE, "color_key": "orange", "target": "toggle_bridges",
                    "hold": False, "label": "Swap Bridge", "activated": False, "down": False, "cd": 0.0,
                },
                {
                    "rect": pygame.Rect(cx - 58, cy - 23, 46, 46),
                    "color": ORANGE, "color_key": "orange", "target": "toggle_bridges",
                    "hold": False, "label": "Swap Bridge", "activated": False, "down": False, "cd": 0.0,
                },
                {
                    "rect": pygame.Rect(cx + 125, cy + 108, 46, 46),
                    "color": GREEN, "color_key": "green", "target": "g_river",
                    "hold": True, "label": "Box Hold", "activated": False, "down": False,
                },
            ]
            self.crates = [
                Crate(cx + 35, cy + 131, size=44),
            ]
            self.nd_hazards = [
                {"rect": pygame.Rect(cx + 45, cy - 120, 70, 52), "kind": "flame", "phase": 0.4, "dmg": 12, "hit_cd": [0.0, 0.0]},
            ]
            self.nd_hidden_traps = [
                {
                    "trig": pygame.Rect(cx + 60, cy - 42, 80, 84),
                    "spawn": (gate_x - 24, cy - 8), "vx": -350.0, "vy": 0.0,
                    "kind": "fireball", "dmg": 13, "cd": 0.0, "shots": [],
                },
            ]
            self.gate_keys = [
                {"x": cx + 130, "y": cy - 135, "color": "gold", "collected": False},
                {"x": gate_x + 115, "y": cy, "color": "blue", "collected": False},
            ]

        elif self.puzzle_variant == "FIREWATER_MAZE":
            # Fireboy & Watergirl Dual-Lane Switch-Gate Trap Maze: P1 (Top Lane) & P2 (Bottom Lane) open colored doors for each other!
            self.puzzle_timer = 90.0
            self.custom_spawns = [(ax + 92, cy - 135), (ax + 92, cy + 135)]
            div_y = cy - 11
            div_h = 22
            top_span = div_y - ay
            bot_y = div_y + div_h
            bot_span = (ay + ah) - bot_y

            # Central horizontal dividing wall (leaves West Lobby & East Reunion Plaza open!)
            self.wall_rects = [
                pygame.Rect(ax + 175, div_y, aw - 350, div_h),
            ]
            # 4 Alternating Full-Span Lane Gates (Blue Top -> Red Bot -> Yellow Top -> Green Bot)!
            self.color_gates = [
                {"rect": pygame.Rect(ax + 355, ay, 22, top_span), "color": "blue", "id": "fw_blue", "open": False},
                {"rect": pygame.Rect(ax + 495, bot_y, 22, bot_span), "color": "red", "id": "fw_red", "open": False},
                {"rect": pygame.Rect(ax + 715, ay, 22, top_span), "color": "yellow", "id": "fw_yellow", "open": False},
                {"rect": pygame.Rect(ax + 815, bot_y, 22, bot_span), "color": "green", "id": "fw_green", "open": False},
            ]
            # Ping-pong cooperative switches across Top & Bottom corridors!
            self.nd_switches = [
                {
                    "rect": pygame.Rect(ax + 315, cy + 118, 46, 46),
                    "color": BLUE, "color_key": "blue", "target": "fw_blue",
                    "hold": False, "label": "Open Blue", "activated": False, "down": False,
                },
                {
                    "rect": pygame.Rect(ax + 485, cy - 155, 46, 46),
                    "color": RED, "color_key": "red", "target": "fw_red",
                    "hold": False, "label": "Open Red", "activated": False, "down": False,
                },
                {
                    "rect": pygame.Rect(ax + 640, cy + 72, 46, 46),
                    "color": GOLD, "color_key": "yellow", "target": "fw_yellow",
                    "hold": False, "label": "Open Gold", "activated": False, "down": False,
                },
                {
                    "rect": pygame.Rect(ax + 865, cy - 88, 46, 46),
                    "color": GREEN, "color_key": "green", "target": "fw_green",
                    "hold": False, "label": "Open Green", "activated": False, "down": False,
                },
            ]
            # Corridor Traps: Spikes, Flame Vent, Periodic Laser, Hidden Boulder & Fireball!
            self.nd_hazards = [
                {"rect": pygame.Rect(ax + 215, cy + 116, 56, 52), "kind": "spikes", "phase": 0.0, "dmg": 11, "hit_cd": [0.0, 0.0]},
                {"rect": pygame.Rect(ax + 402, cy - 160, 62, 54), "kind": "flame", "phase": 0.4, "dmg": 12, "hit_cd": [0.0, 0.0]},
                {"rect": pygame.Rect(ax + 605, ay + 64, 16, top_span - 78), "kind": "laser", "phase": 0.8, "dmg": 12, "hit_cd": [0.0, 0.0]},
                {"rect": pygame.Rect(ax + 545, cy + 150, 56, 52), "kind": "spikes", "phase": 1.3, "dmg": 11, "hit_cd": [0.0, 0.0]},
            ]
            self.nd_hidden_traps = [
                {
                    "trig": pygame.Rect(ax + 760, ay + 24, 68, top_span - 36),
                    "spawn": (ax + 794, ay + 26), "vx": 0.0, "vy": 290.0,
                    "kind": "boulder", "dmg": 13, "cd": 0.0, "shots": [],
                },
                {
                    "trig": pygame.Rect(ax + 610, bot_y + 20, 72, bot_span - 40),
                    "spawn": (ax + 795, cy + 135), "vx": -330.0, "vy": 0.0,
                    "kind": "fireball", "dmg": 12, "cd": 0.0, "shots": [],
                },
            ]
            self.gate_keys = [
                {"x": ax + 645, "y": cy + 205, "color": "red", "collected": False},
                {"x": ax + 888, "y": cy - 195, "color": "blue", "collected": False},
                {"x": ax + 1040, "y": cy, "color": "gold", "collected": False},
            ]
            for ox, oy in ((265, cy - 135), (565, cy - 140), (395, cy + 135), (745, cy + 145), (1040, cy - 130), (1040, cy + 130)):
                self.drops.append(DroppedItem(ax + ox, oy, "coin", 3 + (self.level // 2)))

        elif self.puzzle_variant == "TRAP_FORTRESS":
            # S-Curve Dungeon Trap Maze Fortress: Winding corridors + Ice Slide + Spikes + Lasers + Rolling Boulder & Crate Gate!
            self.puzzle_timer = 90.0
            self.custom_spawns = [(ax + 96, cy - 60), (ax + 96, cy + 60)]
            w1_x = ax + 235
            w2_x = ax + 505
            w3_x = ax + 785
            door_h = 108
            self.wall_rects = [
                # Wall 1: forces travel South through Bottom Turn
                pygame.Rect(w1_x, ay, 22, ah - 128),
                # Wall 2: forces travel North through Top Turn (past Exit Door)
                pygame.Rect(w2_x, ay + 128, 22, ah - 128),
                # Wall 3: full wall-to-wall East Sanctum Barrier with Purple Gate in center!
                pygame.Rect(w3_x, ay, 22, (cy - door_h // 2) - ay),
                pygame.Rect(w3_x, cy + door_h // 2, 22, (ay + ah) - (cy + door_h // 2)),
            ]
            self.color_gates = [
                {"rect": pygame.Rect(w3_x, cy - door_h // 2, 22, door_h), "color": "purple", "id": "tf_gate", "open": False},
            ]
            self.ice_rect = pygame.Rect(w1_x + 42, cy - 105, (w2_x - w1_x) - 62, 220)
            self.crates = [
                Crate(w2_x + 145, cy + 38, size=44),
            ]
            self.nd_switches = [
                {
                    "rect": pygame.Rect(w2_x + 122, cy + 158, 46, 46),
                    "color": PURPLE, "color_key": "purple", "target": "tf_gate",
                    "hold": True, "label": "Hold Gate", "activated": False, "down": False,
                },
            ]
            self.nd_hazards = [
                {"rect": pygame.Rect(ax + 84, cy + 138, 86, 52), "kind": "flame", "phase": 0.0, "dmg": 12, "hit_cd": [0.0, 0.0]},
                {"rect": pygame.Rect(ax + 165, ay + ah - 96, 56, 52), "kind": "spikes", "phase": 0.7, "dmg": 11, "hit_cd": [0.0, 0.0]},
                {"rect": pygame.Rect(w1_x + 24, cy - 8, (w2_x - w1_x) - 26, 16), "kind": "laser", "phase": 0.4, "dmg": 12, "hit_cd": [0.0, 0.0]},
                {"rect": pygame.Rect(w2_x + 95, cy - 120, 82, 52), "kind": "flame", "phase": 1.2, "dmg": 12, "hit_cd": [0.0, 0.0]},
                {"rect": pygame.Rect(w3_x + 90, cy - 110, 56, 52), "kind": "spikes", "phase": 0.3, "dmg": 11, "hit_cd": [0.0, 0.0]},
                {"rect": pygame.Rect(w3_x + 90, cy + 58, 56, 52), "kind": "spikes", "phase": 1.6, "dmg": 11, "hit_cd": [0.0, 0.0]},
            ]
            self.nd_hidden_traps = [
                {
                    "trig": pygame.Rect(w1_x + 48, cy + 90, 175, 68),
                    "spawn": ((w1_x + w2_x) // 2 + 10, ay + 34), "vx": 0.0, "vy": 320.0,
                    "kind": "boulder", "dmg": 14, "cd": 0.0, "shots": [],
                },
                {
                    "trig": pygame.Rect(w2_x + 55, cy - 46, 195, 64),
                    "spawn": (w3_x - 24, cy - 14), "vx": -340.0, "vy": 0.0,
                    "kind": "fireball", "dmg": 12, "cd": 0.0, "shots": [],
                },
            ]
            self.gate_keys = [
                {"x": (w1_x + w2_x) // 2 + 10, "y": ay + 68, "color": "blue", "collected": False},
                {"x": w3_x + 195, "y": cy, "color": "gold", "collected": False},
            ]
            for ox, oy in ((135, ay + ah - 58), (380, cy + 165), (650, ay + 74), (960, cy - 135), (960, cy + 135)):
                self.drops.append(DroppedItem(ax + ox, oy, "coin", 3 + (self.level // 2)))

    def reset_crates(self, sound, floating_texts):
        if self.room_type == "PUZZLE" and self.crates and not self.cleared:
            for c in self.crates:
                c.reset()
            if self.puzzle_variant == "RIVER_SWAP":
                for br in self.nd_bridges:
                    br["active"] = False
            sound.play("switch")
            ax, ay, aw, ah = ARENA_RECT
            floating_texts.append(FloatingText(ax + aw // 2, ay + 72, "BRIDGES & CRATES RESET!" if self.puzzle_variant == "RIVER_SWAP" else "CRATES RESET!", CYAN))

    def get_aimable_targets(self):
        """Return auto-aimable room targets (puzzle targets, pop-up moles, or arcane soccer ball)."""
        targets = list(self.puzzle_targets)
        if self.room_type == "MINIGAME" and not self.cleared:
            if self.minigame_variant == "WHACK_MOLE":
                targets.extend(m for m in self.moles if m.alive)
            elif self.minigame_variant == "ARCADE_GOAL" and self.goal_ball is not None:
                targets.append(self.goal_ball)
        return targets

    def get_solid_obstacles(self):
        """Return list of pygame.Rect obstacles that block player movement/projectiles."""
        if self.room_type == "PUZZLE" and self.puzzle_failed:
            return []
        obs = list(self.wall_rects)
        if self.room_type == "PUZZLE" and not self.cleared:
            if self.puzzle_variant == "COOP_GATE":
                if self.coop_gate_rect and self.coop_gate_open_timer <= 0:
                    obs.append(self.coop_gate_rect)
            elif self.puzzle_variant in ("TELEPORT_GATE", "VAULT_RESCUE", "BOULDER_GAUNTLET", "RIVER_SWAP", "FIREWATER_MAZE", "TRAP_FORTRESS"):
                for g in self.color_gates:
                    if not g["open"]:
                        obs.append(g["rect"])
            if self.nd_rivers:
                for rv in self.nd_rivers:
                    active_brs = sorted(
                        [b["rect"] for b in self.nd_bridges if b["active"] and b["rect"].colliderect(rv)],
                        key=lambda r: r.y,
                    )
                    cur_y = rv.top
                    for br in active_brs:
                        if br.top > cur_y:
                            obs.append(pygame.Rect(rv.x, cur_y, rv.w, br.top - cur_y))
                        cur_y = max(cur_y, br.bottom)
                    if cur_y < rv.bottom:
                        obs.append(pygame.Rect(rv.x, cur_y, rv.w, rv.bottom - cur_y))
        return obs

    def _whack_mole(self, mole, sound, floating_texts, particles=None, actor_player=None):
        if not mole.alive or self.cleared:
            return
        mole.alive = False
        pts = 2 if mole.golden else 1
        self.mole_score = min(self.mole_goal, self.mole_score + pts)
        if actor_player is not None:
            actor_player.mvp_puzzles += pts
        sound.play("coin" if mole.golden else "hit_enemy")
        lbl = "GOLDEN WHACK! +2" if mole.golden else "WHACK! +1"
        col = GOLD if mole.golden else GREEN
        floating_texts.append(FloatingText(mole.x, mole.y - 30, lbl, col, 0.85))
        if mole.golden:
            self._spawn_coin_burst(mole.x, mole.y, 2, 3 + self.level, spread=26)
        else:
            self.drops.append(DroppedItem(mole.x, mole.y, "coin", 2 + self.level))
        if particles is not None:
            for _ in range(14):
                ang = random.uniform(0, math.tau)
                particles.append(Particle(mole.x, mole.y, math.cos(ang) * 110, math.sin(ang) * 110, col, 5, 0.38))

    def flip_mirror_at(self, x, y, radius, sound, floating_texts, actor_player=None, particles=None, dir_hint=None):
        """Allow melee attacks, projectiles, or interact key to hit mirrors, cannons, pop-up moles & soccer ball!"""
        if self.cleared:
            return False

        if self.room_type == "MINIGAME":
            if self.minigame_variant == "WHACK_MOLE":
                for m in self.moles:
                    if m.alive and math.hypot(x - m.x, y - m.y) <= radius + m.radius + 10:
                        self._whack_mole(m, sound, floating_texts, particles=particles, actor_player=actor_player)
                        return True
            elif self.minigame_variant == "ARCADE_GOAL" and self.goal_ball is not None:
                b = self.goal_ball
                if math.hypot(x - b.x, y - b.y) <= radius + b.radius + 12:
                    if dir_hint is not None and (abs(dir_hint[0]) > 0.01 or abs(dir_hint[1]) > 0.01):
                        dlen = math.hypot(dir_hint[0], dir_hint[1])
                        kx, ky = dir_hint[0] / dlen, dir_hint[1] / dlen
                    elif actor_player is not None:
                        dx, dy = b.x - actor_player.x, b.y - actor_player.y
                        dlen = max(0.1, math.hypot(dx, dy))
                        kx, ky = dx / dlen, dy / dlen
                    else:
                        dx, dy = b.x - x, b.y - y
                        dlen = max(0.1, math.hypot(dx, dy))
                        kx, ky = dx / dlen, dy / dlen
                    b.vx = kx * 470.0
                    b.vy = ky * 470.0
                    if actor_player is not None:
                        b.last_hitter = actor_player
                    sound.play("switch")
                    if particles is not None:
                        for _ in range(10):
                            ang = random.uniform(0, math.tau)
                            particles.append(Particle(b.x, b.y, math.cos(ang) * 95, math.sin(ang) * 95, CYAN, 4, 0.3))
                    return True
            return False

        if self.room_type != "PUZZLE":
            return False

        if self.puzzle_variant in ("MIRROR_BEAM", "PRISM_SPLIT"):
            for m in self.mirrors:
                if m["cd"] <= 0 and math.hypot(x - m["x"], y - m["y"]) <= radius + 28:
                    m["state"] = 1 - m["state"]
                    m["cd"] = 0.35
                    sound.play("switch")
                    if actor_player is not None:
                        actor_player.mvp_puzzles += 1
                    if self.puzzle_variant == "MIRROR_BEAM":
                        self._recompute_laser_path()
                    else:
                        self._recompute_split_lasers()
                    floating_texts.append(FloatingText(m["x"], m["y"] - 28, "ROTATED!", CYAN, 0.55))
                    return True

        elif self.puzzle_variant == "RICOCHET_CANNON":
            for g in self.cannon_gears:
                if g["cd"] <= 0 and math.hypot(x - g["x"], y - g["y"]) <= radius + 28:
                    g["cd"] = 0.32
                    self.cannon_idx = max(0, min(len(self.cannon_angles) - 1, self.cannon_idx + g["dir"]))
                    self._recompute_cannon_preview()
                    sound.play("switch")
                    floating_texts.append(FloatingText(g["x"], g["y"] - 28, "AIM!", GOLD, 0.5))
                    return True
            if self.cannon_pos and self.cannon_fire_pad and self.cannon_fire_pad["cd"] <= 0:
                if (
                    math.hypot(x - self.cannon_pos[0], y - self.cannon_pos[1]) <= radius + 34
                    or math.hypot(x - self.cannon_fire_pad["x"], y - self.cannon_fire_pad["y"]) <= radius + 30
                ):
                    self._fire_ricochet_cannon(sound, actor_player)
                    return True
        return False

    def _trace_single_ray(self, start_xy, start_dir, receivers):
        """Trace an orthogonal ray through `self.mirrors` and check if it hits any receiver in `receivers`."""
        ax, ay, aw, ah = ARENA_RECT
        pts = [start_xy]
        cx, cy = start_xy
        dx, dy = start_dir
        hit_rec = None

        for _ in range(7):
            best_obj = None
            best_dist = 1e9
            best_kind = None

            for m in self.mirrors:
                mx, my = m["x"], m["y"]
                if dx != 0 and abs(my - cy) <= 12 and (mx - cx) * dx > 8:
                    d = abs(mx - cx)
                    if d < best_dist:
                        best_dist, best_obj, best_kind = d, m, "mirror"
                elif dy != 0 and abs(mx - cx) <= 12 and (my - cy) * dy > 8:
                    d = abs(my - cy)
                    if d < best_dist:
                        best_dist, best_obj, best_kind = d, m, "mirror"

            for rec in receivers:
                rx, ry = rec["x"], rec["y"]
                if dx != 0 and abs(ry - cy) <= 16 and (rx - cx) * dx > 8:
                    d = abs(rx - cx)
                    if d < best_dist:
                        best_dist, best_obj, best_kind = d, rec, "receiver"
                elif dy != 0 and abs(rx - cx) <= 16 and (ry - cy) * dy > 8:
                    d = abs(ry - cy)
                    if d < best_dist:
                        best_dist, best_obj, best_kind = d, rec, "receiver"

            if best_kind == "receiver":
                pts.append((best_obj["x"], best_obj["y"]))
                hit_rec = best_obj
                break
            elif best_kind == "mirror":
                cx, cy = best_obj["x"], best_obj["y"]
                pts.append((cx, cy))
                if best_obj["state"] == 0:  # '/'
                    dx, dy = -dy, -dx
                else:  # '\\'
                    dx, dy = dy, dx
            else:
                end_x = (ax + aw - 10) if dx > 0 else ((ax + 10) if dx < 0 else cx)
                end_y = (ay + ah - 10) if dy > 0 else ((ay + 18) if dy < 0 else cy)
                pts.append((end_x, end_y))
                break

        return pts, hit_rec

    def _recompute_laser_path(self):
        if not self.mirror_emitter or not self.mirror_receiver:
            self.laser_points = []
            return False
        rec = {"x": self.mirror_receiver[0], "y": self.mirror_receiver[1]}
        pts, hit = self._trace_single_ray(self.mirror_emitter, (1, 0), [rec])
        self.laser_points = pts
        return hit is not None

    def _recompute_split_lasers(self):
        if not self.splitter_pos or len(self.split_receivers) < 2:
            self.split_beams = []
            return False
        red_rec, cyan_rec = self.split_receivers[0], self.split_receivers[1]
        pts_red, hit_r = self._trace_single_ray(self.splitter_pos, (-1, 0), [red_rec])
        pts_cyan, hit_c = self._trace_single_ray(self.splitter_pos, (1, 0), [cyan_rec])
        red_rec["hit"] = (hit_r is not None)
        cyan_rec["hit"] = (hit_c is not None)
        self.split_beams = [(RED, pts_red), (CYAN, pts_cyan)]
        return red_rec["hit"] and cyan_rec["hit"]

    def _recompute_cannon_preview(self):
        if not self.cannon_pos:
            self.cannon_preview = []
            return
        ax, ay, aw, ah = ARENA_RECT
        top_bar_y = ay + 70
        ang_deg = self.cannon_angles[self.cannon_idx]
        rad = math.radians(-90 + ang_deg)
        vx, vy = math.cos(rad), math.sin(rad)
        x, y = float(self.cannon_pos[0]), float(self.cannon_pos[1] - 20)
        pts = [(x, y)]
        bounces = 0
        for _ in range(140):
            nx, ny = x + vx * 8.0, y + vy * 8.0
            if ny <= top_bar_y and vy < 0:
                ny = top_bar_y
                vy = -vy
                pts.append((nx, ny))
                bounces += 1
            elif (nx <= ax + 24 and vx < 0) or (nx >= ax + aw - 24 and vx > 0):
                vx = -vx
                pts.append((nx, ny))
                bounces += 1
            if any(wr.collidepoint(nx, ny) for wr in self.wall_rects) or ny >= ay + ah - 14 or bounces > 2:
                pts.append((nx, ny))
                break
            x, y = nx, ny
        else:
            pts.append((x, y))
        self.cannon_preview = pts

    def _fire_ricochet_cannon(self, sound, actor_player=None):
        if not self.cannon_pos or not self.cannon_fire_pad:
            return
        self.cannon_fire_pad["cd"] = 0.42
        ang_deg = self.cannon_angles[self.cannon_idx]
        rad = math.radians(-90 + ang_deg)
        spd = 540.0
        self.cannon_balls.append({
            "x": float(self.cannon_pos[0]),
            "y": float(self.cannon_pos[1] - 20),
            "vx": math.cos(rad) * spd,
            "vy": math.sin(rad) * spd,
            "bounces": 0,
            "alive": True,
            "owner": actor_player,
        })
        sound.play("fireball")

    def _spawn_coin_burst(self, cx, cy, count, each_value, spread=46):
        """Drop physical collectible coins onto the floor so whoever eats each coin owns it!"""
        ax, ay, aw, ah = ARENA_RECT
        for i in range(count):
            ang = (math.tau * i) / max(1, count) - math.pi * 0.5
            px = max(ax + 36, min(ax + aw - 36, cx + math.cos(ang) * spread))
            py = max(ay + 54, min(ay + ah - 36, cy + math.sin(ang) * (spread * 0.72)))
            self.drops.append(DroppedItem(px, py, "coin", each_value))

    def update(self, dt, players, projectiles, area_effects, sound, floating_texts, particles):
        self.just_exploded = False
        # Update spike traps
        for trap in self.traps:
            trap.update(dt, players, sound, floating_texts)

        # Turbo speed pads
        for pad in self.speed_pads:
            for p in players:
                if p.alive and pad.collidepoint(p.x, p.y):
                    if p.haste_timer <= 0.2:
                        floating_texts.append(FloatingText(p.x, p.y - 30, "TURBO!", CYAN, 0.55))
                    p.haste_timer = max(p.haste_timer, 2.0)

        # Update chests & explosive barrels
        for ch in self.chests:
            ch.hit_flash = max(0.0, ch.hit_flash - dt)
        for br in self.barrels:
            if br.update(dt, self.level, sound, area_effects, particles, self.barrels, floating_texts):
                self.just_exploded = True

        # Active Swirl Teleporters in Boss Arenas (Lv2 Crypt Warden & Lv5 Shadow Dragon!)
        if self.room_type == "BOSS" and self.teleporters:
            for idx, p in enumerate(players):
                self.tp_cooldowns[idx] = max(0.0, self.tp_cooldowns[idx] - dt)
                if not p.alive or self.tp_cooldowns[idx] > 0:
                    continue
                for tp in self.teleporters:
                    if math.hypot(p.x - tp["ax"], p.y - tp["ay"]) < 30:
                        p.x, p.y = float(tp["bx"]), float(tp["by"])
                        self.tp_cooldowns[idx] = 1.1
                        sound.play("switch")
                        floating_texts.append(FloatingText(p.x, p.y - 30, "WARP!", tp["col"], 0.6))
                        break
                    elif math.hypot(p.x - tp["bx"], p.y - tp["by"]) < 30:
                        p.x, p.y = float(tp["ax"]), float(tp["ay"])
                        self.tp_cooldowns[idx] = 1.1
                        sound.play("switch")
                        floating_texts.append(FloatingText(p.x, p.y - 30, "WARP!", tp["col"], 0.6))
                        break

        # Magnetize & collect dropped coins/orbs (WHOEVER EATS A COIN OWNS IT!)
        for item in self.drops:
            if item.collected:
                continue
            item.magnet_pull(players, dt)
            touching = [
                p for p in players
                if p.alive and math.hypot(p.x - item.x, p.y - item.y) <= p.radius + item.radius + 10
            ]
            if touching:
                winner = min(touching, key=lambda pl: math.hypot(pl.x - item.x, pl.y - item.y))
                item.collected = True
                if item.kind == "coin":
                    sound.play("coin")
                    winner.coins += item.value
                    winner.mvp_coins += item.value
                    p_col = P1_COLOR if winner.player_index == 0 else P2_COLOR
                    floating_texts.append(FloatingText(item.x, item.y - 14, f"{winner.label} +{item.value}G", p_col))
                elif item.kind == "hp_orb":
                    sound.play("potion")
                    h = winner.heal_hp(item.value)
                    floating_texts.append(FloatingText(winner.x, winner.y - 28, f"+{h} HP", GREEN))
                elif item.kind == "mp_orb":
                    sound.play("potion")
                    m = winner.restore_mp(item.value)
                    floating_texts.append(FloatingText(winner.x, winner.y - 28, f"+{m} MP", BLUE))
                elif item.kind == "haste_orb":
                    sound.play("potion")
                    winner.haste_timer = 7.0
                    floating_texts.append(FloatingText(winner.x, winner.y - 28, "SPEED UP!", CYAN))
                elif item.kind == "fury_orb":
                    sound.play("potion")
                    winner.fury_timer = 7.0
                    floating_texts.append(FloatingText(winner.x, winner.y - 28, "ATK UP!", ORANGE))

        # Golden Key collection in MAZE rooms!
        if self.room_type == "MAZE" and not self.cleared:
            for mk in self.maze_keys:
                if mk["collected"]:
                    continue
                for p in players:
                    if p.alive and math.hypot(p.x - mk["x"], p.y - mk["y"]) <= p.radius + 22:
                        mk["collected"] = True
                        sound.play("puzzle_clear")
                        got = sum(1 for k in self.maze_keys if k["collected"])
                        tot = len(self.maze_keys)
                        floating_texts.append(FloatingText(mk["x"], mk["y"] - 24, f"KEY {got}/{tot}!", GOLD, 1.2))
                        for _ in range(14):
                            ang = random.uniform(0, math.tau)
                            particles.append(Particle(mk["x"], mk["y"], math.cos(ang) * 95, math.sin(ang) * 95, GOLD, 4, 0.4))
                        break
            if all(k["collected"] for k in self.maze_keys):
                self.cleared = True
                sound.play("victory")
                ax, ay, aw, ah = ARENA_RECT
                self._spawn_coin_burst(ax + aw // 2, ay + 68, 4, 4 + self.level, spread=54)
                floating_texts.append(FloatingText(ax + aw // 2, ay + 60, "DOOR UNLOCKED! GRAB THE COINS!", GREEN, 2.0))
            return

        if self.cleared:
            return

        # Update player ice-floor flag
        for p in players:
            p.on_ice = bool(self.ice_rect and p.alive and self.ice_rect.collidepoint(p.x, p.y))

        # Check MONSTER, TREASURE, or BOSS clear condition (no free auto-heal; burst physical coins!)
        if self.room_type in ("MONSTER", "TREASURE", "BOSS"):
            if all(not e.alive for e in self.enemies):
                self.cleared = True
                sound.play("puzzle_clear")
                ax, ay, aw, ah = ARENA_RECT
                self._spawn_coin_burst(ax + aw // 2, ay + ah // 2 - 20, 2, 4 + self.level, spread=36)
                msg = "BOSS DEFEATED! GRAB THE LOOT!" if self.room_type == "BOSS" else "ROOM CLEAR!"
                floating_texts.append(FloatingText(ax + aw // 2, ay + 90, msg, GREEN, 2.0))
            return

        # ARCADE MINI-GAME ROOM logic
        if self.room_type == "MINIGAME":
            self._update_minigame(dt, players, sound, floating_texts, particles)
            return

        # PUZZLE ROOM logic
        if self.room_type == "PUZZLE":
            self.puzzle_timer -= dt
            if self.puzzle_timer <= 0:
                self.puzzle_timer = 0
                self.puzzle_failed = True
                self.cleared = True
                sound.play("error")
                for p in players:
                    if p.alive and not getattr(p, "creator_invulnerable", False):
                        p.hp = max(1.0, p.hp - p.max_hp * 0.2)
                self.wall_rects.clear()
                self.nd_rivers.clear()
                self.nd_bridges.clear()
                self.nd_hidden_traps.clear()
                self.nd_hazards.clear()
                self.traps.clear()
                self.crates.clear()
                self.ice_rect = None
                for p in players:
                    p.on_ice = False
                ax, ay, aw, ah = ARENA_RECT
                floating_texts.append(FloatingText(ax + aw // 2, ay + 95, "TIME UP! -20% MAX HP — EXIT OPEN", RED, 3.0))
                return

            self.puzzle_time_acc += dt
            if self.puzzle_variant == "MIRROR_BEAM":
                self._update_mirror_beam_puzzle(dt, players, sound, floating_texts, particles)
            elif self.puzzle_variant == "PRISM_SPLIT":
                self._update_prism_split_puzzle(dt, players, sound, floating_texts, particles)
            elif self.puzzle_variant == "RICOCHET_CANNON":
                self._update_ricochet_cannon_puzzle(dt, players, sound, floating_texts, particles)
            elif self.puzzle_variant == "CONSTELLATION":
                self._update_constellation_puzzle(dt, players, sound, floating_texts, particles)
            elif self.puzzle_variant == "COLOR_BREW":
                self._update_color_brew_puzzle(dt, players, sound, floating_texts, particles)
            elif self.puzzle_variant == "LAVA_BRIDGES":
                self._update_lava_bridges_puzzle(dt, players, sound, floating_texts, particles)
            elif self.puzzle_variant == "MEMORY_CHIMES":
                self._update_memory_chimes_puzzle(dt, players, sound, floating_texts, particles)
            elif self.puzzle_variant == "TELEPORT_GATE":
                self._update_teleport_gate_puzzle(dt, players, sound, floating_texts, particles)
            elif self.puzzle_variant == "ICE_CRATES":
                self._update_ice_crate_puzzle(dt, players, sound, floating_texts)
            elif self.puzzle_variant == "CRATES":
                self._update_crate_puzzle(dt, players, sound, floating_texts)
            elif self.puzzle_variant == "SEQUENCE":
                self._update_sequence_puzzle(dt, players, sound, floating_texts)
            elif self.puzzle_variant == "COOP_GATE":
                self._update_coop_gate_puzzle(dt, players, sound, floating_texts, particles)
            elif self.puzzle_variant == "DUAL_SYNC":
                self._update_dual_sync_puzzle(dt, players, sound, floating_texts, particles)
            elif self.puzzle_variant == "TARGET_ORBS":
                self._update_target_orbs_puzzle(dt, players, sound, floating_texts)
            elif self.puzzle_variant == "LIGHT_TILES":
                self._update_light_tiles_puzzle(players, sound, floating_texts, particles)
            elif self.puzzle_variant == "BULB_ORDER":
                self._update_bulb_order_puzzle(dt, players, sound, floating_texts, particles)
            elif self.puzzle_variant == "COLOR_PREVIEW":
                self._update_color_preview_puzzle(dt, players, sound, floating_texts, particles)
            elif self.puzzle_variant in ("VAULT_RESCUE", "BOULDER_GAUNTLET", "RIVER_SWAP", "FIREWATER_MAZE", "TRAP_FORTRESS"):
                self._update_nd_tactical_puzzle(dt, players, sound, floating_texts, particles)

    def _complete_puzzle(self, players, sound, floating_texts):
        self.cleared = True
        self.brew_carrying = [None, None]
        sound.play("puzzle_clear")
        ax, ay, aw, ah = ARENA_RECT
        self._spawn_coin_burst(ax + aw // 2, ay + 112, 5, 3 + self.level, spread=58)
        floating_texts.append(FloatingText(ax + aw // 2, ay + 82, "SOLVED! COINS DROPPED!", GREEN, 2.0))

    def _update_mirror_beam_puzzle(self, dt, players, sound, floating_texts, particles):
        for m in self.mirrors:
            m["cd"] = max(0.0, m["cd"] - dt)
            now_in = set()
            stepper = None
            for p in players:
                if p.alive and math.hypot(p.x - m["x"], p.y - m["y"]) < 38:
                    now_in.add(p.player_index)
                    stepper = p
            if (now_in - m["inside"]) and m["cd"] <= 0:
                m["state"] = 1 - m["state"]
                m["cd"] = 0.35
                sound.play("switch")
                if stepper is not None:
                    stepper.mvp_puzzles += 1
                floating_texts.append(FloatingText(m["x"], m["y"] - 28, "ROTATED!", CYAN, 0.55))
            m["inside"] = now_in

        hitting = self._recompute_laser_path()
        if hitting:
            self.laser_hit_timer += dt
            rx, ry = self.mirror_receiver
            if random.random() < 0.5:
                ang = random.uniform(0, math.tau)
                particles.append(Particle(rx, ry, math.cos(ang) * 90, math.sin(ang) * 90, GOLD, 4, 0.35))
            if self.laser_hit_timer >= 0.35:
                self._complete_puzzle(players, sound, floating_texts)
        else:
            self.laser_hit_timer = 0.0

    def _update_prism_split_puzzle(self, dt, players, sound, floating_texts, particles):
        for m in self.mirrors:
            m["cd"] = max(0.0, m["cd"] - dt)
            now_in = set()
            stepper = None
            for p in players:
                if p.alive and math.hypot(p.x - m["x"], p.y - m["y"]) < 38:
                    now_in.add(p.player_index)
                    stepper = p
            if (now_in - m["inside"]) and m["cd"] <= 0:
                m["state"] = 1 - m["state"]
                m["cd"] = 0.35
                sound.play("switch")
                if stepper is not None:
                    stepper.mvp_puzzles += 1
                floating_texts.append(FloatingText(m["x"], m["y"] - 28, "ROTATED!", CYAN, 0.55))
            m["inside"] = now_in

        both_hit = self._recompute_split_lasers()
        if both_hit:
            self.split_hit_timer += dt
            for rec in self.split_receivers:
                if random.random() < 0.5:
                    ang = random.uniform(0, math.tau)
                    particles.append(Particle(rec["x"], rec["y"], math.cos(ang) * 85, math.sin(ang) * 85, rec["col"], 4, 0.35))
            if self.split_hit_timer >= 0.35:
                self._complete_puzzle(players, sound, floating_texts)
        else:
            self.split_hit_timer = 0.0

    def _update_ricochet_cannon_puzzle(self, dt, players, sound, floating_texts, particles):
        ax, ay, aw, ah = ARENA_RECT
        top_bar_y = ay + 70

        # 1. Step on Left/Right Aim Gears
        for g in self.cannon_gears:
            g["cd"] = max(0.0, g["cd"] - dt)
            now_in = set()
            for p in players:
                if p.alive and math.hypot(p.x - g["x"], p.y - g["y"]) < 38:
                    now_in.add(p.player_index)
            if (now_in - g["inside"]) and g["cd"] <= 0:
                g["cd"] = 0.28
                self.cannon_idx = max(0, min(len(self.cannon_angles) - 1, self.cannon_idx + g["dir"]))
                self._recompute_cannon_preview()
                sound.play("switch")
                floating_texts.append(FloatingText(g["x"], g["y"] - 26, "AIM!", GOLD, 0.5))
            g["inside"] = now_in

        # 2. Step on FIRE Pad
        if self.cannon_fire_pad:
            fp = self.cannon_fire_pad
            fp["cd"] = max(0.0, fp["cd"] - dt)
            now_f = set()
            shooter = None
            for p in players:
                if p.alive and math.hypot(p.x - fp["x"], p.y - fp["y"]) < 40:
                    now_f.add(p.player_index)
                    shooter = p
            if (now_f - fp["inside"]) and fp["cd"] <= 0:
                self._fire_ricochet_cannon(sound, shooter)
            fp["inside"] = now_f

        # 3. Update active ricocheting plasma balls
        for b in self.cannon_balls:
            if not b["alive"]:
                continue
            b["x"] += b["vx"] * dt
            b["y"] += b["vy"] * dt

            # Bounce off Top Crystal Mirror Bar!
            if b["y"] <= top_bar_y and b["vy"] < 0:
                b["y"] = top_bar_y
                b["vy"] = -b["vy"]
                b["bounces"] += 1
                sound.play("switch")
                for _ in range(8):
                    ang = random.uniform(0, math.tau)
                    particles.append(Particle(b["x"], b["y"], math.cos(ang) * 90, math.sin(ang) * 90, CYAN, 3, 0.3))
            elif (b["x"] <= ax + 20 and b["vx"] < 0) or (b["x"] >= ax + aw - 20 and b["vx"] > 0):
                b["vx"] = -b["vx"]
                b["bounces"] += 1
                sound.play("switch")

            # Blocked by stone shield walls
            if any(wr.collidepoint(b["x"], b["y"]) for wr in self.wall_rects):
                b["alive"] = False
                for _ in range(8):
                    ang = random.uniform(0, math.tau)
                    particles.append(Particle(b["x"], b["y"], math.cos(ang) * 75, math.sin(ang) * 75, ORANGE, 3, 0.25))
                continue

            # Hit shielded Crystal Targets!
            for tgt in self.cannon_targets:
                if tgt["alive"] and math.hypot(b["x"] - tgt["x"], b["y"] - tgt["y"]) <= 32:
                    tgt["alive"] = False
                    b["alive"] = False
                    if b.get("owner") is not None:
                        b["owner"].mvp_puzzles += 2
                    sound.play("explode")
                    floating_texts.append(FloatingText(tgt["x"], tgt["y"] - 28, "DIRECT RICOCHET!", GOLD, 1.0))
                    for _ in range(18):
                        ang = random.uniform(0, math.tau)
                        particles.append(Particle(tgt["x"], tgt["y"], math.cos(ang) * 120, math.sin(ang) * 120, CYAN, 5, 0.45))
                    break

            if b["y"] > ay + ah or b["bounces"] > 3:
                b["alive"] = False

        self.cannon_balls = [b for b in self.cannon_balls if b["alive"]]
        if self.cannon_targets and all(not t["alive"] for t in self.cannon_targets):
            self._complete_puzzle(players, sound, floating_texts)

    def _update_constellation_puzzle(self, dt, players, sound, floating_texts, particles):
        for p in players:
            if not p.alive:
                continue
            for node in self.star_nodes:
                if not node["lit"] and node["num"] == self.star_next:
                    if math.hypot(p.x - node["x"], p.y - node["y"]) < 40:
                        node["lit"] = True
                        self.star_next += 1
                        self.star_carrier = p.player_index
                        p.mvp_puzzles += 1
                        sound.play("coin")
                        floating_texts.append(FloatingText(node["x"], node["y"] - 28, f"STAR #{node['num']}!", GOLD, 0.8))
                        for _ in range(12):
                            ang = random.uniform(0, math.tau)
                            particles.append(Particle(node["x"], node["y"], math.cos(ang) * 95, math.sin(ang) * 95, GOLD, 4, 0.4))
                        if self.star_next > len(self.star_nodes):
                            self._complete_puzzle(players, sound, floating_texts)
                            return

    def _update_color_brew_puzzle(self, dt, players, sound, floating_texts, particles):
        # Pick up elemental gem essence from corner pedestals
        for p in players:
            if not p.alive:
                self.brew_carrying[p.player_index] = None
                continue
            for src in self.brew_sources:
                if math.hypot(p.x - src["x"], p.y - src["y"]) < 40:
                    cur = self.brew_carrying[p.player_index]
                    if cur is None or cur["name"] != src["name"]:
                        self.brew_carrying[p.player_index] = src
                        sound.play("switch")
                        floating_texts.append(FloatingText(p.x, p.y - 34, f"GOT {src['name']}!", src["col"], 0.7))

            # Deliver carried essence into center Alchemy Cauldron!
            held = self.brew_carrying[p.player_index]
            if held is not None and self.brew_cauldron:
                cx0, cy0 = self.brew_cauldron
                if math.hypot(p.x - cx0, p.y - cy0) < 54 and self.brew_step < len(self.brew_recipe):
                    needed = self.brew_recipe[self.brew_step]
                    if held["name"] == needed["name"]:
                        self.brew_carrying[p.player_index] = None
                        self.brew_liquid_col = needed["col"]
                        self.brew_step += 1
                        p.mvp_puzzles += 1
                        sound.play("potion")
                        floating_texts.append(FloatingText(cx0, cy0 - 40, f"BREWED {self.brew_step}/3!", needed["col"], 0.9))
                        for _ in range(16):
                            ang = random.uniform(0, math.tau)
                            particles.append(Particle(cx0, cy0, math.cos(ang) * 110, math.sin(ang) * 110, needed["col"], 5, 0.45))
                        if self.brew_step >= len(self.brew_recipe):
                            self._complete_puzzle(players, sound, floating_texts)
                            return
                    else:
                        self.brew_carrying[p.player_index] = None
                        sound.play("error")
                        floating_texts.append(FloatingText(cx0, cy0 - 40, f"NEED {needed['name']}!", needed["col"], 0.85))

    def _update_lava_bridges_puzzle(self, dt, players, sound, floating_texts, particles):
        # 1. Molten Lava Hazard: touching open lava off the bridge deals burn damage & bounces hero back to bank!
        for p in players:
            if not p.alive:
                continue
            p_box = pygame.Rect(int(p.x - p.radius + 3), int(p.y - p.radius + 3), (p.radius - 3) * 2, (p.radius - 3) * 2)
            for r_idx, rv in enumerate(self.lava_rivers):
                if not p_box.colliderect(rv):
                    continue
                bridge = next((b for b in self.lava_bridges if b["river_idx"] == r_idx and b["open"]), None)
                if bridge is not None:
                    br = bridge["rect"]
                    if br.top + 8 <= p.y <= br.bottom - 8:
                        continue  # Safely walking across lowered wooden drawbridge!

                # Stepped into molten lava! Cancel dash, burn HP, and knock back onto entry riverbank!
                from_left = (p.x - p.facing[0] * 18) < rv.centerx
                p.dash_timer = 0.0
                if from_left:
                    p.x = float(rv.left - p.radius - 6)
                else:
                    p.x = float(rv.right + p.radius + 6)
                p.take_damage(10 + self.level * 2, sound, floating_texts, ignore_invuln=True)
                floating_texts.append(FloatingText(p.x, p.y - 38, "LAVA BURN!", ORANGE, 0.8))
                for _ in range(12):
                    ang = random.uniform(0, math.tau)
                    particles.append(Particle(rv.centerx, p.y, math.cos(ang) * 105, math.sin(ang) * 105, ORANGE, 4, 0.35))
                break

        # 2. Gear Switch lowers East Drawbridge
        for sw in self.color_switches:
            if not sw["pressed"]:
                presser = next((p for p in players if p.alive and math.hypot(p.x - sw["x"], p.y - sw["y"]) < 38), None)
                if presser is not None:
                    sw["pressed"] = True
                    presser.mvp_puzzles += 1
                    sound.play("switch")
                    for b in self.lava_bridges:
                        b["open"] = True
                    floating_texts.append(FloatingText(sw["x"], sw["y"] - 28, "EAST BRIDGE LOWERED!", GOLD, 1.2))

        for gk in self.gate_keys:
            if gk["collected"]:
                continue
            for p in players:
                if p.alive and math.hypot(p.x - gk["x"], p.y - gk["y"]) < 36:
                    gk["collected"] = True
                    p.mvp_puzzles += 1
                    sound.play("coin")
                    kcol = CYAN if gk["color"] == "blue" else RED
                    floating_texts.append(FloatingText(gk["x"], gk["y"] - 26, f"{gk['color'].upper()} KEY!", kcol, 1.0))
                    for _ in range(12):
                        ang = random.uniform(0, math.tau)
                        particles.append(Particle(gk["x"], gk["y"], math.cos(ang) * 90, math.sin(ang) * 90, kcol, 4, 0.4))
                    break

        if all(k["collected"] for k in self.gate_keys):
            for b in self.lava_bridges:
                b["open"] = True
            self._complete_puzzle(players, sound, floating_texts)

    def _update_memory_chimes_puzzle(self, dt, players, sound, floating_texts, particles):
        for pad in self.chime_pads:
            pad["flash"] = max(0.0, pad["flash"] - dt)

        round_len = self.chime_round + 1  # Round 1 = 2 notes, Round 2 = 3 notes
        # Playback phase: flash the target chime sequence clearly!
        if self.chime_playback_idx < round_len:
            self.chime_playback_timer -= dt
            if self.chime_playback_timer <= 0:
                pad_i = self.chime_seq[self.chime_playback_idx]
                self.chime_pads[pad_i]["flash"] = 0.48
                sound.play("switch")
                self.chime_playback_idx += 1
                self.chime_playback_timer = 0.62
            return

        # Player input phase: step on pads in the flashed order!
        now_inside = set()
        for p in players:
            if not p.alive:
                continue
            for idx_p, pad in enumerate(self.chime_pads):
                if math.hypot(p.x - pad["x"], p.y - pad["y"]) < 42:
                    now_inside.add((p.player_index, idx_p))

        newly_stepped = now_inside - self.chime_inside
        self.chime_inside = now_inside

        for _, idx_p in newly_stepped:
            expected = self.chime_seq[self.chime_input_idx]
            pad = self.chime_pads[idx_p]
            pad["flash"] = 0.42
            if idx_p == expected:
                self.chime_input_idx += 1
                sound.play("coin")
                floating_texts.append(FloatingText(pad["x"], pad["y"] - 30, f"NOTE {self.chime_input_idx}/{round_len}!", pad["col"], 0.7))
                for _ in range(10):
                    ang = random.uniform(0, math.tau)
                    particles.append(Particle(pad["x"], pad["y"], math.cos(ang) * 85, math.sin(ang) * 85, pad["col"], 4, 0.35))
                if self.chime_input_idx >= round_len:
                    if self.chime_round >= 2:
                        self._complete_puzzle(players, sound, floating_texts)
                        return
                    self.chime_round += 1
                    self.chime_input_idx = 0
                    self.chime_playback_idx = 0
                    self.chime_playback_timer = 0.75
                    ax, ay, aw, ah = ARENA_RECT
                    floating_texts.append(FloatingText(ax + aw // 2, ay + 78, "ROUND 2! WATCH THE CHIMES!", GOLD, 1.1))
                break
            else:
                # Forgiving replay!
                sound.play("error")
                self.chime_input_idx = 0
                self.chime_playback_idx = 0
                self.chime_playback_timer = 0.65
                floating_texts.append(FloatingText(pad["x"], pad["y"] - 30, "WATCH AGAIN!", GOLD, 0.85))
                break

    def _update_teleport_gate_puzzle(self, dt, players, sound, floating_texts, particles):
        for idx, p in enumerate(players):
            self.tp_cooldowns[idx] = max(0.0, self.tp_cooldowns[idx] - dt)
            if not p.alive or self.tp_cooldowns[idx] > 0:
                continue
            for tp in self.teleporters:
                if math.hypot(p.x - tp["ax"], p.y - tp["ay"]) < 30:
                    p.x, p.y = float(tp["bx"]), float(tp["by"])
                    self.tp_cooldowns[idx] = 0.85
                    sound.play("switch")
                    floating_texts.append(FloatingText(p.x, p.y - 30, "WARP!", tp["col"], 0.7))
                    for _ in range(12):
                        ang = random.uniform(0, math.tau)
                        particles.append(Particle(p.x, p.y, math.cos(ang) * 95, math.sin(ang) * 95, tp["col"], 4, 0.35))
                    break
                elif math.hypot(p.x - tp["bx"], p.y - tp["by"]) < 30:
                    p.x, p.y = float(tp["ax"]), float(tp["ay"])
                    self.tp_cooldowns[idx] = 0.85
                    sound.play("switch")
                    floating_texts.append(FloatingText(p.x, p.y - 30, "WARP!", tp["col"], 0.7))
                    for _ in range(12):
                        ang = random.uniform(0, math.tau)
                        particles.append(Particle(p.x, p.y, math.cos(ang) * 95, math.sin(ang) * 95, tp["col"], 4, 0.35))
                    break

        for sw in self.color_switches:
            if sw["pressed"]:
                continue
            if any(p.alive and math.hypot(p.x - sw["x"], p.y - sw["y"]) < 36 for p in players):
                sw["pressed"] = True
                sound.play("switch")
                col_c = RED if sw["color"] == "red" else CYAN
                floating_texts.append(FloatingText(sw["x"], sw["y"] - 28, f"{sw['color'].upper()} GATE OPEN!", col_c, 1.1))
                for g in self.color_gates:
                    if g["color"] == sw["color"] or (sw["color"] == "red" and g["color"] == "blue"):
                        g["open"] = True

        for gk in self.gate_keys:
            if gk["collected"]:
                continue
            for p in players:
                if p.alive and math.hypot(p.x - gk["x"], p.y - gk["y"]) < 36:
                    gk["collected"] = True
                    sound.play("coin")
                    kcol = CYAN if gk["color"] == "blue" else RED
                    floating_texts.append(FloatingText(gk["x"], gk["y"] - 26, f"{gk['color'].upper()} KEY!", kcol, 1.0))
                    for _ in range(12):
                        ang = random.uniform(0, math.tau)
                        particles.append(Particle(gk["x"], gk["y"], math.cos(ang) * 90, math.sin(ang) * 90, kcol, 4, 0.4))
                    break

        if all(k["collected"] for k in self.gate_keys):
            for g in self.color_gates:
                g["open"] = True
            self._complete_puzzle(players, sound, floating_texts)

    def _update_ice_crate_puzzle(self, dt, players, sound, floating_texts):
        for cr in self.crates:
            if any(math.hypot(cr.x - tx, cr.y - ty) < 4.0 for tx, ty in self.crate_targets):
                cr.vx = 0.0
                cr.vy = 0.0
                continue

            if math.hypot(cr.vx, cr.vy) > 12.0:
                cr.push(cr.vx * dt, cr.vy * dt, ARENA_RECT, self.crates, self.wall_rects)
                if not (self.ice_rect and self.ice_rect.collidepoint(cr.x, cr.y)):
                    cr.vx *= max(0.0, 1.0 - 9.0 * dt)
                    cr.vy *= max(0.0, 1.0 - 9.0 * dt)
                else:
                    cr.vx *= max(0.0, 1.0 - 0.55 * dt)
                    cr.vy *= max(0.0, 1.0 - 0.55 * dt)
            else:
                cr.vx = 0.0
                cr.vy = 0.0
                for p in players:
                    if not p.alive:
                        continue
                    dx = cr.x - p.x
                    dy = cr.y - p.y
                    dist = math.hypot(dx, dy)
                    min_d = p.radius + cr.size * 0.58
                    if 0.01 < dist < min_d:
                        if abs(dx) >= abs(dy):
                            cr.vx = 340.0 if dx > 0 else -340.0
                            cr.vy = 0.0
                        else:
                            cr.vx = 0.0
                            cr.vy = 340.0 if dy > 0 else -340.0
                        sound.play("switch")
                        break

            for tx, ty in self.crate_targets:
                if math.hypot(cr.x - tx, cr.y - ty) < 48:
                    if not any(oc is not cr and math.hypot(oc.x - tx, oc.y - ty) < 10 for oc in self.crates):
                        cr.x, cr.y = float(tx), float(ty)
                        cr.vx = 0.0
                        cr.vy = 0.0
                        sound.play("switch")
                        floating_texts.append(FloatingText(tx, ty - 28, "LOCKED IN!", GREEN, 0.8))
                        break

        matched = sum(
            1 for (tx, ty) in self.crate_targets
            if any(math.hypot(cr.x - tx, cr.y - ty) < 30 for cr in self.crates)
        )
        if matched == len(self.crate_targets):
            self._complete_puzzle(players, sound, floating_texts)

    def _update_crate_puzzle(self, dt, players, sound, floating_texts):
        for cr in self.crates:
            # If crate is already snapped onto a target pad, keep it locked cleanly!
            if any(math.hypot(cr.x - tx, cr.y - ty) < 4.0 for tx, ty in self.crate_targets):
                continue
            for p in players:
                if not p.alive:
                    continue
                cr.push_from_player(p, ARENA_RECT, self.crates)

            # Magnetic auto-snap onto nearby empty target pad (within 46px)!
            for tx, ty in self.crate_targets:
                if math.hypot(cr.x - tx, cr.y - ty) < 46:
                    if not any(oc is not cr and math.hypot(oc.x - tx, oc.y - ty) < 10 for oc in self.crates):
                        cr.x, cr.y = float(tx), float(ty)
                        sound.play("switch")
                        floating_texts.append(FloatingText(tx, ty - 28, "LOCKED IN!", GREEN, 0.8))
                        break

        # Check if every target has a crate snapped onto it
        matched = 0
        for tx, ty in self.crate_targets:
            if any(math.hypot(cr.x - tx, cr.y - ty) < 32 for cr in self.crates):
                matched += 1
        if matched == len(self.crate_targets):
            self._complete_puzzle(players, sound, floating_texts)

    def _update_sequence_puzzle(self, dt, players, sound, floating_texts):
        for sw in self.seq_switches:
            sw["cooldown"] = max(0.0, sw["cooldown"] - dt)
            if sw["activated"] or sw["cooldown"] > 0:
                continue
            for p in players:
                if p.alive and math.hypot(p.x - sw["x"], p.y - sw["y"]) < 38:
                    if sw["num"] == self.seq_next:
                        sw["activated"] = True
                        self.seq_next += 1
                        sound.play("switch")
                        floating_texts.append(FloatingText(sw["x"], sw["y"] - 28, f"#{sw['num']} OK!", GREEN))
                        if self.seq_next > len(self.seq_switches):
                            self._complete_puzzle(players, sound, floating_texts)
                    else:
                        # Forgiving hint: no full reset on accidental touch!
                        sw["cooldown"] = 1.0
                        floating_texts.append(FloatingText(sw["x"], sw["y"] - 28, f"Step #{self.seq_next} First!", GOLD, 0.75))
                    break

    def _update_coop_gate_puzzle(self, dt, players, sound, floating_texts, particles):
        any_pressed = False
        for pl in self.coop_plates:
            was = pl["pressed"]
            pl["pressed"] = any(p.alive and math.hypot(p.x - pl["x"], p.y - pl["y"]) < 42 for p in players)
            if pl["pressed"]:
                any_pressed = True
                if not was:
                    sound.play("switch")
        if any_pressed:
            # Long 5.5s open latch so players breeze right through!
            self.coop_gate_open_timer = 5.5
        else:
            self.coop_gate_open_timer = max(0.0, self.coop_gate_open_timer - dt)

        for cry in self.coop_crystals:
            if cry["collected"]:
                continue
            for p in players:
                if p.alive and math.hypot(p.x - cry["x"], p.y - cry["y"]) < 40:
                    cry["collected"] = True
                    sound.play("coin")
                    floating_texts.append(FloatingText(cry["x"], cry["y"] - 24, "CRYSTAL!", CYAN))
                    for _ in range(10):
                        ang = random.uniform(0, math.tau)
                        particles.append(Particle(cry["x"], cry["y"], math.cos(ang) * 90, math.sin(ang) * 90, CYAN, 4, 0.45))

        if all(c["collected"] for c in self.coop_crystals):
            self._complete_puzzle(players, sound, floating_texts)

    def _update_dual_sync_puzzle(self, dt, players, sound, floating_texts, particles):
        active_cnt = 0
        for ring in self.sync_rings:
            was = ring["active"]
            ring["active"] = any(p.alive and math.hypot(p.x - ring["x"], p.y - ring["y"]) < 54 for p in players)
            if ring["active"]:
                active_cnt += 1
                if not was:
                    sound.play("switch")

        alive_players = sum(1 for p in players if p.alive)
        needed = min(2, max(1, alive_players))
        if active_cnt >= needed:
            self.sync_progress += dt
            if random.random() < 0.4:
                for ring in self.sync_rings:
                    if ring["active"]:
                        particles.append(Particle(ring["x"] + random.uniform(-24, 24), ring["y"] + random.uniform(-24, 24),
                                                  0, -55, ring["col"], 3, 0.35))
        else:
            self.sync_progress = max(0.0, self.sync_progress - dt * 0.8)

        if self.sync_progress >= 1.8:
            self._complete_puzzle(players, sound, floating_texts)

    def _update_target_orbs_puzzle(self, dt, players, sound, floating_texts):
        for tgt in self.puzzle_targets:
            tgt.update(dt, self.puzzle_time_acc, ARENA_RECT)
        if all(not t.alive for t in self.puzzle_targets):
            self._complete_puzzle(players, sound, floating_texts)

    def _update_light_tiles_puzzle(self, players, sound, floating_texts, particles):
        for tile in self.light_tiles:
            if tile["lit"]:
                continue
            for p in players:
                if p.alive and abs(p.x - tile["x"]) < 38 and abs(p.y - tile["y"]) < 38:
                    tile["lit"] = True
                    sound.play("switch")
                    for _ in range(8):
                        ang = random.uniform(0, math.tau)
                        particles.append(Particle(tile["x"], tile["y"], math.cos(ang) * 75, math.sin(ang) * 75, GREEN, 3, 0.32))
                    break
        if all(t["lit"] for t in self.light_tiles):
            self._complete_puzzle(players, sound, floating_texts)

    def _update_bulb_order_puzzle(self, dt, players, sound, floating_texts, particles):
        if self.nd_feedback_timer > 0:
            self.nd_feedback_timer = max(0.0, self.nd_feedback_timer - dt)
            if self.nd_feedback_timer <= 0:
                self.nd_feedback = ""

        current_touched = set()
        stepper_map = {}
        for sw in self.nd_switches:
            ck = sw["color_key"]
            touched = False
            for p in players:
                if p.alive and sw["rect"].inflate(10, 10).collidepoint(p.x, p.y):
                    touched = True
                    stepper_map[ck] = p
            if touched:
                current_touched.add(ck)
            is_lit = (ck in self.nd_lit_colors)
            sw["activated"] = is_lit
            sw["down"] = is_lit or touched

        newly = [ck for ck in current_touched if ck not in self.nd_prev_touched and ck not in self.nd_lit_colors]
        self.nd_prev_touched = current_touched
        if not newly:
            return

        chosen = newly[0]
        expected = self.nd_target_seq[len(self.nd_lit_colors)]
        actor = stepper_map.get(chosen)
        if chosen == expected:
            self.nd_lit_colors.append(chosen)
            if actor is not None:
                actor.mvp_puzzles += 1
            sound.play("switch")
            self.nd_feedback = f"Correct: {chosen.upper()} ({len(self.nd_lit_colors)}/{len(self.nd_target_seq)}) — Bulb Lit!"
            self.nd_feedback_timer = 1.6
            sw_hit = next((s for s in self.nd_switches if s["color_key"] == chosen), None)
            if sw_hit:
                floating_texts.append(FloatingText(sw_hit["rect"].centerx, sw_hit["rect"].top - 16, f"{chosen.upper()} OK!", GREEN, 0.75))
                for _ in range(10):
                    ang = random.uniform(0, math.tau)
                    particles.append(Particle(sw_hit["rect"].centerx, sw_hit["rect"].centery, math.cos(ang) * 90, math.sin(ang) * 90, sw_hit["color"], 4, 0.35))
            if len(self.nd_lit_colors) >= len(self.nd_target_seq):
                self._complete_puzzle(players, sound, floating_texts)
        else:
            sound.play("error")
            self.nd_lit_colors.clear()
            for sw in self.nd_switches:
                sw["activated"] = False
            self.nd_feedback = f"Wrong ({chosen.upper()})! Bulbs reset — secret order stays the same!"
            self.nd_feedback_timer = 2.2

    def _update_color_preview_puzzle(self, dt, players, sound, floating_texts, particles):
        if self.nd_feedback_timer > 0:
            self.nd_feedback_timer = max(0.0, self.nd_feedback_timer - dt)
            if self.nd_feedback_timer <= 0:
                self.nd_feedback = ""

        in_preview = self.nd_preview_timer > 0
        if in_preview:
            self.nd_preview_timer = max(0.0, self.nd_preview_timer - dt)
            in_preview = self.nd_preview_timer > 0

        current_touched = set()
        stepper_map = {}
        for sw in self.nd_switches:
            ck = sw["color_key"]
            touched = False
            for p in players:
                if p.alive and sw["rect"].inflate(10, 10).collidepoint(p.x, p.y):
                    touched = True
                    stepper_map[ck] = p
            if touched:
                current_touched.add(ck)
            is_lit = (ck in self.nd_lit_colors)
            sw["activated"] = is_lit
            sw["down"] = is_lit or (touched and not in_preview)

        newly = [ck for ck in current_touched if ck not in self.nd_prev_touched and ck not in self.nd_lit_colors]
        self.nd_prev_touched = current_touched
        if in_preview or not newly:
            return

        chosen = newly[0]
        expected = self.nd_target_seq[len(self.nd_lit_colors)]
        actor = stepper_map.get(chosen)
        if chosen == expected:
            self.nd_lit_colors.append(chosen)
            if actor is not None:
                actor.mvp_puzzles += 1
            sound.play("switch")
            self.nd_feedback = f"Good: {chosen.upper()} ({len(self.nd_lit_colors)}/{len(self.nd_target_seq)})!"
            self.nd_feedback_timer = 1.4
            if len(self.nd_lit_colors) >= len(self.nd_target_seq):
                self._complete_puzzle(players, sound, floating_texts)
        else:
            sound.play("error")
            self.nd_lit_colors.clear()
            for sw in self.nd_switches:
                sw["activated"] = False
            old_seq = self.nd_target_seq.copy()
            random.shuffle(self.nd_target_seq)
            if self.nd_target_seq == old_seq:
                self.nd_target_seq = self.nd_target_seq[1:] + self.nd_target_seq[:1]
            self.nd_preview_timer = 4.5
            self.nd_feedback = f"Wrong ({chosen.upper()})! Memorize the NEW order!"
            self.nd_feedback_timer = 4.5

    def _update_nd_tactical_puzzle(self, dt, players, sound, floating_texts, particles):
        ax, ay, aw, ah = ARENA_RECT
        obs = self.get_solid_obstacles()

        # 1. Flame Grate, Periodic Laser & Rhythmic Spike Hazards
        for hz in self.nd_hazards:
            hz["phase"] += dt
            active = False
            if hz["kind"] == "flame":
                cyc = hz["phase"] % 2.6
                active = (cyc >= 1.65)
            elif hz["kind"] == "laser":
                cyc = hz["phase"] % 2.4
                active = (cyc < 1.2)
            elif hz["kind"] == "spikes":
                cyc = hz["phase"] % 2.8
                active = (cyc < 1.45)
            for idx, p in enumerate(players):
                hz["hit_cd"][idx] = max(0.0, hz["hit_cd"][idx] - dt)
                if active and p.alive and hz["hit_cd"][idx] <= 0:
                    p_box = pygame.Rect(int(p.x - p.radius + 3), int(p.y - p.radius + 3), (p.radius - 3) * 2, (p.radius - 3) * 2)
                    if p_box.colliderect(hz["rect"]):
                        hz["hit_cd"][idx] = 0.75
                        p.take_damage(hz["dmg"], sound, floating_texts)

        # 2. Hidden Corridor Rolling Boulder & Fireball Traps
        for ht in self.nd_hidden_traps:
            ht["cd"] = max(0.0, ht["cd"] - dt)
            if ht["cd"] <= 0:
                for p in players:
                    if p.alive and ht["trig"].collidepoint(p.x, p.y):
                        ht["cd"] = 2.4
                        rad_s = 19 if ht["kind"] == "boulder" else 14
                        ht["shots"].append({"x": float(ht["spawn"][0]), "y": float(ht["spawn"][1]), "r": rad_s, "hit": set()})
                        sound.play("fireball")
                        break
            alive_shots = []
            for sh in ht["shots"]:
                sh["x"] += ht["vx"] * dt
                sh["y"] += ht["vy"] * dt
                s_rect = pygame.Rect(int(sh["x"] - sh["r"]), int(sh["y"] - sh["r"]), sh["r"] * 2, sh["r"] * 2)
                for p in players:
                    if p.alive and p.player_index not in sh["hit"]:
                        if math.hypot(p.x - sh["x"], p.y - sh["y"]) <= p.radius + sh["r"] - 2:
                            sh["hit"].add(p.player_index)
                            p.take_damage(ht["dmg"], sound, floating_texts)
                out = (sh["x"] < ax + 10 or sh["x"] > ax + aw - 10 or sh["y"] < ay + 10 or sh["y"] > ay + ah - 10)
                hit_w = any(
                    s_rect.colliderect(w) for w in self.wall_rects
                    if not (w.left <= ht["spawn"][0] <= w.right and w.top <= ht["spawn"][1] <= w.bottom)
                )
                if not out and not hit_w:
                    alive_shots.append(sh)
            ht["shots"] = alive_shots

        # 3. Pushable Crates (respecting walls & active river blocks!)
        for cr in self.crates:
            for p in players:
                if not p.alive:
                    continue
                cr.push_from_player(p, ARENA_RECT, self.crates, wall_rects=obs)

        # 4. Dynamic 1-Way / 2-Way Teleporters
        for tp in self.nd_teleporters:
            for idx, p in enumerate(players):
                tp["cd"][idx] = max(0.0, tp["cd"][idx] - dt)
                if not tp["active"] or not p.alive or tp["cd"][idx] > 0:
                    continue
                if tp["a"].inflate(6, 6).collidepoint(p.x, p.y):
                    p.x, p.y = float(tp["b"].centerx), float(tp["b"].centery)
                    tp["cd"][idx] = 1.15
                    sound.play("switch")
                    floating_texts.append(FloatingText(p.x, p.y - 28, "WARP!", tp["color"], 0.6))
                elif (not tp["one_way"]) and tp["b"].inflate(6, 6).collidepoint(p.x, p.y):
                    p.x, p.y = float(tp["a"].centerx), float(tp["a"].centery)
                    tp["cd"][idx] = 1.15
                    sound.play("switch")
                    floating_texts.append(FloatingText(p.x, p.y - 28, "WARP!", tp["color"], 0.6))

        # 5. Evaluate Hold / Toggle Switches (Players OR Crates!)
        for sw in self.nd_switches:
            if "cd" in sw:
                sw["cd"] = max(0.0, sw["cd"] - dt)
            sense = sw["rect"].inflate(10, 10)
            pressed = (
                any(p.alive and sense.collidepoint(p.x, p.y) for p in players)
                or any(sense.colliderect(c.rect) for c in self.crates)
            )
            if sw["target"] == "toggle_bridges":
                if pressed and not sw["down"] and sw.get("cd", 0.0) <= 0:
                    # First press deploys A; later presses alternate A/B.
                    next_idx = 1 if self.nd_bridges[0]["active"] else 0
                    for idx, br in enumerate(self.nd_bridges):
                        br["active"] = idx == next_idx
                    sw["cd"] = 0.45
                    sound.play("switch")
                    floating_texts.append(FloatingText(sw["rect"].centerx, sw["rect"].top - 16, f"BRIDGE {'AB'[next_idx]} OPEN!", ORANGE, 0.8))
                sw["down"] = pressed
                sw["activated"] = pressed
            elif sw["hold"]:
                if pressed and not sw["activated"]:
                    sound.play("switch")
                sw["activated"] = pressed
                sw["down"] = pressed
            else:
                if pressed and not sw["activated"]:
                    sw["activated"] = True
                    sound.play("switch")
                sw["down"] = sw["activated"] or pressed

        # Sync switches to matching Gates & Rescue Teleporters!
        target_ids = {sw["target"] for sw in self.nd_switches if sw["target"] != "toggle_bridges"}
        for tid in target_ids:
            all_on = all(sw["activated"] for sw in self.nd_switches if sw["target"] == tid)
            for g in self.color_gates:
                if g.get("id") == tid:
                    g["open"] = all_on
            for tp in self.nd_teleporters:
                if tp.get("id") == tid:
                    tp["active"] = all_on

        # 6. Collect Keys -> Clear Puzzle when all keys collected!
        for gk in self.gate_keys:
            if gk["collected"]:
                continue
            for p in players:
                if p.alive and math.hypot(p.x - gk["x"], p.y - gk["y"]) <= p.radius + 24:
                    gk["collected"] = True
                    p.mvp_puzzles += 1
                    sound.play("coin")
                    floating_texts.append(FloatingText(gk["x"], gk["y"] - 24, "KEY!", GOLD, 0.9))
                    for _ in range(12):
                        ang = random.uniform(0, math.tau)
                        particles.append(Particle(gk["x"], gk["y"], math.cos(ang) * 95, math.sin(ang) * 95, GOLD, 4, 0.4))
                    break

        if self.gate_keys and all(k["collected"] for k in self.gate_keys):
            self._complete_puzzle(players, sound, floating_texts)

    def draw_props(self, surface, font_sm, font_md, time_sec):
        # Exit portal at top of arena
        door_label = "NEXT LEVEL" if (self.room_type == "BOSS" and self.level < 5) else (
            "ESCAPE!" if (self.room_type == "BOSS" and self.level == 5) else "FLOOR MAP"
        )
        draw_exit_door(surface, self.exit_rect, self.cleared, door_label, font_sm, time_sec)

        # Gleaming Ice Rink Floor (drawn underneath walls & crates!)
        if self.ice_rect:
            ice_tile = get_dungeon_tile("ice", (52, 52), keep_aspect=False)
            if ice_tile is not None:
                prev_clip = surface.get_clip()
                surface.set_clip(self.ice_rect)
                for iy in range(self.ice_rect.top, self.ice_rect.bottom, 52):
                    for ix in range(self.ice_rect.left, self.ice_rect.right, 52):
                        surface.blit(ice_tile, (ix, iy))
                surface.set_clip(prev_clip)
            else:
                pygame.draw.rect(surface, (145, 215, 245), self.ice_rect, border_radius=10)
            pygame.draw.rect(surface, CYAN, self.ice_rect, 3, border_radius=8)

        # Interior stone pillars & maze walls
        for wr in self.wall_rects:
            draw_maze_wall(surface, wr, self.level)

        # Boss Arena Swirl Teleporters (Lv2 Crypt Warden & Lv5 Shadow Dragon!)
        if self.room_type == "BOSS" and self.teleporters:
            for tp in self.teleporters:
                tp_img = get_dungeon_tile(tp["tile"], (52, 52), keep_aspect=True)
                angle_rot = (time_sec * 95.0) % 360.0
                for px, py in ((tp["ax"], tp["ay"]), (tp["bx"], tp["by"])):
                    pulse = 27 + int(math.sin(time_sec * 6.0) * 3)
                    pygame.draw.circle(surface, tp["col"], (int(px), int(py)), pulse, 2)
                    if tp_img is not None:
                        rot = pygame.transform.rotate(tp_img, angle_rot)
                        surface.blit(rot, rot.get_rect(center=(int(px), int(py))))

        # Turbo speed pads, spike traps, smashable chests & explosive barrels
        for pad in self.speed_pads:
            draw_speed_pad(surface, pad, time_sec)
        for trap in self.traps:
            trap.draw(surface)
        for ch in self.chests:
            draw_treasure_chest(surface, ch.x, ch.y, ch.opened, ch.hit_flash, time_sec)
        for br in self.barrels:
            if not br.exploded:
                draw_explosive_barrel(surface, br.x, br.y, br.fuse_timer, time_sec)

        # Golden Keys in Maze rooms
        for mk in self.maze_keys:
            if not mk["collected"]:
                draw_golden_key(surface, mk["x"], mk["y"], time_sec)

        # Dropped coins/orbs
        for item in self.drops:
            if not item.collected:
                item.draw(surface, time_sec)

        # Puzzle visuals
        if self.room_type == "PUZZLE":
            if self.puzzle_variant == "MIRROR_BEAM":
                # 1. Glowing Multi-Layer Arcane Laser Beam
                if len(self.laser_points) >= 2:
                    beam_col = GREEN if self.cleared else CYAN
                    for i in range(len(self.laser_points) - 1):
                        p_a = (int(self.laser_points[i][0]), int(self.laser_points[i][1]))
                        p_b = (int(self.laser_points[i + 1][0]), int(self.laser_points[i + 1][1]))
                        pygame.draw.line(surface, beam_col, p_a, p_b, 7)
                        pygame.draw.line(surface, WHITE, p_a, p_b, 2)

                # 2. Golden Arcane Emitter Turret
                if self.mirror_emitter:
                    ex, ey = int(self.mirror_emitter[0]), int(self.mirror_emitter[1])
                    pygame.draw.circle(surface, (52, 62, 86), (ex, ey), 24)
                    pygame.draw.circle(surface, GOLD, (ex, ey), 24, 3)
                    pygame.draw.circle(surface, CYAN, (ex + 8, ey), 8)
                    pygame.draw.circle(surface, WHITE, (ex + 8, ey), 4)

                # 3. Crystal Receiver Pedestal
                if self.mirror_receiver:
                    rx, ry = int(self.mirror_receiver[0]), int(self.mirror_receiver[1])
                    lit = self.cleared or self.laser_hit_timer > 0
                    pulse = int(math.sin(time_sec * 8.0) * 4)
                    pygame.draw.circle(surface, GREEN if lit else PURPLE, (rx, ry), 28 + pulse, 2)
                    ped = get_dungeon_tile("crystal_pedestal", (54, 54), keep_aspect=True)
                    if ped is not None:
                        surface.blit(ped, ped.get_rect(center=(rx, ry)))
                    else:
                        pygame.draw.circle(surface, GREEN if lit else PURPLE, (rx, ry), 18)

                # 4. Rotatable 45° Crystal Mirror Prisms ('/' or '\\')
                for m in self.mirrors:
                    mx, my = int(m["x"]), int(m["y"])
                    pygame.draw.circle(surface, (36, 44, 64), (mx, my), 26)
                    pygame.draw.circle(surface, GOLD, (mx, my), 26, 2)
                    if m["state"] == 0:  # '/'
                        a1, a2 = (mx - 16, my + 16), (mx + 16, my - 16)
                    else:  # '\\'
                        a1, a2 = (mx - 16, my - 16), (mx + 16, my + 16)
                    pygame.draw.line(surface, (92, 224, 250), a1, a2, 8)
                    pygame.draw.line(surface, WHITE, a1, a2, 3)

            elif self.puzzle_variant == "PRISM_SPLIT":
                # 1. Dual Red & Cyan Split Laser Beams
                for b_col, b_pts in self.split_beams:
                    if len(b_pts) >= 2:
                        col_draw = GREEN if self.cleared else b_col
                        for i in range(len(b_pts) - 1):
                            pa = (int(b_pts[i][0]), int(b_pts[i][1]))
                            pb = (int(b_pts[i + 1][0]), int(b_pts[i + 1][1]))
                            pygame.draw.line(surface, col_draw, pa, pb, 7)
                            pygame.draw.line(surface, WHITE, pa, pb, 2)

                # 2. Central White Starlight Splitter Prism
                if self.splitter_pos:
                    sx, sy = int(self.splitter_pos[0]), int(self.splitter_pos[1])
                    ax, ay, aw, ah = ARENA_RECT
                    # Vertical feed beam from north crystal arch into splitter
                    pygame.draw.line(surface, GOLD, (sx, ay + 48), (sx, sy), 6)
                    pygame.draw.line(surface, WHITE, (sx, ay + 48), (sx, sy), 2)
                    tri = [(sx, sy - 24), (sx + 24, sy + 18), (sx - 24, sy + 18)]
                    pygame.draw.polygon(surface, (58, 66, 94), tri)
                    pygame.draw.polygon(surface, WHITE, tri, 3)

                # 3. Left Ruby & Right Sapphire Receivers
                ped = get_dungeon_tile("crystal_pedestal", (54, 54), keep_aspect=True)
                for rec in self.split_receivers:
                    rx, ry = int(rec["x"]), int(rec["y"])
                    lit = self.cleared or rec["hit"]
                    pulse = int(math.sin(time_sec * 8.0) * 4)
                    pygame.draw.circle(surface, GREEN if lit else rec["col"], (rx, ry), 29 + pulse, 3)
                    if ped is not None:
                        surface.blit(ped, ped.get_rect(center=(rx, ry)))

                # 4. Four Rotatable Mirrors
                for m in self.mirrors:
                    mx, my = int(m["x"]), int(m["y"])
                    pygame.draw.circle(surface, (36, 44, 64), (mx, my), 26)
                    pygame.draw.circle(surface, GOLD, (mx, my), 26, 2)
                    a1, a2 = ((mx - 16, my + 16), (mx + 16, my - 16)) if m["state"] == 0 else ((mx - 16, my - 16), (mx + 16, my + 16))
                    pygame.draw.line(surface, (92, 224, 250), a1, a2, 8)
                    pygame.draw.line(surface, WHITE, a1, a2, 3)

            elif self.puzzle_variant == "RICOCHET_CANNON":
                ax, ay, aw, ah = ARENA_RECT
                # 1. Top Crystal Mirror Bounce Wall (cleanly below top LOCKED door badge)!
                mirror_bar = pygame.Rect(ax + 80, ay + 62, aw - 160, 12)
                pygame.draw.rect(surface, (92, 228, 250), mirror_bar, border_radius=6)
                pygame.draw.rect(surface, WHITE, mirror_bar, 2, border_radius=6)

                # 2. Live Dotted Ricochet Sight-Line
                if not self.cleared and len(self.cannon_preview) >= 2:
                    for i in range(len(self.cannon_preview) - 1):
                        pa = (int(self.cannon_preview[i][0]), int(self.cannon_preview[i][1]))
                        pb = (int(self.cannon_preview[i + 1][0]), int(self.cannon_preview[i + 1][1]))
                        pygame.draw.line(surface, (82, 210, 235), pa, pb, 2)

                # 3. Shielded Crystal Targets
                ped = get_dungeon_tile("crystal_pedestal", (52, 52), keep_aspect=True)
                for tgt in self.cannon_targets:
                    tx, ty = int(tgt["x"]), int(tgt["y"])
                    if tgt["alive"]:
                        pulse = int(math.sin(time_sec * 7.5) * 3)
                        pygame.draw.circle(surface, CYAN, (tx, ty), 26 + pulse, 2)
                        if ped is not None:
                            surface.blit(ped, ped.get_rect(center=(tx, ty)))
                        else:
                            pygame.draw.circle(surface, CYAN, (tx, ty), 18)
                    else:
                        pygame.draw.circle(surface, (46, 86, 72), (tx, ty), 16, 2)

                # 4. Left/Right Aim Gears & Red FIRE Pad
                gear_img = get_dungeon_tile("gear", (46, 46), keep_aspect=True)
                for g in self.cannon_gears:
                    gx, gy = int(g["x"]), int(g["y"])
                    if gear_img is not None:
                        surface.blit(gear_img, gear_img.get_rect(center=(gx, gy)))
                    pygame.draw.circle(surface, GOLD, (gx, gy), 26, 2)
                    albl = font_sm.render("< AIM" if g["dir"] < 0 else "AIM >", True, GOLD)
                    surface.blit(albl, albl.get_rect(center=(gx, gy + 36)))

                if self.cannon_fire_pad:
                    fx0, fy0 = int(self.cannon_fire_pad["x"]), int(self.cannon_fire_pad["y"])
                    sw_r = get_dungeon_tile("sw_red", (50, 50), keep_aspect=True)
                    if sw_r is not None:
                        surface.blit(sw_r, sw_r.get_rect(center=(fx0, fy0)))
                    pygame.draw.circle(surface, RED, (fx0, fy0), 27, 2)
                    flbl = font_sm.render("FIRE!", True, RED)
                    surface.blit(flbl, flbl.get_rect(center=(fx0, fy0 + 35)))

                # 5. Golden Rotating Arcane Turret Barrel & Flying Plasma Balls
                if self.cannon_pos:
                    cx0, cy0 = int(self.cannon_pos[0]), int(self.cannon_pos[1])
                    pygame.draw.circle(surface, (48, 54, 74), (cx0, cy0), 28)
                    pygame.draw.circle(surface, GOLD, (cx0, cy0), 28, 3)
                    ang_rad = math.radians(-90 + self.cannon_angles[self.cannon_idx])
                    bx_end = cx0 + int(math.cos(ang_rad) * 34)
                    by_end = cy0 + int(math.sin(ang_rad) * 34)
                    pygame.draw.line(surface, GOLD, (cx0, cy0), (bx_end, by_end), 12)
                    pygame.draw.line(surface, WHITE, (cx0, cy0), (bx_end, by_end), 4)

                for b in self.cannon_balls:
                    pygame.draw.circle(surface, ORANGE, (int(b["x"]), int(b["y"])), 11)
                    pygame.draw.circle(surface, GOLD, (int(b["x"]), int(b["y"])), 7)
                    pygame.draw.circle(surface, WHITE, (int(b["x"]), int(b["y"])), 3)

            elif self.puzzle_variant == "CONSTELLATION":
                # 1. Faint Celestial Blueprint Lines + Locked Golden Laser Lines!
                for i in range(len(self.star_nodes) - 1):
                    n1, n2 = self.star_nodes[i], self.star_nodes[i + 1]
                    p1_xy = (int(n1["x"]), int(n1["y"]))
                    p2_xy = (int(n2["x"]), int(n2["y"]))
                    if n1["lit"] and n2["lit"]:
                        pygame.draw.line(surface, GOLD, p1_xy, p2_xy, 7)
                        pygame.draw.line(surface, WHITE, p1_xy, p2_xy, 2)
                    else:
                        pygame.draw.line(surface, (58, 68, 98), p1_xy, p2_xy, 2)

                # 2. Star Pillars (#1 .. #5)
                for node in self.star_nodes:
                    nx, ny = int(node["x"]), int(node["y"])
                    is_next = (not node["lit"] and node["num"] == self.star_next)
                    if is_next:
                        pulse = 32 + int(math.sin(time_sec * 8.0) * 4)
                        pygame.draw.circle(surface, CYAN, (nx, ny), pulse, 3)
                    col_n = GOLD if node["lit"] else ((52, 92, 136) if is_next else (40, 46, 68))
                    pygame.draw.circle(surface, col_n, (nx, ny), 24)
                    if node["lit"]:
                        pygame.draw.circle(surface, (28, 34, 52), (nx, ny), 16)
                    pygame.draw.circle(surface, WHITE if node["lit"] else GOLD, (nx, ny), 24, 2)
                    nt = font_md.render(str(node["num"]), True, GOLD if node["lit"] else WHITE)
                    surface.blit(nt, nt.get_rect(center=(nx, ny)))

            elif self.puzzle_variant == "COLOR_BREW":
                # 1. Four Corner Elemental Gem Pedestals
                for src in self.brew_sources:
                    sx, sy = int(src["x"]), int(src["y"])
                    t_img = get_dungeon_tile(src["tile"], (50, 50), keep_aspect=True)
                    if t_img is not None:
                        surface.blit(t_img, t_img.get_rect(center=(sx, sy)))
                    else:
                        pygame.draw.circle(surface, src["col"], (sx, sy), 22)
                    pygame.draw.circle(surface, src["col"], (sx, sy), 30, 2)
                    lbl = font_sm.render(src["name"], True, src["col"])
                    surface.blit(lbl, lbl.get_rect(center=(sx, sy + 40)))

                # 2. Bubbling Center Alchemy Cauldron + Visual 3-Gem Recipe Banner!
                if self.brew_cauldron:
                    cx0, cy0 = int(self.brew_cauldron[0]), int(self.brew_cauldron[1])
                    rune_img = get_dungeon_tile("rune_purple", (110, 110), keep_aspect=True)
                    if rune_img is not None:
                        surface.blit(rune_img, rune_img.get_rect(center=(cx0, cy0 + 4)))
                    # Iron cauldron rim & bubbling glowing liquid
                    pygame.draw.circle(surface, (42, 44, 58), (cx0, cy0), 38)
                    pygame.draw.circle(surface, GOLD, (cx0, cy0), 38, 3)
                    liq_col = GREEN if self.cleared else self.brew_liquid_col
                    pygame.draw.circle(surface, liq_col, (cx0, cy0), 28)
                    for b_i in range(3):
                        bx = cx0 - 12 + b_i * 12
                        by = cy0 - 6 + int(math.sin(time_sec * 6.5 + b_i * 2.1) * 7)
                        pygame.draw.circle(surface, WHITE, (bx, by), 4)

                    # Recipe order pill right above cauldron
                    ban = pygame.Rect(cx0 - 108, cy0 - 94, 216, 40)
                    pygame.draw.rect(surface, (20, 24, 38), ban, border_radius=12)
                    pygame.draw.rect(surface, GOLD, ban, 2, border_radius=12)
                    for r_i, ing in enumerate(self.brew_recipe):
                        gx = cx0 - 64 + r_i * 64
                        gy = ban.centery
                        done_r = r_i < self.brew_step
                        cur_r = (r_i == self.brew_step and not self.cleared)
                        if cur_r:
                            pulse = 16 + int(math.sin(time_sec * 8.0) * 3)
                            pygame.draw.circle(surface, WHITE, (gx, gy), pulse, 2)
                        pygame.draw.circle(surface, ing["col"], (gx, gy), 12)
                        if done_r:
                            pygame.draw.circle(surface, WHITE, (gx, gy), 5)

            elif self.puzzle_variant == "LAVA_BRIDGES":
                # 1. Twin Pixel-Art Molten Lava Chasms
                lava_t = get_dungeon_tile("lava", (48, 48), keep_aspect=False)
                for rv in self.lava_rivers:
                    if lava_t is not None:
                        prev_c = surface.get_clip()
                        surface.set_clip(rv)
                        for ly in range(rv.top, rv.bottom, 48):
                            for lx in range(rv.left, rv.right, 48):
                                surface.blit(lava_t, (lx, ly))
                        surface.set_clip(prev_c)
                    else:
                        pygame.draw.rect(surface, (215, 72, 28), rv)
                    pygame.draw.rect(surface, ORANGE, rv, 2, border_radius=4)

                # 2. Wooden/Iron Drawbridges over Lava
                for br in self.lava_bridges:
                    r = br["rect"]
                    if br["open"]:
                        pygame.draw.rect(surface, (132, 88, 46), r, border_radius=6)
                        for py_plank in range(r.top + 8, r.bottom - 6, 14):
                            pygame.draw.line(surface, (78, 48, 24), (r.left + 4, py_plank), (r.right - 4, py_plank), 2)
                        pygame.draw.rect(surface, GOLD, r, 2, border_radius=6)
                    else:
                        pygame.draw.rect(surface, (70, 38, 36), r, 2, border_radius=6)

                # 3. Gear Switch & Keys
                gear_img = get_dungeon_tile("gear", (48, 48), keep_aspect=True)
                for sw in self.color_switches:
                    sx, sy = int(sw["x"]), int(sw["y"])
                    if gear_img is not None:
                        rot_g = pygame.transform.rotate(gear_img, (time_sec * 60.0) % 360 if sw["pressed"] else 0)
                        surface.blit(rot_g, rot_g.get_rect(center=(sx, sy)))
                    pygame.draw.circle(surface, GREEN if sw["pressed"] else GOLD, (sx, sy), 28, 3)

                for gk in self.gate_keys:
                    if not gk["collected"]:
                        draw_golden_key(surface, gk["x"], gk["y"], time_sec, key_color=gk["color"])

            elif self.puzzle_variant == "MEMORY_CHIMES":
                # 4 Musical Chime Pads in Diamond + Round indicator dots
                for pad in self.chime_pads:
                    px, py = int(pad["x"]), int(pad["y"])
                    lit = pad["flash"] > 0 or self.cleared
                    if lit:
                        glow = pygame.Surface((108, 108), pygame.SRCALPHA)
                        pygame.draw.circle(glow, (*pad["col"], 95), (54, 54), 48)
                        surface.blit(glow, (px - 54, py - 54))
                    t_img = get_dungeon_tile(pad["tile"], (56, 56), keep_aspect=True)
                    if t_img is not None:
                        surface.blit(t_img, t_img.get_rect(center=(px, py)))
                    pygame.draw.circle(surface, WHITE if lit else pad["col"], (px, py), 34, 4 if lit else 2)

                # Progress dots above diamond
                ax, ay, aw, ah = ARENA_RECT
                round_len = self.chime_round + 1
                for n_i in range(round_len):
                    dx_dot = ax + aw // 2 - ((round_len - 1) * 16) + n_i * 32
                    dy_dot = ay + 66
                    done_n = self.cleared or (n_i < self.chime_input_idx)
                    pygame.draw.circle(surface, GREEN if done_n else (46, 52, 74), (dx_dot, dy_dot), 9)
                    pygame.draw.circle(surface, GOLD, (dx_dot, dy_dot), 9, 2)

            elif self.puzzle_variant == "TELEPORT_GATE":
                for tp in self.teleporters:
                    tp_img = get_dungeon_tile(tp["tile"], (54, 54), keep_aspect=True)
                    angle_rot = (time_sec * 95.0) % 360.0
                    for px, py in ((tp["ax"], tp["ay"]), (tp["bx"], tp["by"])):
                        pulse = 28 + int(math.sin(time_sec * 6.0) * 3)
                        pygame.draw.circle(surface, tp["col"], (int(px), int(py)), pulse, 2)
                        if tp_img is not None:
                            rot = pygame.transform.rotate(tp_img, angle_rot)
                            surface.blit(rot, rot.get_rect(center=(int(px), int(py))))
                        else:
                            pygame.draw.circle(surface, tp["col"], (int(px), int(py)), 20)

                for sw in self.color_switches:
                    sw_tile = get_dungeon_tile(f"sw_{sw['color']}", (48, 48), keep_aspect=True)
                    if sw_tile is not None:
                        surface.blit(sw_tile, sw_tile.get_rect(center=(int(sw["x"]), int(sw["y"]))))
                    if sw["pressed"]:
                        pygame.draw.circle(surface, GREEN, (int(sw["x"]), int(sw["y"])), 26, 3)
                    else:
                        pulse = 26 + int(math.sin(time_sec * 7.0) * 3)
                        c_hi = RED if sw["color"] == "red" else CYAN
                        pygame.draw.circle(surface, c_hi, (int(sw["x"]), int(sw["y"])), pulse, 2)

                for g in self.color_gates:
                    gr = g["rect"]
                    if g["open"] or self.cleared:
                        pygame.draw.rect(surface, (62, 168, 112), gr, 2, border_radius=4)
                    else:
                        g_img = get_dungeon_tile(f"gate_{g['color']}", (gr.w, gr.h + 16), keep_aspect=False)
                        if g_img is not None:
                            surface.blit(g_img, (gr.x, gr.y - 8))
                        else:
                            pygame.draw.rect(surface, RED if g["color"] == "red" else BLUE, gr, border_radius=4)
                        pygame.draw.rect(surface, RED if g["color"] == "red" else CYAN, gr, 2, border_radius=4)

                for gk in self.gate_keys:
                    if not gk["collected"]:
                        draw_golden_key(surface, gk["x"], gk["y"], time_sec, key_color=gk["color"])

            elif self.puzzle_variant in ("CRATES", "ICE_CRATES"):
                pad_img = get_dungeon_tile("pad_crystal", (52, 52), keep_aspect=True)
                for tx, ty in self.crate_targets:
                    if pad_img is not None:
                        surface.blit(pad_img, pad_img.get_rect(center=(int(tx), int(ty))))
                    else:
                        pygame.draw.rect(surface, (52, 82, 118), (tx - 24, ty - 24, 48, 48), border_radius=6)
                    pygame.draw.rect(surface, CYAN, (tx - 26, ty - 26, 52, 52), 2, border_radius=6)
                for cr in self.crates:
                    on_t = any(math.hypot(cr.x - tx, cr.y - ty) < 26 for tx, ty in self.crate_targets)
                    cr.draw(surface, on_t)

            elif self.puzzle_variant == "SEQUENCE":
                sw_names = ["sw_blue", "sw_green", "sw_yellow", "sw_purple"]
                for sw in self.seq_switches:
                    is_next = (not sw["activated"] and sw["num"] == self.seq_next)
                    if is_next:
                        pulse_r = 34 + int(math.sin(time_sec * 8.0) * 4)
                        pygame.draw.circle(surface, CYAN, (sw["x"], sw["y"]), pulse_r, 3)
                    sw_img = get_dungeon_tile(sw_names[(sw["num"] - 1) % len(sw_names)], (52, 52), keep_aspect=True)
                    if sw_img is not None:
                        surface.blit(sw_img, sw_img.get_rect(center=(sw["x"], sw["y"])))
                        if sw["activated"]:
                            pygame.draw.circle(surface, GREEN, (sw["x"], sw["y"]), 28, 3)
                    else:
                        col = GREEN if sw["activated"] else ((52, 92, 138) if is_next else (56, 62, 88))
                        border = WHITE if sw["activated"] else (CYAN if is_next else GOLD)
                        pygame.draw.circle(surface, col, (sw["x"], sw["y"]), 26)
                        pygame.draw.circle(surface, border, (sw["x"], sw["y"]), 26, 3)
                    badge = pygame.Rect(sw["x"] - 13, sw["y"] - 13, 26, 26)
                    pygame.draw.rect(surface, (20, 26, 40) if not sw["activated"] else (28, 128, 72), badge, border_radius=13)
                    pygame.draw.rect(surface, WHITE, badge, 2, border_radius=13)
                    num_txt = font_md.render(str(sw["num"]), True, WHITE)
                    surface.blit(num_txt, num_txt.get_rect(center=(sw["x"], sw["y"])))

            elif self.puzzle_variant == "COOP_GATE":
                for pl in self.coop_plates:
                    sw_img = get_dungeon_tile("sw_green" if pl["pressed"] else "sw_yellow", (54, 54), keep_aspect=True)
                    if sw_img is not None:
                        surface.blit(sw_img, sw_img.get_rect(center=(pl["x"], pl["y"])))
                    else:
                        col = GREEN if pl["pressed"] else ORANGE
                        pygame.draw.rect(surface, (44, 48, 64), (pl["x"] - 26, pl["y"] - 26, 52, 52), border_radius=8)
                        pygame.draw.rect(surface, col, (pl["x"] - 20, pl["y"] - 20, 40, 40), border_radius=6)
                    lbl = font_sm.render("HOLD", True, WHITE)
                    surface.blit(lbl, lbl.get_rect(center=(pl["x"], pl["y"] + 36)))
                if self.coop_gate_rect:
                    if self.coop_gate_open_timer > 0 or self.cleared:
                        pygame.draw.rect(surface, (48, 124, 86), self.coop_gate_rect, 2, border_radius=4)
                    else:
                        g_tile = get_dungeon_tile("gate_red", (28, 48), keep_aspect=False)
                        if g_tile is not None:
                            prev_c = surface.get_clip()
                            surface.set_clip(self.coop_gate_rect.inflate(8, 0))
                            for gy in range(self.coop_gate_rect.top, self.coop_gate_rect.bottom, 48):
                                surface.blit(g_tile, (self.coop_gate_rect.centerx - 14, gy))
                            surface.set_clip(prev_c)
                        else:
                            pygame.draw.rect(surface, RED, self.coop_gate_rect, border_radius=4)
                        pygame.draw.rect(surface, RED, self.coop_gate_rect, 2, border_radius=4)
                ped_img = get_dungeon_tile("crystal_pedestal", (54, 54), keep_aspect=True)
                for cry in self.coop_crystals:
                    if cry["collected"]:
                        pygame.draw.circle(surface, (62, 112, 92), (cry["x"], cry["y"]), 14, 2)
                    else:
                        bob = int(math.sin(time_sec * 6.0) * 4)
                        if ped_img is not None:
                            surface.blit(ped_img, ped_img.get_rect(center=(cry["x"], cry["y"] + bob)))
                        else:
                            pts = [
                                (cry["x"], cry["y"] - 18 + bob),
                                (cry["x"] + 13, cry["y"] + bob),
                                (cry["x"], cry["y"] + 18 + bob),
                                (cry["x"] - 13, cry["y"] + bob),
                            ]
                            pygame.draw.polygon(surface, CYAN, pts)
                            pygame.draw.polygon(surface, WHITE, pts, 2)

            elif self.puzzle_variant == "DUAL_SYNC":
                for idx_r, ring in enumerate(self.sync_rings):
                    rx, ry = int(ring["x"]), int(ring["y"])
                    col = GREEN if ring["active"] else ring["col"]
                    pulse = int(math.sin(time_sec * 6.0) * 3)
                    rune_t = get_dungeon_tile("rune_cyan" if idx_r == 0 else "rune_purple", (96, 96), keep_aspect=True)
                    if rune_t is not None:
                        surface.blit(rune_t, rune_t.get_rect(center=(rx, ry)))
                    disc = pygame.Surface((116, 116), pygame.SRCALPHA)
                    pygame.draw.circle(disc, (*col, 52 if ring["active"] else 26), (58, 58), 50 + pulse)
                    surface.blit(disc, (rx - 58, ry - 58))
                    pygame.draw.circle(surface, col, (rx, ry), 50 + pulse, 3)
                    lbl = font_md.render("OK!" if ring["active"] else "STAND", True, WHITE)
                    surface.blit(lbl, lbl.get_rect(center=(rx, ry)))

                ax, ay, aw, ah = ARENA_RECT
                bx, by, bw, bh = ax + aw // 2 - 110, ay + ah // 2 - 105, 220, 18
                ratio = min(1.0, self.sync_progress / 1.8)
                pygame.draw.rect(surface, (20, 24, 36), (bx, by, bw, bh), border_radius=9)
                if ratio > 0:
                    pygame.draw.rect(surface, GREEN, (bx, by, int(bw * ratio), bh), border_radius=9)
                pygame.draw.rect(surface, GOLD, (bx, by, bw, bh), 2, border_radius=9)

            elif self.puzzle_variant == "TARGET_ORBS":
                for tgt in self.puzzle_targets:
                    tgt.draw(surface)

            elif self.puzzle_variant == "LIGHT_TILES":
                t_off = get_dungeon_tile("sw_gray", (60, 60), keep_aspect=True)
                t_on = get_dungeon_tile("pad_crystal", (60, 60), keep_aspect=True)
                for tile in self.light_tiles:
                    r = pygame.Rect(int(tile["x"] - 32), int(tile["y"] - 32), 64, 64)
                    if tile["lit"]:
                        if t_on is not None:
                            surface.blit(t_on, t_on.get_rect(center=r.center))
                        else:
                            pygame.draw.rect(surface, (46, 156, 98), r, border_radius=10)
                        pygame.draw.rect(surface, GREEN, r, 3, border_radius=10)
                    else:
                        if t_off is not None:
                            surface.blit(t_off, t_off.get_rect(center=r.center))
                        else:
                            pygame.draw.rect(surface, (36, 44, 68), r, border_radius=10)
                        pygame.draw.rect(surface, CYAN, r, 2, border_radius=10)

            elif self.puzzle_variant in ("BULB_ORDER", "COLOR_PREVIEW", "VAULT_RESCUE", "BOULDER_GAUNTLET", "RIVER_SWAP", "FIREWATER_MAZE", "TRAP_FORTRESS"):
                self._draw_nd_puzzle_props(surface, font_sm, font_md, time_sec)

        # Safe / Shop room props
        if self.fountain_pos:
            fx, fy = self.fountain_pos
            draw_healing_fountain(surface, fx, fy, self.fountain_used, time_sec)
            lbl = font_sm.render("HEALED!" if self.fountain_used else "FOUNTAIN [E/O]", True, GREEN if not self.fountain_used else GRAY)
            surface.blit(lbl, lbl.get_rect(center=(fx, fy + 48)))

        if self.vending_rect:
            draw_vending_machine(surface, self.vending_rect, time_sec)
            lbl = font_sm.render("VENDING [E/O]", True, CYAN)
            surface.blit(lbl, lbl.get_rect(center=(self.vending_rect.centerx, self.vending_rect.bottom + 16)))

        if self.merchant_pos:
            mx, my = self.merchant_pos
            draw_merchant_npc(surface, mx, my, time_sec)
            lbl = font_sm.render("MERCHANT [E/O]", True, ORANGE)
            surface.blit(lbl, lbl.get_rect(center=(mx, my + 50)))

        if self.shrine_pos:
            sx, sy = self.shrine_pos
            draw_shrine_altar(surface, sx, sy, self.shrine_used, time_sec)
            lbl = font_sm.render("BLESSED!" if self.shrine_used else "SHRINE [E/O]", True, PURPLE if not self.shrine_used else GRAY)
            surface.blit(lbl, lbl.get_rect(center=(sx, sy + 50)))

        # Arcade Mini-Game visuals
        if self.room_type == "MINIGAME":
            self._draw_minigame_props(surface, font_sm, font_md, time_sec)

    def _draw_nd_puzzle_props(self, surface, font_sm, font_md, time_sec):
        ax, ay, aw, ah = ARENA_RECT
        cx = ax + aw // 2

        # 1. Flowing Deep River & Toggle Drawbridges (RIVER_SWAP)
        for rv in self.nd_rivers:
            pygame.draw.rect(surface, (24, 64, 112), rv)
            wave_off = int((time_sec * 42) % 24)
            for wy in range(rv.top + wave_off, rv.bottom - 6, 24):
                pygame.draw.line(surface, (62, 138, 204), (rv.left + 8, wy), (rv.right - 8, wy), 2)
            pygame.draw.rect(surface, (16, 38, 72), rv, 2)

        for br in self.nd_bridges:
            r = br["rect"]
            if br["active"]:
                pygame.draw.rect(surface, (136, 92, 52), r, border_radius=6)
                for py_p in range(r.top + 8, r.bottom - 6, 14):
                    pygame.draw.line(surface, (82, 52, 28), (r.left + 5, py_p), (r.right - 5, py_p), 2)
                pygame.draw.rect(surface, br["color"], r, 3, border_radius=6)
                bl = font_sm.render(br["label"], True, br["color"])
                surface.blit(bl, bl.get_rect(center=(r.centerx, r.top - 14)))
            else:
                pygame.draw.rect(surface, (52, 86, 126), r, 2, border_radius=6)

        # 2. Hidden Trigger Pads & Active Rolling Boulders / Fireballs
        for ht in self.nd_hidden_traps:
            pygame.draw.rect(surface, (220, 68, 52) if ht["cd"] > 1.8 else (48, 54, 68), ht["trig"], 2 if ht["cd"] > 1.8 else 1, border_radius=4)
            for sh in ht["shots"]:
                sx_i, sy_i, sr = int(sh["x"]), int(sh["y"]), int(sh["r"])
                if ht["kind"] == "boulder":
                    pygame.draw.circle(surface, (124, 118, 112), (sx_i, sy_i), sr)
                    pygame.draw.circle(surface, (64, 60, 58), (sx_i, sy_i), sr, 3)
                    ang = time_sec * 12.0
                    dx_b, dy_b = int(math.cos(ang) * (sr * 0.65)), int(math.sin(ang) * (sr * 0.65))
                    pygame.draw.line(surface, (48, 44, 42), (sx_i - dx_b, sy_i - dy_b), (sx_i + dx_b, sy_i + dy_b), 3)
                else:
                    pygame.draw.circle(surface, ORANGE, (sx_i, sy_i), sr)
                    pygame.draw.circle(surface, GOLD, (sx_i, sy_i), max(4, sr * 2 // 3))
                    pygame.draw.circle(surface, WHITE, (sx_i, sy_i), max(2, sr // 3))

        # 3. Flame Grates & Periodic Red Lasers
        for hz in self.nd_hazards:
            r = hz["rect"]
            if hz["kind"] == "flame":
                cyc = hz["phase"] % 2.6
                pygame.draw.rect(surface, (42, 42, 50), r, border_radius=5)
                pygame.draw.rect(surface, (108, 70, 54), r, 2, border_radius=5)
                if 1.15 <= cyc < 1.65:
                    al = 90 + int(abs(math.sin(time_sec * 16.0)) * 110)
                    ws = pygame.Surface((r.w, r.h), pygame.SRCALPHA)
                    ws.fill((255, 130, 28, al))
                    surface.blit(ws, r.topleft)
                elif cyc >= 1.65:
                    pygame.draw.rect(surface, (242, 78, 24), r, border_radius=5)
                    inn = r.inflate(-10, -10)
                    if inn.w > 4 and inn.h > 4:
                        pygame.draw.rect(surface, GOLD, inn, border_radius=4)
            elif hz["kind"] == "laser":
                active = (hz["phase"] % 2.4) < 1.2
                if active:
                    tname = "laser_h" if r.w >= r.h else "laser_v"
                    lt = get_dungeon_tile(tname, (r.w, r.h), keep_aspect=False)
                    if lt is not None:
                        surface.blit(lt, r.topleft)
                    else:
                        pygame.draw.rect(surface, RED, r, border_radius=4)
                else:
                    pygame.draw.rect(surface, (96, 36, 42), r, 1, border_radius=3)
            elif hz["kind"] == "spikes":
                active = (hz["phase"] % 2.8) < 1.45
                st = get_dungeon_tile("spikes_on" if active else "spikes_off", (r.w, r.h), keep_aspect=False)
                if st is not None:
                    surface.blit(st, r.topleft)
                pygame.draw.rect(surface, RED if active else (72, 76, 94), r, 2, border_radius=5)

        # 4. Dynamic 1-Way / 2-Way Teleporters
        for tp in self.nd_teleporters:
            pads = (tp["a"],) if tp["one_way"] else (tp["a"], tp["b"])
            if not tp["active"]:
                for pd in (tp["a"], tp["b"]):
                    pygame.draw.ellipse(surface, (74, 80, 96), pd, 2)
                lbl = font_sm.render(f"{tp['label']} (OFF)", True, GRAY)
                surface.blit(lbl, lbl.get_rect(center=(tp["a"].centerx, tp["a"].top - 14)))
            else:
                tp_img = get_dungeon_tile(tp["tile"], (50, 50), keep_aspect=True)
                rot_ang = (time_sec * 95.0) % 360.0
                for pd in pads:
                    pulse = 25 + int(math.sin(time_sec * 6.5) * 3)
                    pygame.draw.circle(surface, tp["color"], pd.center, pulse, 2)
                    if tp_img is not None:
                        rt = pygame.transform.rotate(tp_img, rot_ang)
                        surface.blit(rt, rt.get_rect(center=pd.center))
                if tp["one_way"]:
                    pygame.draw.ellipse(surface, tp["color"], tp["b"], 2)
                lbl = font_sm.render(tp["label"], True, tp["color"])
                surface.blit(lbl, lbl.get_rect(center=(tp["a"].centerx, tp["a"].top - 14)))

        # 5. Stage 10 Colored Switches
        for sw in self.nd_switches:
            r = sw["rect"]
            ck = sw["color_key"]
            t_name = f"sw_{ck}_pressed" if sw["down"] else f"sw_{ck}"
            tile = get_dungeon_tile(t_name, (r.w, r.h), keep_aspect=True)
            if tile is not None:
                surface.blit(tile, r.topleft)
            else:
                pygame.draw.rect(surface, sw["color"], r, 0 if sw["down"] else 3, border_radius=8)
            if sw["label"]:
                lt = font_sm.render(sw["label"], True, GREEN if sw["activated"] else sw["color"])
                surface.blit(lt, lt.get_rect(center=(r.centerx, r.bottom + 14)))

        # 6. Colored Gates, Crates & Keys
        for g in self.color_gates:
            gr = g["rect"]
            if g["open"] or self.cleared:
                pygame.draw.rect(surface, (48, 120, 84), gr, 2, border_radius=4)
            else:
                gt = get_dungeon_tile(f"gate_{g['color']}", (28, 48), keep_aspect=False)
                if gt is not None:
                    prev_c = surface.get_clip()
                    surface.set_clip(gr.inflate(8, 0))
                    for gy in range(gr.top, gr.bottom, 48):
                        surface.blit(gt, (gr.centerx - 14, gy))
                    surface.set_clip(prev_c)
                else:
                    pygame.draw.rect(surface, GREEN if g["color"] == "green" else BLUE, gr, border_radius=4)

        for cr in self.crates:
            on_sw = any(sw["rect"].inflate(10, 10).colliderect(cr.rect) for sw in self.nd_switches)
            cr.draw(surface, on_target=on_sw)

        for gk in self.gate_keys:
            if not gk["collected"]:
                draw_golden_key(surface, gk["x"], gk["y"], time_sec, key_color=gk["color"])

        # 7. Top Light Bulb Bar (BULB_ORDER) or Top Sequence Preview Chip Bar (COLOR_PREVIEW)
        if self.puzzle_variant == "BULB_ORDER":
            disp = self.nd_display_order
            b_sz, b_gap = 38, 12
            tot_w = len(disp) * b_sz + (len(disp) - 1) * b_gap
            bar = pygame.Rect(cx - (tot_w + 32) // 2, ay + 64, tot_w + 32, b_sz + 24)
            pygame.draw.rect(surface, (20, 24, 38), bar, border_radius=12)
            pygame.draw.rect(surface, GOLD if self.cleared else (86, 102, 132), bar, 2, border_radius=12)
            sx_b = bar.x + 16
            by_b = bar.y + 12
            for idx_b, cname in enumerate(disp):
                bx_b = sx_b + idx_b * (b_sz + b_gap)
                lit = self.cleared or (cname in self.nd_lit_colors)
                bt = get_dungeon_tile(f"bulb_{cname}_{'on' if lit else 'off'}", (b_sz, b_sz), keep_aspect=True)
                if bt is not None:
                    surface.blit(bt, (bx_b, by_b))
                else:
                    rgb = STAGE10_COLOR_RGB[cname]
                    col = rgb if lit else (rgb[0] // 3, rgb[1] // 3, rgb[2] // 3)
                    pygame.draw.circle(surface, col, (bx_b + b_sz // 2, by_b + b_sz // 2), b_sz // 2 - 3)
                if lit:
                    pygame.draw.circle(surface, GREEN, (bx_b + b_sz - 4, by_b + 4), 4)
            msg = self.nd_feedback if self.nd_feedback else f"Lit Bulbs: {len(self.nd_lit_colors)} / {len(disp)}"
            ms = font_sm.render(msg, True, GOLD)
            surface.blit(ms, ms.get_rect(center=(cx, bar.bottom + 16)))

        elif self.puzzle_variant == "COLOR_PREVIEW":
            seq = self.nd_target_seq
            in_prev = self.nd_preview_timer > 0
            cw_c, ch_c, c_gap = 64, 28, 8
            tot_w = len(seq) * cw_c + (len(seq) - 1) * c_gap
            bar = pygame.Rect(cx - (tot_w + 28) // 2, ay + 64, tot_w + 28, ch_c + 24)
            pygame.draw.rect(surface, (20, 24, 38), bar, border_radius=12)
            pygame.draw.rect(surface, GOLD if in_prev else (86, 102, 132), bar, 2, border_radius=12)
            sx_c = bar.x + 14
            cy_c = bar.y + 12
            for idx_c, cname in enumerate(seq):
                rx_c = sx_c + idx_c * (cw_c + c_gap)
                r_chip = pygame.Rect(rx_c, cy_c, cw_c, ch_c)
                done = self.cleared or (idx_c < len(self.nd_lit_colors))
                if in_prev or done:
                    rgb = STAGE10_COLOR_RGB[cname]
                    pygame.draw.rect(surface, rgb, r_chip, border_radius=6)
                    tcol = BLACK if sum(rgb) > 520 else WHITE
                    cl = font_sm.render(cname[:3].upper(), True, tcol)
                else:
                    pygame.draw.rect(surface, (42, 46, 60), r_chip, border_radius=6)
                    pygame.draw.rect(surface, (86, 102, 132), r_chip, 2, border_radius=6)
                    cl = font_sm.render(f"{idx_c + 1}:?", True, WHITE)
                surface.blit(cl, cl.get_rect(center=r_chip.center))
            if in_prev:
                msg = f"PREVIEW: {self.nd_preview_timer:.1f}s — Memorize the color order!"
            elif self.nd_feedback:
                msg = self.nd_feedback
            else:
                msg = f"STEP IN ORDER: {len(self.nd_lit_colors) + 1} / {len(seq)}"
            ms = font_sm.render(msg, True, GOLD if in_prev else CYAN)
            surface.blit(ms, ms.get_rect(center=(cx, bar.bottom + 16)))

    # ------------------------------------------------------------------
    # Arcade Mini-Games (WHACK_MOLE, COIN_RUSH, ARCADE_GOAL, LASER_JUMPER)
    # ------------------------------------------------------------------
    def _setup_minigame(self, ax, ay, aw, ah, cx, cy):
        if self.minigame_variant == "WHACK_MOLE":
            self.mole_burrows = [
                (cx - 220, cy - 84), (cx, cy - 96), (cx + 220, cy - 84),
                (cx - 220, cy + 74), (cx, cy + 86), (cx + 220, cy + 74),
            ]
            self.moles = [
                MoleTarget(0, cx - 220, cy - 84, golden=False, duration=2.1),
                MoleTarget(2, cx + 220, cy - 84, golden=True, duration=2.0),
            ]
            self.mole_score = 0
            self.mole_goal = 10
            self.mole_spawn_cd = 0.55

        elif self.minigame_variant == "COIN_RUSH":
            self.rush_timer = 14.0
            self.rush_coin_cd = 0.30
            self.rush_bomb_cd = 0.95
            self.rush_bombs = []
            self.speed_pads = [
                pygame.Rect(cx - 250, cy - 26, 68, 44),
                pygame.Rect(cx + 182, cy - 26, 68, 44),
            ]
            for ox, oy in ((-150, -90), (150, -90), (-150, 80), (150, 80), (0, -110), (0, 60)):
                self.drops.append(DroppedItem(cx + ox, cy + oy, "coin", 3 + (self.level // 2)))

        elif self.minigame_variant == "ARCADE_GOAL":
            self.goal_ball = ArcaneBall(cx - 80, cy - 10)
            self.goal_rect = pygame.Rect(ax + aw - 52, cy - 86, 38, 172)
            self.goal_keeper = {
                "x": float(ax + aw - 134),
                "y": float(cy),
                "vy": 150.0,
                "w": 24,
                "h": 68,
            }
            self.goal_score = 0
            self.goal_target = 3

        elif self.minigame_variant == "LASER_JUMPER":
            self.sweeper_timer = 12.0
            self.sweeper_angle = -0.55  # Start angled safely away from bottom spawn!
            self.sweeper_coin_cd = 0.65
            self.sweeper_zap_cd = [0.0, 0.0]
            for ang_i in range(4):
                ang = ang_i * (math.pi * 0.5) + 0.4
                self.drops.append(DroppedItem(cx + math.cos(ang) * 195, cy + math.sin(ang) * 145, "coin", 3 + (self.level // 2)))

    def _finish_minigame(self, sound, floating_texts, banner="MINI-GAME CLEAR!"):
        if self.cleared:
            return
        self.cleared = True
        self.moles = []
        self.rush_bombs = []
        sound.play("victory")
        ax, ay, aw, ah = ARENA_RECT
        self._spawn_coin_burst(ax + aw // 2, ay + ah // 2 - 20, 4, 3 + self.level, spread=52)
        floating_texts.append(FloatingText(ax + aw // 2, ay + 84, banner, GOLD, 1.9))

    def _update_minigame(self, dt, players, sound, floating_texts, particles):
        ax, ay, aw, ah = ARENA_RECT
        cx, cy = ax + aw // 2, ay + ah // 2

        if self.minigame_variant == "WHACK_MOLE":
            for m in self.moles:
                if not m.alive:
                    continue
                m.timer -= dt
                if m.timer <= 0:
                    m.alive = False
                    continue
                # Players can also body-stomp / dash-whack popped-up moles directly!
                for p in players:
                    if p.alive and math.hypot(p.x - m.x, p.y - m.y) <= p.radius + m.radius - 2:
                        self._whack_mole(m, sound, floating_texts, particles=particles, actor_player=p)
                        break
            self.moles = [m for m in self.moles if m.alive]

            if self.mole_score >= self.mole_goal:
                self._finish_minigame(sound, floating_texts, "ALL MOLES WHACKED!")
                return

            self.mole_spawn_cd -= dt
            if self.mole_spawn_cd <= 0 and len(self.moles) < 3:
                busy = {m.burrow_idx for m in self.moles if m.alive}
                free = [i for i in range(len(self.mole_burrows)) if i not in busy]
                if free:
                    b_idx = random.choice(free)
                    bx, by = self.mole_burrows[b_idx]
                    is_gold = random.random() < 0.28
                    dur = 1.55 if is_gold else 1.95
                    self.moles.append(MoleTarget(b_idx, bx, by, golden=is_gold, duration=dur))
                self.mole_spawn_cd = 0.52

        elif self.minigame_variant == "COIN_RUSH":
            self.rush_timer -= dt
            if self.rush_timer <= 0:
                self.rush_timer = 0.0
                self._finish_minigame(sound, floating_texts, "GOLD FEVER COMPLETE!")
                return

            # Spawn shimmering floor coins & lucky jackpot coins!
            self.rush_coin_cd -= dt
            if self.rush_coin_cd <= 0:
                self.rush_coin_cd = 0.44
                rx = random.randint(ax + 70, ax + aw - 70)
                ry = random.randint(ay + 72, ay + ah - 56)
                val = (6 + self.level) if random.random() < 0.22 else (2 + (self.level + 1) // 2)
                self.drops.append(DroppedItem(rx, ry, "coin", val))

            # Spawn telegraphed warning mini-bombs to dodge!
            self.rush_bomb_cd -= dt
            if self.rush_bomb_cd <= 0:
                self.rush_bomb_cd = 1.05
                alive_p = [p for p in players if p.alive]
                if alive_p and random.random() < 0.55:
                    tp = random.choice(alive_p)
                    bx = max(ax + 75, min(ax + aw - 75, int(tp.x + random.uniform(-65, 65))))
                    by = max(ay + 80, min(ay + ah - 65, int(tp.y + random.uniform(-65, 65))))
                else:
                    bx = random.randint(ax + 85, ax + aw - 85)
                    by = random.randint(ay + 82, ay + ah - 70)
                self.rush_bombs.append({"x": float(bx), "y": float(by), "fuse": 1.15, "max_fuse": 1.15, "radius": 60})

            still_bombs = []
            for bm in self.rush_bombs:
                bm["fuse"] -= dt
                if bm["fuse"] <= 0:
                    sound.play("explode")
                    for _ in range(14):
                        ang = random.uniform(0, math.tau)
                        particles.append(Particle(bm["x"], bm["y"], math.cos(ang) * 130, math.sin(ang) * 130, ORANGE, 5, 0.35))
                    for p in players:
                        if p.alive and p.invuln_timer <= 0 and math.hypot(p.x - bm["x"], p.y - bm["y"]) <= bm["radius"] + p.radius - 4:
                            # Non-lethal arcade knockback (-6 HP, never downs hero in Coin Rush!)
                            p.hp = max(1.0, p.hp - 6.0)
                            p.hurt_flash = 0.2
                            p.invuln_timer = 0.45
                            dx, dy = p.x - bm["x"], p.y - bm["y"]
                            d = max(1.0, math.hypot(dx, dy))
                            p.x = max(ax + 24, min(ax + aw - 24, p.x + (dx / d) * 44))
                            p.y = max(ay + 24, min(ay + ah - 24, p.y + (dy / d) * 44))
                            floating_texts.append(FloatingText(p.x, p.y - 30, "BOOM! -6", RED, 0.75))
                else:
                    still_bombs.append(bm)
            self.rush_bombs = still_bombs

        elif self.minigame_variant == "ARCADE_GOAL":
            if self.goal_ball is None or self.goal_rect is None or self.goal_keeper is None:
                return
            b = self.goal_ball
            gk = self.goal_keeper

            # Move sliding stone goalie up and down in front of the Runic Goal
            gk["y"] += gk["vy"] * dt
            top_lim = cy - 125
            bot_lim = cy + 125
            if gk["y"] < top_lim:
                gk["y"] = top_lim
                gk["vy"] = abs(gk["vy"])
            elif gk["y"] > bot_lim:
                gk["y"] = bot_lim
                gk["vy"] = -abs(gk["vy"])
            keeper_rect = pygame.Rect(int(gk["x"] - gk["w"] // 2), int(gk["y"] - gk["h"] // 2), gk["w"], gk["h"])

            # Players dribble / body-kick the Arcane Ball on contact!
            for p in players:
                if not p.alive:
                    continue
                dist = math.hypot(b.x - p.x, b.y - p.y)
                min_d = p.radius + b.radius + 2
                if dist < min_d:
                    dx, dy = (b.x - p.x, b.y - p.y) if dist > 0.1 else (p.facing[0], p.facing[1])
                    d = max(0.1, math.hypot(dx, dy))
                    nx, ny = dx / d, dy / d
                    b.x = p.x + nx * (min_d + 2)
                    b.y = p.y + ny * (min_d + 2)
                    kick_spd = 460.0 if p.dash_timer > 0 else 360.0
                    b.vx = nx * kick_spd
                    b.vy = ny * kick_spd
                    b.last_hitter = p
                    sound.play("switch")

            # Integrate ball physics + gentle floor friction
            b.x += b.vx * dt
            b.y += b.vy * dt
            damp = max(0.0, 1.0 - 0.85 * dt)
            b.vx *= damp
            b.vy *= damp

            # Check GOAL scored BEFORE right-wall bounce!
            if b.x + b.radius >= self.goal_rect.left and (self.goal_rect.top + 8 <= b.y <= self.goal_rect.bottom - 8):
                self.goal_score += 1
                if b.last_hitter is not None:
                    b.last_hitter.mvp_puzzles += 2
                sound.play("puzzle_clear")
                self._spawn_coin_burst(cx - 40, cy, 3, 3 + (self.level // 2), spread=42)
                floating_texts.append(FloatingText(self.goal_rect.left - 40, b.y - 20, f"GOAL!! ({self.goal_score}/{self.goal_target})", GOLD, 1.2))
                for _ in range(20):
                    ang = random.uniform(0, math.tau)
                    particles.append(Particle(self.goal_rect.centerx, b.y, math.cos(ang) * 145, math.sin(ang) * 145, GOLD, 5, 0.45))
                if self.goal_score >= self.goal_target:
                    self._finish_minigame(sound, floating_texts, "HAT-TRICK! STRIKER CLEAR!")
                    return
                # Reset ball to center-west kickoff & speed up goalie slightly!
                b.x, b.y = float(cx - 80), float(cy + random.uniform(-30, 30))
                b.vx, b.vy = 0.0, 0.0
                gk["vy"] = (1.0 if gk["vy"] >= 0 else -1.0) * (150.0 + self.goal_score * 48.0)
                return

            # Bounce off arena walls
            if b.x - b.radius < ax + 18:
                b.x = ax + 18 + b.radius
                b.vx = abs(b.vx) * 0.9
            elif b.x + b.radius > ax + aw - 18:
                b.x = ax + aw - 18 - b.radius
                b.vx = -abs(b.vx) * 0.9
            if b.y - b.radius < ay + 44:
                b.y = ay + 44 + b.radius
                b.vy = abs(b.vy) * 0.9
            elif b.y + b.radius > ay + ah - 18:
                b.y = ay + ah - 18 - b.radius
                b.vy = -abs(b.vy) * 0.9

            # Bounce off Sliding Stone Keeper!
            ball_box = pygame.Rect(int(b.x - b.radius), int(b.y - b.radius), b.radius * 2, b.radius * 2)
            if ball_box.colliderect(keeper_rect):
                if b.x < keeper_rect.centerx:
                    b.x = float(keeper_rect.left - b.radius - 2)
                    b.vx = -max(220.0, abs(b.vx) * 0.92)
                else:
                    b.x = float(keeper_rect.right + b.radius + 2)
                    b.vx = max(220.0, abs(b.vx) * 0.92)
                b.vy += gk["vy"] * 0.45
                sound.play("shield")
                floating_texts.append(FloatingText(gk["x"], gk["y"] - 36, "BLOCKED!", ORANGE, 0.55))

        elif self.minigame_variant == "LASER_JUMPER":
            self.sweeper_timer -= dt
            if self.sweeper_timer <= 0:
                self.sweeper_timer = 0.0
                self._finish_minigame(sound, floating_texts, "LASER SURVIVAL CLEAR!")
                return

            prog = 1.0 - (self.sweeper_timer / 12.0)
            rot_spd = 1.18 + prog * 0.68
            self.sweeper_angle += rot_spd * dt

            self.sweeper_coin_cd -= dt
            if self.sweeper_coin_cd <= 0:
                self.sweeper_coin_cd = 1.05
                c_ang = random.uniform(0, math.tau)
                dist_c = random.uniform(115, 225)
                self.drops.append(DroppedItem(cx + math.cos(c_ang) * dist_c, cy + math.sin(c_ang) * (dist_c * 0.78), "coin", 3 + (self.level // 2)))

            # Check rotating twin beam collision against players (Dash invuln dodges cleanly!)
            beam_len = 360.0
            for idx, p in enumerate(players):
                self.sweeper_zap_cd[idx] = max(0.0, self.sweeper_zap_cd[idx] - dt)
                if not p.alive or p.invuln_timer > 0 or self.sweeper_zap_cd[idx] > 0:
                    continue
                if math.hypot(p.x - cx, p.y - cy) < 34:
                    continue
                for arm_off in (0.0, math.pi):
                    ang = self.sweeper_angle + arm_off
                    ux, uy = math.cos(ang), math.sin(ang)
                    rel_x, rel_y = p.x - cx, p.y - cy
                    proj_d = rel_x * ux + rel_y * uy
                    if 28.0 <= proj_d <= beam_len:
                        perp_d = abs(rel_x * (-uy) + rel_y * ux)
                        if perp_d <= p.radius + 5:
                            self.sweeper_zap_cd[idx] = 0.75
                            p.hp = max(1.0, p.hp - 6.0)
                            p.hurt_flash = 0.22
                            p.invuln_timer = 0.45
                            sound.play("hit_player")
                            floating_texts.append(FloatingText(p.x, p.y - 30, "ZAP! -6", RED, 0.7))
                            break

    def _draw_minigame_props(self, surface, font_sm, font_md, time_sec):
        ax, ay, aw, ah = ARENA_RECT
        cx, cy = ax + aw // 2, ay + ah // 2

        if self.minigame_variant == "WHACK_MOLE":
            for bx, by in self.mole_burrows:
                pygame.draw.ellipse(surface, (22, 18, 30), (int(bx - 34), int(by - 16), 68, 32))
                pygame.draw.ellipse(surface, (112, 86, 58), (int(bx - 36), int(by - 18), 72, 36), 3)
            for m in self.moles:
                if not m.alive:
                    continue
                mx, my = int(m.x), int(m.y - 6 + math.sin(time_sec * 12.0) * 3)
                body_c = GOLD if m.golden else (82, 224, 138)
                rim_c = WHITE if m.golden else (34, 118, 68)
                pygame.draw.circle(surface, body_c, (mx, my), 22)
                pygame.draw.circle(surface, rim_c, (mx, my), 22, 3)
                # Cute mole eyes & blush cheeks
                pygame.draw.circle(surface, BLACK, (mx - 7, my - 4), 3)
                pygame.draw.circle(surface, BLACK, (mx + 7, my - 4), 3)
                pygame.draw.circle(surface, WHITE, (mx - 8, my - 5), 1)
                pygame.draw.circle(surface, WHITE, (mx + 6, my - 5), 1)
                pygame.draw.circle(surface, (245, 120, 140), (mx - 12, my + 3), 3)
                pygame.draw.circle(surface, (245, 120, 140), (mx + 12, my + 3), 3)
                if m.golden:
                    crown = [(mx - 10, my - 20), (mx - 11, my - 30), (mx - 4, my - 24), (mx, my - 32), (mx + 4, my - 24), (mx + 11, my - 30), (mx + 10, my - 20)]
                    pygame.draw.polygon(surface, GOLD, crown)
                    pygame.draw.polygon(surface, WHITE, crown, 1)

        elif self.minigame_variant == "COIN_RUSH":
            for bm in self.rush_bombs:
                bx, by, rad = int(bm["x"]), int(bm["y"]), int(bm["radius"])
                prog = 1.0 - max(0.0, bm["fuse"] / bm["max_fuse"])
                fill_r = max(6, int(rad * prog))
                warn = pygame.Surface((rad * 2 + 8, rad * 2 + 8), pygame.SRCALPHA)
                pygame.draw.circle(warn, (235, 64, 64, 52), (rad + 4, rad + 4), fill_r)
                pygame.draw.circle(warn, (255, 92, 92, 210), (rad + 4, rad + 4), rad, 2)
                surface.blit(warn, (bx - rad - 4, by - rad - 4))
                # Ticking mini-bomb icon in center
                pygame.draw.circle(surface, (36, 36, 46), (bx, by), 13)
                pygame.draw.circle(surface, RED, (bx, by), 13, 2)
                spark_y = by - 16 + int(math.sin(time_sec * 24.0) * 2)
                pygame.draw.circle(surface, GOLD, (bx + 4, spark_y), 4)

        elif self.minigame_variant == "ARCADE_GOAL":
            # Pitch center line & Runic Goal Gate
            pygame.draw.line(surface, (56, 68, 96), (cx, ay + 68), (cx, ay + ah - 18), 2)
            pygame.draw.circle(surface, (56, 68, 96), (cx, cy), 64, 2)
            if self.goal_rect:
                gr = self.goal_rect
                glow = pygame.Surface((gr.w + 20, gr.h + 20), pygame.SRCALPHA)
                pygame.draw.rect(glow, (82, 232, 148, 65), glow.get_rect(), border_radius=10)
                surface.blit(glow, (gr.x - 10, gr.y - 10))
                pygame.draw.rect(surface, GREEN if self.cleared else GOLD, gr, 4, border_radius=8)
                glbl = font_sm.render("GOAL", True, GOLD)
                surface.blit(glbl, glbl.get_rect(center=(gr.centerx - 4, gr.top - 16)))

            if self.goal_keeper and not self.cleared:
                gk = self.goal_keeper
                kr = pygame.Rect(int(gk["x"] - gk["w"] // 2), int(gk["y"] - gk["h"] // 2), gk["w"], gk["h"])
                pygame.draw.rect(surface, (186, 78, 84), kr, border_radius=6)
                pygame.draw.rect(surface, WHITE, kr, 2, border_radius=6)

            if self.goal_ball and not self.cleared:
                bx, by = int(self.goal_ball.x), int(self.goal_ball.y)
                pulse = 24 + int(math.sin(time_sec * 9.0) * 3)
                pygame.draw.circle(surface, CYAN, (bx, by), pulse, 2)
                pygame.draw.circle(surface, (68, 205, 250), (bx, by), 20)
                pygame.draw.circle(surface, GOLD, (bx, by), 12)
                pygame.draw.circle(surface, WHITE, (bx - 5, by - 5), 4)

        elif self.minigame_variant == "LASER_JUMPER":
            if not self.cleared:
                beam_len = 360.0
                for arm_off in (0.0, math.pi):
                    ang = self.sweeper_angle + arm_off
                    ex = int(cx + math.cos(ang) * beam_len)
                    ey = int(cy + math.sin(ang) * beam_len)
                    pygame.draw.line(surface, (245, 74, 96), (cx, cy), (ex, ey), 11)
                    pygame.draw.line(surface, GOLD, (cx, cy), (ex, ey), 5)
                    pygame.draw.line(surface, WHITE, (cx, cy), (ex, ey), 2)
            pygame.draw.circle(surface, (46, 52, 76), (cx, cy), 28)
            pygame.draw.circle(surface, GREEN if self.cleared else PURPLE, (cx, cy), 28, 4)
            pygame.draw.circle(surface, WHITE, (cx, cy), 10)


class DungeonFloor:
    """Manages the rooms on a single dungeon level (Levels 1-5)."""

    def __init__(self, level, used_puzzles=None, world_seed=None):
        self.level = level
        self.cfg = LEVEL_CONFIGS[level]
        self.used_puzzles = used_puzzles if used_puzzles is not None else set()
        self.world_seed = world_seed
        self.rooms = []
        state_backup = None
        if world_seed is not None:
            state_backup = random.getstate()
            random.seed(int(world_seed) * 31 + int(level) * 997)
        try:
            self._generate_rooms()
        finally:
            if state_backup is not None:
                random.setstate(state_backup)

    def _generate_rooms(self):
        idx = 0
        # Deal from the 12-puzzle deck WITHOUT replacement across Floors 1-5 (2+2+2+3+3 = 12):
        # -> 0% duplicate rate, evenly distributed, and 100% of all 12 puzzles played before Level 5 ends!
        unused = [pv for pv in ALL_PUZZLE_VARIANTS if pv not in self.used_puzzles]
        if not unused:
            unused = list(ALL_PUZZLE_VARIANTS)
        random.shuffle(unused)
        p_idx = 0

        for rtype in self.cfg["required"]:
            if rtype == "PUZZLE":
                if p_idx >= len(unused):
                    unused = list(ALL_PUZZLE_VARIANTS)
                    random.shuffle(unused)
                    p_idx = 0
                pv = unused[p_idx]
                p_idx += 1
                self.used_puzzles.add(pv)
                self.rooms.append(Room(idx, "PUZZLE", self.level, revealed=True, puzzle_variant=pv))
                idx += 1
            elif rtype == "MONSTER":
                self.rooms.append(Room(idx, "MONSTER", self.level, revealed=True))
                idx += 1

        # Random Mystery (?) stages on Floors 2-5:
        # - VENDING is ALWAYS a standalone random shopping stage on Floors 2-5
        # - MONSTER Battles, Arcade MINIGAMEs, and 1 standalone DFS Key MAZE fill remaining Mystery slots!
        rc = self.cfg["random_count"]
        if rc > 0:
            unused_mg = [mv for mv in ALL_MINIGAME_VARIANTS if f"MG_{mv}" not in self.used_puzzles]
            if not unused_mg:
                unused_mg = list(ALL_MINIGAME_VARIANTS)
            random.shuffle(unused_mg)
            mg_idx = 0

            if self.level <= 2:
                chosen = ["VENDING"][:rc]
            elif self.level == 3:
                chosen = ["VENDING", "MONSTER"][:rc]
            elif self.level == 4:
                extra = "MAZE" if ("MAZE_USED" not in self.used_puzzles and random.random() < 0.5) else "MINIGAME"
                chosen = ["VENDING", extra][:rc]
            else:  # Floor 5 (rc = 3)
                extra_last = "MAZE" if "MAZE_USED" not in self.used_puzzles else "MINIGAME"
                chosen = ["VENDING", "MONSTER", extra_last][:rc]
            random.shuffle(chosen)

            for rtype in chosen:
                if rtype == "MINIGAME":
                    if mg_idx >= len(unused_mg):
                        unused_mg = list(ALL_MINIGAME_VARIANTS)
                        random.shuffle(unused_mg)
                        mg_idx = 0
                    mv = unused_mg[mg_idx]
                    mg_idx += 1
                    self.used_puzzles.add(f"MG_{mv}")
                    self.rooms.append(Room(idx, "MINIGAME", self.level, revealed=False, minigame_variant=mv))
                else:
                    if rtype == "MAZE":
                        self.used_puzzles.add("MAZE_USED")
                    self.rooms.append(Room(idx, rtype, self.level, revealed=False))
                idx += 1

        # Shuffle non-boss rooms slightly on Lv 2+, then put Boss Room last (always revealed)
        if self.level >= 2:
            random.shuffle(self.rooms)
        self.rooms.append(Room(idx, "BOSS", self.level, revealed=True))
        for i, r in enumerate(self.rooms):
            r.room_id = i

    def required_puzzles_cleared(self):
        return all(r.cleared for r in self.rooms if r.room_type == "PUZZLE")

    def boss_cleared(self):
        return all(r.cleared for r in self.rooms if r.room_type == "BOSS")
