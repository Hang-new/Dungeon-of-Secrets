"""
enemies.py
Rule-based Enemy AI and Multi-Phase Level Bosses (Proposal Sections 6.2, 6.3, 9).
Supports detection, chasing, ranged kiting, cooldowns, taunt target switching,
and dynamic boss phase transitions below 50% HP.
"""

import math
import random
import pygame
from settings import LEVEL_CONFIGS, RED, GREEN, PURPLE, ORANGE, GOLD, CYAN
from entities import Projectile, AreaEffect, DroppedItem, FloatingText, Particle
from sprites import draw_enemy_figure, draw_boss_figure


class Enemy:
    """Standard dungeon enemy with rule-based AI states."""

    def __init__(self, x, y, kind="goblin", level=1):
        self.x = float(x)
        self.y = float(y)
        self.kind = kind
        self.level = level
        self.anim_seed = random.uniform(0, 6.28)
        self.facing = (-1.0, 0.0)
        self.state = "IDLE"  # IDLE, CHASE, ATTACK, COOLDOWN, DEFEATED
        self.alive = True
        self.hurt_flash = 0.0
        self.taunt_target = None
        self.taunt_timer = 0.0
        self.is_boss = False
        self.kb_vx = 0.0
        self.kb_vy = 0.0

        scale = 1.0 + (level - 1) * 0.24
        self.skill_windup = 0.0
        self.lunge_timer = 0.0
        self.lunge_dir = (-1.0, 0.0)
        self.lunge_hit_done = False

        if kind == "goblin":
            self.max_hp = int(46 * scale)
            self.atk = int(9 * scale)
            self.speed = 118 + level * 7
            self.radius = 16
            self.attack_range = 34
            self.detect_range = 430
            self.attack_cd_max = 1.15
            self.skill_cd_max = 3.5
            self.skill_range = 220
            self.skill_color = GOLD
            self.is_ranged = False
            self.coin_drop = 4 + level
        elif kind == "skeleton":
            self.max_hp = int(40 * scale)
            self.atk = int(10 * scale)
            self.speed = 92 + level * 5
            self.radius = 16
            self.attack_range = 290
            self.detect_range = 520
            self.attack_cd_max = 1.65
            self.skill_cd_max = 3.8
            self.skill_range = 340
            self.skill_color = CYAN
            self.is_ranged = True
            self.coin_drop = 4 + level
        elif kind == "slime":
            self.max_hp = int(72 * scale)
            self.atk = int(11 * scale)
            self.speed = 76 + level * 4
            self.radius = 19
            self.attack_range = 36
            self.detect_range = 390
            self.attack_cd_max = 1.35
            self.skill_cd_max = 4.0
            self.skill_range = 190
            self.skill_color = GREEN
            self.is_ranged = False
            self.coin_drop = 5 + level
        elif kind == "magma_mage":
            self.max_hp = int(54 * scale)
            self.atk = int(13 * scale)
            self.speed = 96 + level * 5
            self.radius = 17
            self.attack_range = 310
            self.detect_range = 520
            self.attack_cd_max = 1.55
            self.skill_cd_max = 3.9
            self.skill_range = 360
            self.skill_color = ORANGE
            self.is_ranged = True
            self.coin_drop = 5 + level
        else:  # shadow_knight
            self.max_hp = int(90 * scale)
            self.atk = int(15 * scale)
            self.speed = 112 + level * 6
            self.radius = 20
            self.attack_range = 42
            self.detect_range = 480
            self.attack_cd_max = 1.25
            self.skill_cd_max = 3.4
            self.skill_range = 285
            self.skill_color = PURPLE
            self.is_ranged = False
            self.coin_drop = 6 + level

        self.hp = float(self.max_hp)
        self.attack_cd = random.uniform(0.3, 0.9)
        self.skill_cd = random.uniform(1.4, 2.8)

    def _select_target(self, players):
        """Rule-based target selection: honor Tank Taunt first, then nearest alive player."""
        if self.taunt_timer > 0 and self.taunt_target and self.taunt_target.alive:
            return self.taunt_target
        alive = [p for p in players if p.alive]
        if not alive:
            return None
        return min(alive, key=lambda p: math.hypot(p.x - self.x, p.y - self.y))

    def apply_knockback(self, src_x, src_y, force=220.0):
        dx = self.x - src_x
        dy = self.y - src_y
        dist = math.hypot(dx, dy)
        if dist > 0.1:
            mult = 0.22 if self.is_boss else 1.0
            self.kb_vx += (dx / dist) * force * mult
            self.kb_vy += (dy / dist) * force * mult

    def take_damage(self, amount, sound, floating_texts, particles, drops, is_crit=False):
        if not self.alive:
            return
        self.hp -= amount
        self.hurt_flash = 0.18
        sound.play("crit" if is_crit else "hit_enemy")
        lbl = f"CRIT! -{int(amount)}" if is_crit else f"-{int(amount)}"
        floating_texts.append(FloatingText(self.x, self.y - self.radius - 10, lbl, CYAN if is_crit else GOLD))
        spark_cnt = 11 if is_crit else 5
        for _ in range(spark_cnt):
            ang = random.uniform(0, math.tau)
            spd = random.uniform(55, 165 if is_crit else 120)
            particles.append(Particle(self.x, self.y, math.cos(ang) * spd, math.sin(ang) * spd, GOLD if is_crit else ORANGE, 4 if is_crit else 3, 0.32))

        if self.hp <= 0:
            self.hp = 0
            self.alive = False
            self.state = "DEFEATED"
            sound.play("enemy_die")
            # Monsters drop physical coins (whoever eats a coin owns it; healing/stats come from Vending Machine!)
            if self.is_boss:
                for i in range(6):
                    ang = (math.tau * i) / 6.0
                    drops.append(DroppedItem(
                        self.x + math.cos(ang) * 34,
                        self.y + math.sin(ang) * 28,
                        "coin",
                        5 + self.level,
                    ))
            elif self.kind == "shadow_knight" or random.random() < 0.85:
                drops.append(DroppedItem(self.x, self.y, "coin", self.coin_drop))
            for _ in range(14):
                ang = random.uniform(0, math.tau)
                spd = random.uniform(50, 160)
                particles.append(Particle(self.x, self.y, math.cos(ang) * spd, math.sin(ang) * spd, RED, 4, 0.45))

    def update(self, dt, players, projectiles, area_effects, arena_rect, sound, floating_texts, minions=None, obstacles=None):
        if not self.alive:
            return
        self.hurt_flash = max(0.0, self.hurt_flash - dt)
        self.attack_cd = max(0.0, self.attack_cd - dt)
        self.skill_cd = max(0.0, self.skill_cd - dt)
        self.taunt_timer = max(0.0, self.taunt_timer - dt)
        if abs(self.kb_vx) > 1.0 or abs(self.kb_vy) > 1.0:
            self._move_by(self.kb_vx * dt, self.kb_vy * dt, arena_rect, obstacles)
            decay = max(0.0, 1.0 - 11.0 * dt)
            self.kb_vx *= decay
            self.kb_vy *= decay

        target = self._select_target(players)
        if not target:
            self.state = "IDLE"
            self.skill_windup = 0.0
            self.lunge_timer = 0.0
            return

        # Active Goblin Dash-Lunge movement & contact hit!
        if self.lunge_timer > 0:
            self.lunge_timer = max(0.0, self.lunge_timer - dt)
            self._move_by(self.lunge_dir[0] * 335.0 * dt, self.lunge_dir[1] * 335.0 * dt, arena_rect, obstacles)
            if not self.lunge_hit_done:
                for p in players:
                    if p.alive and math.hypot(p.x - self.x, p.y - self.y) <= self.radius + p.radius + 6:
                        p.take_damage(int(self.atk * 1.15), sound, floating_texts)
                        self.lunge_hit_done = True
                        break
            return

        dx = target.x - self.x
        dy = target.y - self.y
        dist = math.hypot(dx, dy)
        if dist > 0.01:
            self.facing = (dx / dist, dy / dist)

        if dist > self.detect_range:
            self.state = "IDLE"
            self.skill_windup = 0.0
            return

        # Active Skill Windup -> Execute unique monster skill when windup finishes!
        if self.skill_windup > 0:
            self.skill_windup -= dt
            if self.skill_windup <= 0:
                self.skill_windup = 0.0
                self._cast_mob_skill(target, players, projectiles, area_effects, sound, floating_texts)
                self.skill_cd = self.skill_cd_max
                self.attack_cd = max(self.attack_cd, 0.75)
            return

        # Trigger unique regular-monster skill windup when off cooldown & in skill range!
        min_skill_d = 45.0 if self.kind == "goblin" else 0.0
        if self.skill_cd <= 0 and min_skill_d <= dist <= self.skill_range:
            self.skill_windup = 0.42
            self.state = "SKILL_WINDUP"
            return

        if dist <= self.attack_range:
            if self.attack_cd <= 0:
                self.state = "ATTACK"
                self._perform_attack(target, projectiles, sound, floating_texts)
                self.attack_cd = self.attack_cd_max
            else:
                self.state = "COOLDOWN"
                # Ranged enemies back away slightly if player is too close
                if self.is_ranged and dist < 140:
                    self._move_by(-self.facing[0] * self.speed * 0.65 * dt, -self.facing[1] * self.speed * 0.65 * dt, arena_rect, obstacles)
        else:
            self.state = "CHASE"
            self._move_by(self.facing[0] * self.speed * dt, self.facing[1] * self.speed * dt, arena_rect, obstacles)

    def _cast_mob_skill(self, target, players, projectiles, area_effects, sound, floating_texts):
        """Execute each regular monster's signature telegraphed skill!"""
        fx, fy = self.facing
        base_ang = math.atan2(fy, fx)

        if self.kind == "goblin":
            # Goblin Raider Skill: Rapid Dagger Lunge + Thrown Knife!
            self.lunge_dir = (fx, fy)
            self.lunge_timer = 0.24
            self.lunge_hit_done = False
            sound.play("dash")
            floating_texts.append(FloatingText(self.x, self.y - 26, "LUNGE!", GOLD, 0.65))
            projectiles.append(Projectile(
                self.x + fx * 16, self.y + fy * 16, fx * 310, fy * 310,
                max(5, int(self.atk * 0.85)), "enemy", GOLD, radius=5, life=1.4, style="arrow"
            ))

        elif self.kind == "skeleton":
            # Skeleton Archer Skill: Triple Bone Spread Volley (-22°, 0°, +22°)!
            sound.play("arrow")
            floating_texts.append(FloatingText(self.x, self.y - 26, "BONE FAN!", CYAN, 0.65))
            for deg in (-22, 0, 22):
                ang = base_ang + math.radians(deg)
                projectiles.append(Projectile(
                    self.x + math.cos(ang) * 18, self.y + math.sin(ang) * 18,
                    math.cos(ang) * 290, math.sin(ang) * 290,
                    self.atk, "enemy", (225, 240, 215), radius=5, life=1.8, style="bone"
                ))

        elif self.kind == "slime":
            # Acid Slime Skill: Telegraphed Acid Splash Nova + 4 Poison Droplets!
            sound.play("fireball")
            floating_texts.append(FloatingText(self.x, self.y - 26, "ACID SPLASH!", GREEN, 0.7))
            area_effects.append(AreaEffect(
                self.x, self.y, 72, int(self.atk * 1.15), "enemy", GREEN, duration=0.32, delay=0.45
            ))
            for i in range(4):
                ang = base_ang + math.pi * 0.25 + i * (math.pi * 0.5)
                projectiles.append(Projectile(
                    self.x, self.y, math.cos(ang) * 215, math.sin(ang) * 215,
                    max(5, int(self.atk * 0.85)), "enemy", (126, 242, 98), radius=6, life=1.5
                ))

        elif self.kind == "magma_mage":
            # Magma Mage Skill: Targeted Molten Flame Pillar under Hero + Twin Ember Orbs!
            sound.play("fireball")
            floating_texts.append(FloatingText(self.x, self.y - 26, "FLAME PILLAR!", ORANGE, 0.7))
            area_effects.append(AreaEffect(
                target.x, target.y, 68, int(self.atk * 1.2), "enemy", ORANGE, duration=0.34, delay=0.55
            ))
            for deg in (-14, 14):
                ang = base_ang + math.radians(deg)
                projectiles.append(Projectile(
                    self.x, self.y, math.cos(ang) * 255, math.sin(ang) * 255,
                    max(6, int(self.atk * 0.85)), "enemy", ORANGE, radius=6, life=1.7, style="fireball"
                ))

        else:  # shadow_knight
            # Shadow Knight Skill: Twin Dark Crescent Beams + Dark Shockwave Cleave!
            sound.play("sword")
            floating_texts.append(FloatingText(self.x, self.y - 28, "DARK CLEAVE!", PURPLE, 0.7))
            for deg in (-14, 14):
                ang = base_ang + math.radians(deg)
                projectiles.append(Projectile(
                    self.x + math.cos(ang) * 20, self.y + math.sin(ang) * 20,
                    math.cos(ang) * 300, math.sin(ang) * 300,
                    self.atk, "enemy", PURPLE, radius=7, life=1.7, style="fireball"
                ))
            area_effects.append(AreaEffect(
                self.x + fx * 22, self.y + fy * 22, 66, int(self.atk * 1.15), "enemy", PURPLE, duration=0.28, delay=0.32
            ))

    def _move_by(self, mx, my, arena_rect, obstacles=None):
        ax, ay, aw, ah = arena_rect
        nx = max(ax + self.radius, min(ax + aw - self.radius, self.x + mx))
        rx = pygame.Rect(int(nx - self.radius), int(self.y - self.radius), self.radius * 2, self.radius * 2)
        if not obstacles or not any(rx.colliderect(o) for o in obstacles):
            self.x = nx

        ny = max(ay + self.radius, min(ay + ah - self.radius, self.y + my))
        ry = pygame.Rect(int(self.x - self.radius), int(ny - self.radius), self.radius * 2, self.radius * 2)
        if not obstacles or not any(ry.colliderect(o) for o in obstacles):
            self.y = ny

    def _perform_attack(self, target, projectiles, sound, floating_texts):
        if self.is_ranged:
            fx, fy = self.facing
            is_mage = (self.kind == "magma_mage")
            projectiles.append(Projectile(
                self.x + fx * 18, self.y + fy * 18, fx * 280, fy * 280,
                self.atk, "enemy", ORANGE if is_mage else (235, 225, 195),
                radius=6 if is_mage else 5, life=1.8, style="fireball" if is_mage else "bone"
            ))
        else:
            target.take_damage(self.atk, sound, floating_texts)

    def draw(self, surface, time_sec):
        if self.alive:
            draw_enemy_figure(surface, self, time_sec)


