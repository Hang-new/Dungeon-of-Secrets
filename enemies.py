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
    CONFIG = {1: ({'hp': 320, 'atk': 11, 'speed': 1.65, 'atk_cd': 1650, 'windup': 500, 'summon_cd': 18000, 'max_minions': 2}, 'Goblin Chieftain'), 2: ({'hp': 520, 'atk': 15, 'speed': 1.8, 'atk_cd': 1450, 'windup': 440, 'summon_cd': 16000, 'max_minions': 2}, 'Skeleton Captain'), 3: ({'hp': 760, 'atk': 19, 'speed': 1.9, 'atk_cd': 1300, 'windup': 400, 'summon_cd': 14000, 'max_minions': 3}, 'Toxic Slime King'), 4: ({'hp': 1080, 'atk': 24, 'speed': 2.0, 'atk_cd': 1200, 'windup': 380, 'summon_cd': 13000, 'max_minions': 3}, 'Inferno Warden'), 5: ({'hp': 1480, 'atk': 29, 'speed': 2.1, 'atk_cd': 1100, 'windup': 340, 'summon_cd': 12000, 'max_minions': 4}, 'Dungeon Shadow Lord')}
    def __init__(self, x, y, level):
        super().__init__(x,y,kind="boss",level=level)
        cfg,self.name=self.CONFIG[level]
        self.is_boss=True
        self.max_hp=cfg['hp']; self.hp=float(self.max_hp); self.atk=cfg['atk']
        self.radius=40 if level<5 else 46
        self.speed=cfg['speed']*60
        self.attack_cd_max=cfg['atk_cd']/1000
        self.attack_cd=self.attack_cd_max
        self.windup_duration=cfg['windup']/1000
        self.windup=0.; self.pattern=0; self.phase=1
        self.summon_cd=cfg['summon_cd']/1000; self.summon_timer=self.summon_cd
        self.max_minions=cfg['max_minions']; self.summoned=[]
        self.slam_target=None; self.slam_timer=0.; self.elapsed=0.; self.attack_anim=0.
        self.coin_drop=10+level*3

    def _shots(self, projectiles, aim, angles, speed, damage, color, radius=7):
        for deg in angles:
            a=aim+math.radians(deg)
            projectiles.append(Projectile(self.x,self.y,math.cos(a)*speed*60,math.sin(a)*speed*60,damage,"enemy",color,radius=radius,life=2.5))

    def update(self, dt, players, projectiles, area_effects, arena_rect, sound, floating_texts, minions=None, obstacles=None):
        if not self.alive: return
        self.elapsed+=dt; self.hurt_flash=max(0,self.hurt_flash-dt); self.taunt_timer=max(0,self.taunt_timer-dt)
        self.attack_anim=max(0,self.attack_anim-dt)
        self.phase=2 if self.hp<self.max_hp*.5 else 1
        target=self._select_target(players)
        if target is None: return
        dx,dy=target.x-self.x,target.y-self.y; dist=math.hypot(dx,dy); aim=math.atan2(dy,dx)
        self.facing=(math.cos(aim),math.sin(aim))
        if self.slam_target is not None:
            self.slam_timer-=dt
            if self.slam_timer<=0:
                lx,ly=self.slam_target; self._move_by(lx-self.x,ly-self.y,arena_rect,None)
                for player in players:
                    if player.alive and math.hypot(player.x-self.x,player.y-self.y)<=120:
                        player.take_damage(self.atk+4+self.level,sound,floating_texts)
                self._shots(projectiles,aim,range(0,360,45),4.2,max(5,int(self.atk*.65)),ORANGE)
                self.slam_target=None; self.attack_cd=self.attack_cd_max
            return
        radial=1 if dist>260 else (-.6 if dist<140 else 0)
        sign=.65 if int(self.elapsed/1.8)%2==0 else -.65
        fx,fy=self.facing; vx,vy=fx*radial-fy*sign,fy*radial+fx*sign
        norm=math.hypot(vx,vy) or 1; speed=self.speed*(1.22 if self.phase==2 else 1)
        self._move_by(vx/norm*speed*dt,vy/norm*speed*dt,arena_rect,obstacles)
        self.summon_timer-=dt; self.summoned=[e for e in self.summoned if e.alive]
        if minions is not None and self.summon_timer<=0 and len(self.summoned)<self.max_minions:
            ax,ay,aw,ah=arena_rect
            e=Enemy(random.randint(ax+100,ax+aw-100),random.randint(ay+100,ay+ah-100),random.choice(['goblin','skeleton']),level=self.level)
            e.max_hp=max(30,int(e.max_hp*.55)); e.hp=e.max_hp; e.atk=max(5,int(e.atk*.75))
            minions.append(e); self.summoned.append(e); self.summon_timer=self.summon_cd
        if self.windup>0:
            self.windup-=dt
            if self.windup>0: return
            self.windup=0; self.attack_cd=self.attack_cd_max; self.attack_anim=.18
            self.pattern=(self.pattern+1)%4
            if self.pattern==1: self._shots(projectiles,aim,(-30,-15,0,15,30),4.8+self.level*.3,self.atk,ORANGE)
            elif self.pattern==2:
                for player in players:
                    if player.alive: self._shots(projectiles,math.atan2(player.y-self.y,player.x-self.x),(0,),5.4+self.level*.35,self.atk,RED,8)
            elif self.pattern==3: self.slam_target=(target.x,target.y); self.slam_timer=.95
            else: self._shots(projectiles,aim,range(0,360,45),(4.4 if self.phase==2 else 3.8)+self.level*.25,max(5,int(self.atk*.7)),GOLD)
        else:
            self.attack_cd-=dt
            if self.attack_cd<=0: self.windup=self.windup_duration

    def draw(self,surface,time_sec):
        if not self.alive: return
        from sprites import draw_new_boss_sprite
        draw_new_boss_sprite(surface,self,time_sec)
