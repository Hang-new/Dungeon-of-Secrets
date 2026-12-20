"""
entities.py
Core entity classes: Player, Projectile, AreaEffect, DroppedItem, Particle, FloatingText.
Implements real-time combat, character skills, cooldowns, resources, and player revival.
"""

import math
import random
import pygame
from settings import (
    CLASS_CONFIGS, ARENA_RECT, WHITE, GOLD, RED, GREEN, BLUE, CYAN, PURPLE, ORANGE,
    P1_COLOR, P2_COLOR,
)
from sprites import draw_character_figure


class Particle:
    def __init__(self, x, y, vx, vy, color, size=4, life=0.45):
        self.x = x
        self.y = y
        self.vx = vx
        self.vy = vy
        self.color = color
        self.size = size
        self.life = life
        self.max_life = life

    def update(self, dt):
        self.x += self.vx * dt
        self.y += self.vy * dt
        self.vx *= 0.94
        self.vy *= 0.94
        self.life -= dt

    def draw(self, surface):
        if self.life <= 0:
            return
        r = max(1, int(self.size * (self.life / max(0.01, self.max_life))))
        pygame.draw.circle(surface, self.color, (int(self.x), int(self.y)), r)


class FloatingText:
    def __init__(self, x, y, text, color=WHITE, life=0.95):
        self.x = x
        self.y = y
        self.text = text
        self.color = color
        self.life = life
        self.max_life = life

    def update(self, dt):
        self.y -= 34 * dt
        self.life -= dt

    def draw(self, surface, font):
        if self.life <= 0:
            return
        txt = font.render(self.text, True, self.color)
        shadow = font.render(self.text, True, (10, 10, 16))
        rect = txt.get_rect(center=(int(self.x), int(self.y)))
        surface.blit(shadow, (rect.x + 1, rect.y + 1))
        surface.blit(txt, rect)


class DroppedItem:
    """Coins, recovery orbs, or temporary powerup orbs dropped in the dungeon."""

    def __init__(self, x, y, kind="coin", value=8):
        self.x = float(x)
        self.y = float(y)
        self.kind = kind  # "coin", "hp_orb", "mp_orb", "haste_orb", "fury_orb"
        self.value = value
        self.radius = 10
        self.collected = False
        self.bob_seed = random.uniform(0, 6.28)

    def magnet_pull(self, players, dt):
        """Gently magnetize toward ONLY the single closest alive player for fair pickup competition."""
        if self.collected:
            return
        alive = [p for p in players if p.alive]
        if not alive:
            return
        nearest = min(alive, key=lambda p: math.hypot(p.x - self.x, p.y - self.y))
        dx = nearest.x - self.x
        dy = nearest.y - self.y
        dist = math.hypot(dx, dy)
        if 1.0 < dist < 78.0:
            pull = (1.0 - dist / 78.0) * 300.0 * dt
            self.x += (dx / dist) * pull
            self.y += (dy / dist) * pull

    def draw(self, surface, time_sec):
        by = int(self.y + math.sin(time_sec * 5.5 + self.bob_seed) * 3)
        cx = int(self.x)
        if self.kind == "coin":
            pygame.draw.circle(surface, GOLD, (cx, by), 8)
            pygame.draw.circle(surface, (196, 140, 28), (cx, by), 8, 2)
            pygame.draw.circle(surface, (255, 240, 170), (cx - 2, by - 2), 2)
        elif self.kind == "hp_orb":
            # Unmistakable Healing Heart + white medical cross (never confused with bullets!)
            pygame.draw.circle(surface, GREEN, (cx, by), 11, 2)
            pygame.draw.circle(surface, (238, 68, 92), (cx - 4, by - 2), 5)
            pygame.draw.circle(surface, (238, 68, 92), (cx + 4, by - 2), 5)
            pygame.draw.polygon(surface, (238, 68, 92), [(cx - 9, by), (cx + 9, by), (cx, by + 9)])
            pygame.draw.line(surface, WHITE, (cx, by - 3), (cx, by + 3), 2)
            pygame.draw.line(surface, WHITE, (cx - 3, by), (cx + 3, by), 2)
        elif self.kind == "mp_orb":
            pts = [(cx, by - 9), (cx + 7, by), (cx, by + 9), (cx - 7, by)]
            pygame.draw.polygon(surface, BLUE, pts)
            pygame.draw.polygon(surface, WHITE, pts, 1)
        elif self.kind == "haste_orb":
            pts = [(cx, by - 10), (cx + 9, by), (cx, by + 10), (cx - 9, by)]
            pygame.draw.polygon(surface, CYAN, pts)
            pygame.draw.polygon(surface, WHITE, pts, 2)
        elif self.kind == "fury_orb":
            pts = [(cx, by - 10), (cx + 9, by), (cx, by + 10), (cx - 9, by)]
            pygame.draw.polygon(surface, ORANGE, pts)
            pygame.draw.polygon(surface, GOLD, pts, 2)