class Boss(Enemy):
    """Unique Level Boss (Levels 1-5) with Phase 2 Enraged patterns under 50% HP."""

    def __init__(self, x, y, level):
        super().__init__(x, y, kind="boss", level=level)
        cfg = LEVEL_CONFIGS[level]
        self.is_boss = True
        self.name = cfg["boss_name"]
        self.max_hp = cfg["boss_hp"]
        self.hp = float(self.max_hp)
        self.atk = cfg["boss_atk"]
        self.radius = 40 if level < 5 else 46
        self.speed = 104 + level * 11
        self.detect_range = 1200
        self.attack_range = 82
        self.attack_cd_max = max(0.75, 1.22 - level * 0.08)
        self.special_cd = 1.35
        self.phase = 1
        self.armor = 2 + level * 2
        self.phase_shield_timer = 0.0
        self.coin_drop = 10 + level * 3

    def take_damage(self, amount, sound, floating_texts, particles, drops, is_crit=False):
        if not self.alive:
            return
        if self.phase_shield_timer > 0:
            floating_texts.append(FloatingText(self.x, self.y - self.radius - 12, "ENRAGING!", PURPLE, 0.45))
            return
        mult = 0.85 if self.phase == 2 else 1.0
        mitigated = max(4, int(round((amount - self.armor) * mult)))
        super().take_damage(mitigated, sound, floating_texts, particles, drops, is_crit=is_crit)

    def update(self, dt, players, projectiles, area_effects, arena_rect, sound, floating_texts, minions=None, obstacles=None):
        if not self.alive:
            return
        self.hurt_flash = max(0.0, self.hurt_flash - dt)
        self.attack_cd = max(0.0, self.attack_cd - dt)
        self.special_cd = max(0.0, self.special_cd - dt)
        self.taunt_timer = max(0.0, self.taunt_timer - dt)
        self.phase_shield_timer = max(0.0, self.phase_shield_timer - dt)
        if abs(self.kb_vx) > 1.0 or abs(self.kb_vy) > 1.0:
            self._move_by(self.kb_vx * dt, self.kb_vy * dt, arena_rect, obstacles)
            decay = max(0.0, 1.0 - 11.0 * dt)
            self.kb_vx *= decay
            self.kb_vy *= decay

        # Phase 2 transition below 50% HP (Proposal Section 9)
        if self.phase == 1 and self.hp <= self.max_hp * 0.5:
            self.phase = 2
            self.speed *= 1.26
            self.attack_cd_max *= 0.78
            self.phase_shield_timer = 0.55
            self.special_cd = 0.2
            sound.play("boss_roar")
            floating_texts.append(FloatingText(self.x, self.y - 62, "BOSS ENRAGED! PHASE 2!", RED, 1.8))

        target = self._select_target(players)
        if not target:
            return

        dx = target.x - self.x
        dy = target.y - self.y
        dist = math.hypot(dx, dy)
        if dist > 0.01:
            self.facing = (dx / dist, dy / dist)

        # Move toward target (stay slightly back when casting ranged specials)
        if dist > self.attack_range:
            self._move_by(self.facing[0] * self.speed * dt, self.facing[1] * self.speed * dt, arena_rect, obstacles)
        elif self.attack_cd <= 0:
            target.take_damage(self.atk, sound, floating_texts)
            self.attack_cd = self.attack_cd_max

        # Special attack patterns per boss & phase
        if self.special_cd <= 0:
            self._cast_special(players, target, projectiles, area_effects, sound, floating_texts, minions)
            self.special_cd = 1.85 if self.phase == 2 else 2.75

    def _cast_special(self, players, target, projectiles, area_effects, sound, floating_texts, minions):
        fx, fy = self.facing
        base_ang = math.atan2(fy, fx)

        if self.level == 1:
            # Stone Golem: Radial boulder burst + shockwave slam in Phase 2
            count = 8 if self.phase == 2 else 5
            for i in range(count):
                ang = base_ang + (math.tau * i / count)
                projectiles.append(Projectile(
                    self.x, self.y, math.cos(ang) * 230, math.sin(ang) * 230,
                    self.atk, "enemy", CYAN, radius=8, life=2.2
                ))
            if self.phase == 2:
                area_effects.append(AreaEffect(
                    self.x, self.y, 120, int(self.atk * 1.2), "enemy", CYAN, duration=0.35, delay=0.48
                ))

        elif self.level == 2:
            # Crypt Warden: Bone fan barrage + targeted soul ring
            spread = [-0.4, -0.2, 0.0, 0.2, 0.4] if self.phase == 2 else [-0.25, 0.0, 0.25]
            for off in spread:
                ang = base_ang + off
                projectiles.append(Projectile(
                    self.x, self.y, math.cos(ang) * 290, math.sin(ang) * 290,
                    self.atk, "enemy", GREEN, radius=7, life=2.0, style="bone"
                ))
            area_effects.append(AreaEffect(
                target.x, target.y, 75, int(self.atk * 1.15), "enemy", PURPLE, duration=0.30, delay=0.52
            ))

        elif self.level == 3:
            # Venom Spider Queen: Poison nova + occasional spider/goblin minion
            count = 10 if self.phase == 2 else 6
            for i in range(count):
                ang = base_ang + (math.tau * i / count)
                projectiles.append(Projectile(
                    self.x, self.y, math.cos(ang) * 250, math.sin(ang) * 250,
                    self.atk, "enemy", (152, 245, 76), radius=7, life=2.2
                ))
            if minions is not None and len([m for m in minions if m.alive]) < 3:
                minions.append(Enemy(self.x + random.randint(-70, 70), self.y + random.randint(-50, 50), "goblin", level=2))

        elif self.level == 4:
            # Abyssal Warlord: Flame ring + dual targeted eruptions
            count = 12 if self.phase == 2 else 8
            for i in range(count):
                ang = base_ang + (math.tau * i / count)
                projectiles.append(Projectile(
                    self.x, self.y, math.cos(ang) * 270, math.sin(ang) * 270,
                    self.atk, "enemy", ORANGE, radius=8, life=2.2, style="fireball"
                ))
            for p in players:
                if p.alive:
                    area_effects.append(AreaEffect(
                        p.x, p.y, 82, int(self.atk * 1.25), "enemy", RED, duration=0.35, delay=0.52
                    ))

        else:
            # Level 5 Final Boss: Shadow Dragon Overlord (breath cone + shadow meteor rain!)
            sound.play("boss_roar")
            spread = [-0.55, -0.35, -0.18, 0.0, 0.18, 0.35, 0.55] if self.phase == 2 else [-0.35, -0.17, 0.0, 0.17, 0.35]
            for off in spread:
                ang = base_ang + off
                projectiles.append(Projectile(
                    self.x, self.y, math.cos(ang) * 320, math.sin(ang) * 320,
                    self.atk, "enemy", PURPLE, radius=9, life=2.3, style="fireball"
                ))
            # Shadow meteors targeting players
            drops = 3 if self.phase == 2 else 2
            alive_ps = [p for p in players if p.alive]
            for i in range(drops):
                if alive_ps:
                    pt = alive_ps[i % len(alive_ps)]
                    ox = random.randint(-55, 55) if i >= len(alive_ps) else 0
                    oy = random.randint(-55, 55) if i >= len(alive_ps) else 0
                    area_effects.append(AreaEffect(
                        pt.x + ox, pt.y + oy, 90, int(self.atk * 1.3), "enemy", PURPLE, duration=0.36, delay=0.55
                    ))

    def draw(self, surface, time_sec):
        if self.alive:
            draw_boss_figure(surface, self, time_sec)