class Projectile:
    """Ranged projectile fired by players (arrows, magic, fireballs) or enemies/bosses."""

    def __init__(self, x, y, vx, vy, damage, owner_team, color, radius=6,
                 life=1.4, piercing=False, splash_radius=0, owner_player=None, style="orb"):
        self.x = x
        self.y = y
        self.vx = vx
        self.vy = vy
        self.damage = damage
        self.owner_team = owner_team  # "player" or "enemy"
        self.owner_player = owner_player
        self.color = color
        self.radius = radius
        self.life = life
        self.piercing = piercing
        self.splash_radius = splash_radius
        self.style = style  # "orb", "arrow", "fireball", "pierce", "venom", "bone"
        self.hit_ids = set()
        self.alive = True
        self.trail = []

    def update(self, dt, arena_rect, obstacles=None, enemies=None):
        self.trail.append((self.x, self.y))
        if len(self.trail) > 5:
            self.trail.pop(0)

        # Gentle homing assist for player projectiles so moving monsters don't dodge by a hair
        if self.owner_team == "player" and enemies:
            spd = math.hypot(self.vx, self.vy)
            if spd > 1.0:
                cur_dx, cur_dy = self.vx / spd, self.vy / spd
                best_en = None
                best_d = 220.0
                for en in enemies:
                    if not en.alive or id(en) in self.hit_ids:
                        continue
                    dx, dy = en.x - self.x, en.y - self.y
                    d = math.hypot(dx, dy)
                    if 1.0 < d < best_d:
                        dot = (dx / d) * cur_dx + (dy / d) * cur_dy
                        if dot > 0.35:
                            best_d = d
                            best_en = (dx / d, dy / d)
                if best_en is not None:
                    turn = min(1.0, 4.2 * dt)
                    nx = cur_dx + (best_en[0] - cur_dx) * turn
                    ny = cur_dy + (best_en[1] - cur_dy) * turn
                    nmag = math.hypot(nx, ny)
                    if nmag > 0.01:
                        self.vx = (nx / nmag) * spd
                        self.vy = (ny / nmag) * spd

        self.x += self.vx * dt
        self.y += self.vy * dt
        self.life -= dt
        ax, ay, aw, ah = arena_rect
        if self.life <= 0 or not (ax <= self.x <= ax + aw and ay <= self.y <= ay + ah):
            self.alive = False
            return
        if obstacles:
            for rect in obstacles:
                if rect.collidepoint(self.x, self.y):
                    self.alive = False
                    return

    def draw(self, surface):
        # Smooth glowing comet trail
        if len(self.trail) >= 2:
            for idx, (tx0, ty0) in enumerate(self.trail):
                alpha = int(38 + idx * 28)
                tr = max(2, int(self.radius * (0.4 + 0.12 * idx)))
                ts = pygame.Surface((tr * 2 + 2, tr * 2 + 2), pygame.SRCALPHA)
                tcol = ORANGE if self.style == "fireball" else self.color
                pygame.draw.circle(ts, (*tcol, alpha), (tr + 1, tr + 1), tr)
                surface.blit(ts, (int(tx0) - tr - 1, int(ty0) - tr - 1))

        cx, cy = int(self.x), int(self.y)
        angle = math.atan2(self.vy, self.vx)
        if self.style in ("arrow", "pierce", "bone"):
            length = 22 if self.style == "pierce" else 14
            tx = cx - int(math.cos(angle) * length)
            ty = cy - int(math.sin(angle) * length)
            w = 4 if self.style == "pierce" else 3
            pygame.draw.line(surface, self.color, (tx, ty), (cx, cy), w)
            pygame.draw.circle(surface, WHITE, (cx, cy), 3 if self.style == "pierce" else 2)
        elif self.style == "fireball":
            pygame.draw.circle(surface, ORANGE, (cx, cy), self.radius + 3)
            pygame.draw.circle(surface, GOLD, (cx, cy), max(3, self.radius - 2))
            pygame.draw.circle(surface, WHITE, (cx, cy), 3)
        else:
            pygame.draw.circle(surface, self.color, (cx, cy), self.radius)
            pygame.draw.circle(surface, WHITE, (cx, cy), max(2, self.radius // 2))


class AreaEffect:
    """Visual and damaging AoE effects (melee arcs, Power Strike, Meteor, Boss slams)."""

    def __init__(self, x, y, radius, damage, owner_team, color, duration=0.32,
                 delay=0.0, owner_player=None, kind="ring", angle=0.0):
        self.x = x
        self.y = y
        self.radius = radius
        self.damage = damage
        self.owner_team = owner_team
        self.owner_player = owner_player
        self.color = color
        self.duration = duration
        self.max_duration = duration
        self.delay = delay
        self.kind = kind  # "ring", "meteor", "slash", "taunt"
        self.angle = angle
        self.triggered = False
        self.alive = True

    def update(self, dt):
        if self.delay > 0:
            self.delay -= dt
            return False  # Not ready to deal damage yet
        should_hit = not self.triggered
        self.triggered = True
        self.duration -= dt
        if self.duration <= 0:
            self.alive = False
        return should_hit

    def draw(self, surface):
        cx, cy = int(self.x), int(self.y)
        r = int(self.radius)
        if self.delay > 0:
            # Telegraph warning ring (e.g. Meteor landing zone or Boss slam)
            surf = pygame.Surface((r * 2 + 6, r * 2 + 6), pygame.SRCALPHA)
            pygame.draw.circle(surf, (*self.color, 55), (r + 3, r + 3), r)
            pygame.draw.circle(surf, (*self.color, 210), (r + 3, r + 3), r, 3)
            inner = max(4, int(r * (1.0 - min(1.0, self.delay / 0.55))))
            pygame.draw.circle(surf, (255, 255, 255, 160), (r + 3, r + 3), inner, 2)
            surface.blit(surf, (cx - r - 3, cy - r - 3))
            return

        progress = 1.0 - max(0.0, self.duration / max(0.01, self.max_duration))
        alpha = max(0, int((1.0 - progress) * 220))

        if self.kind == "slash":
            # Directional glowing crescent weapon wave!
            cur_r = max(12, int(r * (0.72 + 0.35 * progress)))
            surf = pygame.Surface((cur_r * 2 + 12, cur_r * 2 + 12), pygame.SRCALPHA)
            mid = cur_r + 6
            pts_outer = []
            pts_inner = []
            span = 1.35
            steps = 10
            for i in range(steps + 1):
                t = -span + (2 * span * i / steps)
                a = self.angle + t
                pts_outer.append((mid + math.cos(a) * cur_r, mid + math.sin(a) * cur_r))
                in_r = cur_r * (0.42 + 0.35 * abs(t / span))
                pts_inner.append((mid + math.cos(a) * in_r, mid + math.sin(a) * in_r))
            crescent = pts_outer + list(reversed(pts_inner))
            pygame.draw.polygon(surf, (*self.color, alpha), crescent)
            pygame.draw.lines(surf, (255, 255, 255, min(255, alpha + 30)), False, pts_outer, 3)
            surface.blit(surf, (cx - mid, cy - mid))
            return

        cur_r = max(6, int(r * (0.45 + 0.55 * progress)))
        surf = pygame.Surface((cur_r * 2 + 8, cur_r * 2 + 8), pygame.SRCALPHA)
        pygame.draw.circle(surf, (*self.color, alpha // 2), (cur_r + 4, cur_r + 4), cur_r)
        pygame.draw.circle(surf, (*self.color, alpha), (cur_r + 4, cur_r + 4), cur_r, 4)
        surface.blit(surf, (cx - cur_r - 4, cy - cur_r - 4))


class Player:
    """Represents Player 1 or Player 2 with class stats, skills, inventory, and revival."""

    def __init__(self, player_index, class_name, x, y):
        cfg = CLASS_CONFIGS[class_name]
        self.player_index = player_index  # 0 for P1, 1 for P2
        self.label = f"P{player_index + 1}"
        self.class_name = class_name
        self.cfg = cfg

        self.x = float(x)
        self.y = float(y)
        self.radius = 18
        self.facing = (1.0, 0.0) if player_index == 0 else (-1.0, 0.0)
        self.aim_dir = self.facing
        self.aim_target = None
        self.walk_phase = 0.0
        self.is_moving = False
        self.on_ice = False
        self.ice_vx = 0.0
        self.ice_vy = 0.0

        # Core stats
        self.max_hp = cfg["hp"]
        self.hp = float(self.max_hp)
        self.max_mp = cfg["mp"]
        self.mp = float(self.max_mp)
        self.atk = cfg["atk"]
        self.defense = cfg["defense"]
        self.speed = cfg["speed"]

        # Individual resources (each hero owns the coins they personally pick up!)
        self.coins = 12
        self.hp_potions = 2
        self.mp_potions = 1
        self.revive_crystals = 1
        self.upgrades = []
        self.shop_buys = {}  # Tracks per-item purchase count for dynamic price increases!

        # Per-player MVP performance stats
        self.mvp_damage = 0
        self.mvp_kills = 0
        self.mvp_revives = 0
        self.mvp_puzzles = 0
        self.mvp_coins = 0

        # State & combat timers
        self.downed = False
        self.basic_cd = 0.0
        self.skill1_cd = 0.0
        self.skill2_cd = 0.0
        self.attack_anim = 0.0
        self.hurt_flash = 0.0
        self.invuln_timer = 0.0

        # Active buffs & kinetic dash state
        self.shield_block_timer = 0.0
        self.team_shield_hp = 0.0
        self.taunt_timer = 0.0
        self.haste_timer = 0.0
        self.fury_timer = 0.0
        self.dash_timer = 0.0
        self.dash_cd = 0.0
        self.dash_dir = (0.0, 0.0)
        self.afterimages = []  # [(x, y, life)]
        self.last_skill_time = -10.0

    @property
    def alive(self):
        return not self.downed

    @property
    def mvp_score(self):
        return int(
            self.mvp_damage
            + self.mvp_kills * 35
            + self.mvp_revives * 80
            + self.mvp_puzzles * 40
            + self.mvp_coins * 3
        )

    @property
    def effective_atk(self):
        return int(round(self.atk * (1.35 if self.fury_timer > 0 else 1.0)))

    @property
    def is_ranged(self):
        return self.cfg["attack_type"] != "melee"

    def update_aim_target(self, enemies, barrels=None, chests=None, puzzle_targets=None):
        """Auto-lock onto the best enemy (or puzzle target/barrel/chest) while moving freely!"""
        if self.downed:
            self.aim_target = None
            self.aim_dir = self.facing
            return

        max_range = 620.0 if self.is_ranged else 175.0
        best_target = None
        best_score = 1e9
        fx, fy = self.facing

        primary_pool = list(enemies)
        if puzzle_targets:
            primary_pool.extend(t for t in puzzle_targets if t.alive)

        for en in primary_pool:
            if not en.alive:
                continue
            dx, dy = en.x - self.x, en.y - self.y
            dist = math.hypot(dx, dy)
            if dist <= max_range:
                dot = ((dx / dist) * fx + (dy / dist) * fy) if dist > 0.1 else 0.0
                score = dist * (1.0 - 0.22 * dot)
                if score < best_score:
                    best_score = score
                    best_target = en

        # Secondary lock-on: volatile barrels or unopened chests when no enemy is locked
        if best_target is None:
            prop_range = 360.0 if self.is_ranged else 125.0
            candidates = []
            if barrels:
                candidates.extend(b for b in barrels if not b.exploded and b.fuse_timer <= 0)
            if chests:
                candidates.extend(c for c in chests if not c.opened)
            for prop in candidates:
                dx, dy = prop.x - self.x, prop.y - self.y
                dist = math.hypot(dx, dy)
                if dist <= prop_range and dist < best_score:
                    best_score = dist
                    best_target = prop

        self.aim_target = best_target
        if best_target is not None:
            dx = best_target.x - self.x
            dy = best_target.y - self.y
            dist = math.hypot(dx, dy)
            if dist > 0.1:
                self.aim_dir = (dx / dist, dy / dist)
            else:
                self.aim_dir = self.facing
        else:
            self.aim_dir = self.facing

    def dash(self, sound, particles):
        """Trigger a fast dodge-roll dash with invulnerability frames and afterimage ghosts."""
        if self.downed or self.dash_cd > 0 or self.dash_timer > 0:
            return False
        self.dash_timer = 0.16
        self.dash_cd = 0.95
        self.invuln_timer = max(self.invuln_timer, 0.24)
        self.dash_dir = self.facing
        sound.play("dash")
        col = P1_COLOR if self.player_index == 0 else P2_COLOR
        for _ in range(10):
            ang = random.uniform(0, math.tau)
            spd = random.uniform(55, 150)
            particles.append(Particle(self.x, self.y + 8, math.cos(ang) * spd, math.sin(ang) * spd, col, 4, 0.32))
        return True

    def update(self, dt):
        self.basic_cd = max(0.0, self.basic_cd - dt)
        self.skill1_cd = max(0.0, self.skill1_cd - dt)
        self.skill2_cd = max(0.0, self.skill2_cd - dt)
        self.attack_anim = max(0.0, self.attack_anim - dt * 3.8)
        self.hurt_flash = max(0.0, self.hurt_flash - dt)
        self.invuln_timer = max(0.0, self.invuln_timer - dt)
        self.shield_block_timer = max(0.0, self.shield_block_timer - dt)
        self.taunt_timer = max(0.0, self.taunt_timer - dt)
        self.haste_timer = max(0.0, self.haste_timer - dt)
        self.fury_timer = max(0.0, self.fury_timer - dt)
        self.dash_cd = max(0.0, self.dash_cd - dt)
        self.is_moving = (self.dash_timer > 0)
        if self.dash_timer > 0:
            self.dash_timer = max(0.0, self.dash_timer - dt)
            self.afterimages.append([self.x, self.y, 0.20])
        for img in self.afterimages:
            img[2] -= dt
        self.afterimages = [img for img in self.afterimages if img[2] > 0]

        # Gentle passive MP regeneration while alive
        if self.alive and self.mp < self.max_mp:
            self.mp = min(self.max_mp, self.mp + 1.6 * dt)

    def move(self, dx, dy, dt, arena_rect, obstacles=None):
        if self.downed:
            self.ice_vx = 0.0
            self.ice_vy = 0.0
            return
        if self.dash_timer > 0:
            dx, dy = self.dash_dir
            cur_speed = 650.0
            self.is_moving = True
            step_x = dx * cur_speed * dt
            step_y = dy * cur_speed * dt
        else:
            mag = math.hypot(dx, dy)
            cur_speed = self.speed * (1.38 if self.haste_timer > 0 else 1.0)
            if mag > 0:
                dx /= mag
                dy /= mag
                self.facing = (dx, dy)
                self.is_moving = True
                self.walk_phase += dt * (14.5 if self.haste_timer > 0 else 11.0)
                if self.on_ice:
                    blend = min(1.0, 8.5 * dt)
                    target_vx = dx * cur_speed * 1.12
                    target_vy = dy * cur_speed * 1.12
                    self.ice_vx += (target_vx - self.ice_vx) * blend
                    self.ice_vy += (target_vy - self.ice_vy) * blend
                    step_x = self.ice_vx * dt
                    step_y = self.ice_vy * dt
                else:
                    self.ice_vx = dx * cur_speed * 0.4
                    self.ice_vy = dy * cur_speed * 0.4
                    step_x = dx * cur_speed * dt
                    step_y = dy * cur_speed * dt
            else:
                if self.on_ice and math.hypot(self.ice_vx, self.ice_vy) > 14.0:
                    decay = max(0.0, 1.0 - 3.6 * dt)
                    self.ice_vx *= decay
                    self.ice_vy *= decay
                    step_x = self.ice_vx * dt
                    step_y = self.ice_vy * dt
                else:
                    self.ice_vx = 0.0
                    self.ice_vy = 0.0
                    return

        ax, ay, aw, ah = arena_rect

        # Move X then check obstacles (with smooth corner-sliding around maze wall edges!)
        new_x = max(ax + self.radius, min(ax + aw - self.radius, self.x + step_x))
        rect_x = pygame.Rect(int(new_x - self.radius), int(self.y - self.radius), self.radius * 2, self.radius * 2)
        hit_x = next((o for o in obstacles if rect_x.colliderect(o)), None) if obstacles else None
        if hit_x is None:
            self.x = new_x
        elif abs(dy) < 0.1:
            # Corner-slide vertically around horizontal wall tips
            if self.y < hit_x.top and (hit_x.top - self.y) > self.radius - 14:
                self.y = max(ay + self.radius, self.y - 120 * dt)
            elif self.y > hit_x.bottom and (self.y - hit_x.bottom) > self.radius - 14:
                self.y = min(ay + ah - self.radius, self.y + 120 * dt)

        # Move Y then check obstacles (with smooth corner-sliding!)
        new_y = max(ay + self.radius, min(ay + ah - self.radius, self.y + step_y))
        rect_y = pygame.Rect(int(self.x - self.radius), int(new_y - self.radius), self.radius * 2, self.radius * 2)
        hit_y = next((o for o in obstacles if rect_y.colliderect(o)), None) if obstacles else None
        if hit_y is None:
            self.y = new_y
        elif abs(dx) < 0.1:
            if self.x < hit_y.left and (hit_y.left - self.x) > self.radius - 14:
                self.x = max(ax + self.radius, self.x - 120 * dt)
            elif self.x > hit_y.right and (self.x - hit_y.right) > self.radius - 14:
                self.x = min(ax + aw - self.radius, self.x + 120 * dt)

    def take_damage(self, raw_damage, sound, floating_texts, ignore_invuln=False):
        if getattr(self, "creator_invulnerable", False):
            return 0
        if self.downed:
            return 0
        if self.invuln_timer > 0 and not ignore_invuln:
            return 0

        eff_def = self.defense + (5 if self.taunt_timer > 0 else 0)
        dmg = max(1, int(round(raw_damage - eff_def)))

        # Knight Shield Block reduces damage by 70%
        if self.shield_block_timer > 0:
            dmg = max(1, int(round(dmg * 0.3)))
            sound.play("shield")
            floating_texts.append(FloatingText(self.x, self.y - 34, f"BLOCK -{dmg}", CYAN))
        else:
            sound.play("hit_player")

        # Team Shield absorbs damage first
        if self.team_shield_hp > 0:
            absorbed = min(self.team_shield_hp, dmg)
            self.team_shield_hp -= absorbed
            dmg -= absorbed
            if absorbed > 0 and dmg == 0:
                floating_texts.append(FloatingText(self.x, self.y - 34, "SHIELDED!", GOLD))

        if dmg > 0:
            self.hp = max(0.0, self.hp - dmg)
            self.hurt_flash = 0.22
            self.invuln_timer = 0.35
            floating_texts.append(FloatingText(self.x, self.y - 26, f"-{int(dmg)}", RED))

        if self.hp <= 0:
            self.hp = 0.0
            self.downed = True
            self.shield_block_timer = 0.0
            self.taunt_timer = 0.0
            floating_texts.append(FloatingText(self.x, self.y - 40, f"{self.label} DOWN!", RED, 1.5))
        return dmg

    def heal_hp(self, amount):
        if self.downed:
            return 0
        old = self.hp
        self.hp = min(self.max_hp, self.hp + amount)
        return int(self.hp - old)

    def restore_mp(self, amount):
        if self.downed:
            return 0
        old = self.mp
        self.mp = min(self.max_mp, self.mp + amount)
        return int(self.mp - old)

    def use_hp_potion(self, sound, floating_texts):
        if self.downed or self.hp_potions <= 0 or (self.hp >= self.max_hp and self.mp >= self.max_mp):
            sound.play("error")
            return False
        self.hp_potions -= 1
        healed = self.heal_hp(65)
        restored = self.restore_mp(20)
        sound.play("potion")
        msg = f"+{healed} HP!" if restored <= 0 else f"+{healed} HP, +{restored} MP!"
        floating_texts.append(FloatingText(self.x, self.y - 32, msg, GREEN))
        return True

    def use_mp_potion(self, sound, floating_texts):
        if self.downed or self.mp_potions <= 0 or self.mp >= self.max_mp:
            sound.play("error")
            return False
        self.mp_potions -= 1
        restored = self.restore_mp(35)
        sound.play("potion")
        floating_texts.append(FloatingText(self.x, self.y - 32, f"+{restored} MP", BLUE))
        return True

    def revive_teammate(self, teammate, sound, floating_texts, particles):
        if self.downed or not teammate.downed:
            return False
        dist = math.hypot(self.x - teammate.x, self.y - teammate.y)
        if dist > 96:
            return False
        if self.revive_crystals <= 0:
            sound.play("error")
            floating_texts.append(FloatingText(self.x, self.y - 32, "No Revival Crystal!", RED))
            return False
        self.revive_crystals -= 1
        self.mvp_revives += 1
        teammate.downed = False
        teammate.hp = max(1.0, round(teammate.max_hp * 0.55))
        teammate.invuln_timer = 1.5
        sound.play("revive")
        floating_texts.append(FloatingText(teammate.x, teammate.y - 36, "REVIVED!", GOLD, 1.3))
        for _ in range(18):
            ang = random.uniform(0, math.tau)
            spd = random.uniform(45, 130)
            particles.append(Particle(teammate.x, teammate.y, math.cos(ang) * spd, math.sin(ang) * spd, GOLD, 5, 0.65))
        return True

    def basic_attack(self, projectiles, area_effects, sound):
        """Standard attack (0 MP cost)."""
        if self.downed or self.basic_cd > 0:
            return
        self.basic_cd = self.cfg["basic_cd"]
        self.attack_anim = 1.0
        fx, fy = self.aim_dir
        ang = math.atan2(fy, fx)
        atk_val = self.effective_atk

        if self.class_name == "Knight":
            sound.play("sword")
            area_effects.append(AreaEffect(
                self.x + fx * 30, self.y + fy * 30, 52, atk_val,
                "player", (130, 215, 255), duration=0.18, owner_player=self, kind="slash", angle=ang
            ))
        elif self.class_name == "Tank":
            sound.play("bash")
            area_effects.append(AreaEffect(
                self.x + fx * 28, self.y + fy * 28, 48, atk_val,
                "player", ORANGE, duration=0.20, owner_player=self, kind="slash", angle=ang
            ))
        elif self.class_name == "Mage":
            sound.play("magic")
            projectiles.append(Projectile(
                self.x + fx * 20, self.y + fy * 20, fx * 450, fy * 450,
                atk_val, "player", PURPLE, radius=7, life=1.1, owner_player=self, style="orb"
            ))
        elif self.class_name == "Archer":
            sound.play("arrow")
            projectiles.append(Projectile(
                self.x + fx * 20, self.y + fy * 20, fx * 590, fy * 590,
                atk_val, "player", (130, 245, 155), radius=5, life=1.0, owner_player=self, style="arrow"
            ))

    def use_skill1(self, players, enemies, projectiles, area_effects, sound, floating_texts):
        """Class Skill 1 (Proposal Section 8)."""
        if self.downed or self.skill1_cd > 0:
            return
        cost = self.cfg["skill1_mp"]
        if self.mp < cost:
            sound.play("error")
            floating_texts.append(FloatingText(self.x, self.y - 32, "Low MP!", BLUE, 0.7))
            return

        self.mp -= cost
        self.skill1_cd = self.cfg["skill1_cd"]
        self.attack_anim = 1.0
        fx, fy = self.aim_dir
        atk_val = self.effective_atk

        if self.class_name == "Knight":
            # Shield Block
            self.shield_block_timer = 3.0
            sound.play("shield")
            area_effects.append(AreaEffect(
                self.x, self.y, 78, int(atk_val * 0.9), "player", CYAN, duration=0.28, owner_player=self
            ))
            floating_texts.append(FloatingText(self.x, self.y - 34, "SHIELD!", CYAN))

        elif self.class_name == "Mage":
            # Fireball (explosive splash)
            sound.play("fireball")
            projectiles.append(Projectile(
                self.x + fx * 22, self.y + fy * 22, fx * 390, fy * 390,
                int(atk_val * 2.0), "player", ORANGE, radius=11, life=1.2,
                splash_radius=85, owner_player=self, style="fireball"
            ))
            floating_texts.append(FloatingText(self.x, self.y - 34, "FIREBALL!", ORANGE))

        elif self.class_name == "Archer":
            # Double Shot
            sound.play("arrow")
            base_ang = math.atan2(fy, fx)
            for off in (-0.13, 0.13):
                ang = base_ang + off
                projectiles.append(Projectile(
                    self.x + math.cos(ang) * 20, self.y + math.sin(ang) * 20,
                    math.cos(ang) * 600, math.sin(ang) * 600,
                    int(atk_val * 1.35), "player", GOLD, radius=5, life=1.0,
                    owner_player=self, style="arrow"
                ))
            floating_texts.append(FloatingText(self.x, self.y - 34, "TWIN SHOT!", GREEN))

        elif self.class_name == "Tank":
            # Taunt (forces nearby enemies to switch target to Tank!)
            self.taunt_timer = 5.0
            sound.play("taunt")
            for en in enemies:
                if en.alive and math.hypot(en.x - self.x, en.y - self.y) <= 340:
                    en.taunt_target = self
                    en.taunt_timer = 5.0
            area_effects.append(AreaEffect(
                self.x, self.y, 130, int(atk_val * 0.8), "player", RED, duration=0.35, owner_player=self
            ))
            floating_texts.append(FloatingText(self.x, self.y - 34, "TAUNT!", ORANGE))
        return True

    def use_skill2(self, players, enemies, projectiles, area_effects, sound, floating_texts):
        """Class Skill 2 - Ultimate Special Ability (Proposal Section 8)."""
        if self.downed or self.skill2_cd > 0:
            return
        cost = self.cfg["skill2_mp"]
        if self.mp < cost:
            sound.play("error")
            floating_texts.append(FloatingText(self.x, self.y - 32, "Low MP!", BLUE, 0.7))
            return

        self.mp -= cost
        self.skill2_cd = self.cfg["skill2_cd"]
        self.attack_anim = 1.0
        fx, fy = self.aim_dir
        atk_val = self.effective_atk

        if self.class_name == "Knight":
            # Power Strike
            sound.play("meteor")
            area_effects.append(AreaEffect(
                self.x + fx * 46, self.y + fy * 46, 96, int(atk_val * 2.6),
                "player", GOLD, duration=0.30, owner_player=self, kind="slash", angle=math.atan2(fy, fx)
            ))
            floating_texts.append(FloatingText(self.x, self.y - 36, "POWER STRIKE!", GOLD))

        elif self.class_name == "Mage":
            # Meteor Strike (targets nearest enemy or forward spot)
            sound.play("meteor")
            tx, ty = self.x + fx * 170, self.y + fy * 170
            alive_enemies = [e for e in enemies if e.alive]
            if alive_enemies:
                nearest = min(alive_enemies, key=lambda e: math.hypot(e.x - self.x, e.y - self.y))
                if math.hypot(nearest.x - self.x, nearest.y - self.y) < 380:
                    tx, ty = nearest.x, nearest.y
            area_effects.append(AreaEffect(
                tx, ty, 118, int(atk_val * 3.2), "player", RED, duration=0.38,
                delay=0.40, owner_player=self, kind="meteor"
            ))
            floating_texts.append(FloatingText(self.x, self.y - 36, "METEOR!", RED))

        elif self.class_name == "Archer":
            # Piercing Arrow
            sound.play("pierce")
            projectiles.append(Projectile(
                self.x + fx * 22, self.y + fy * 22, fx * 720, fy * 720,
                int(atk_val * 2.6), "player", CYAN, radius=8, life=1.1,
                piercing=True, owner_player=self, style="pierce"
            ))
            floating_texts.append(FloatingText(self.x, self.y - 36, "PIERCE BEAM!", CYAN))

        elif self.class_name == "Tank":
            # Team Shield (grants shield HP to BOTH teammates!)
            sound.play("shield")
            for p in players:
                if p.alive:
                    p.team_shield_hp = max(p.team_shield_hp, 45.0)
                    floating_texts.append(FloatingText(p.x, p.y - 36, "+45 SHIELD!", GOLD))
        return True

    def draw(self, surface, font_small, time_sec):
        tag_col = P1_COLOR if self.player_index == 0 else P2_COLOR
        # Translucent dash afterimage ghosts
        for ax_pos, ay_pos, life in self.afterimages:
            alpha = max(20, int(life / 0.20 * 145))
            ghost = pygame.Surface((40, 40), pygame.SRCALPHA)
            pygame.draw.circle(ghost, (*tag_col, alpha), (20, 20), 15)
            surface.blit(ghost, (int(ax_pos) - 20, int(ay_pos) - 22))

        # Powerup aura ring (Fury / Haste)
        if self.fury_timer > 0 or self.haste_timer > 0:
            acol = ORANGE if self.fury_timer > 0 else CYAN
            ar = 24 + int(math.sin(time_sec * 12.0) * 2)
            aura = pygame.Surface((ar * 2 + 4, ar * 2 + 4), pygame.SRCALPHA)
            pygame.draw.circle(aura, (*acol, 120), (ar + 2, ar + 2), ar, 2)
            surface.blit(aura, (int(self.x) - ar - 2, int(self.y) - ar - 2))

        # Face movement direction while walking/idle; turn toward aim_dir during attacks!
        visual_facing = self.aim_dir if self.attack_anim > 0.05 else self.facing
        draw_character_figure(
            surface, self.x, self.y, self.class_name,
            facing=visual_facing,
            walk_phase=self.walk_phase,
            attack_anim=self.attack_anim,
            scale=1.0,
            hurt=(self.hurt_flash > 0),
            downed=self.downed,
            shield_block=(self.shield_block_timer > 0),
            team_shield=(self.team_shield_hp > 0),
            taunt=(self.taunt_timer > 0),
            player_index=self.player_index,
            time_sec=time_sec,
            moving=self.is_moving,
        )
        # Small floating P1/P2 tag above head
        tag_col = P1_COLOR if self.player_index == 0 else P2_COLOR
        tag = font_small.render(self.label, True, tag_col)
        surface.blit(tag, tag.get_rect(center=(int(self.x), int(self.y - 38))))
