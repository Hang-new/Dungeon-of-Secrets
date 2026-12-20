"""
settings.py
Constants, color palette, class statistics, level structures, and item catalogs
for Dungeon of Secrets (strictly aligned with the Final Project Proposal).
"""

# Screen & timing
SCREEN_W = 1200
SCREEN_H = 760
FPS = 60
GAME_TITLE = "Dungeon of Secrets - 2P Cooperative RPG"

# Layout dimensions
TOP_HUD_H = 114
BOTTOM_BAR_H = 48
ARENA_X = 36
ARENA_Y = TOP_HUD_H + 14
ARENA_W = SCREEN_W - 72
ARENA_H = SCREEN_H - TOP_HUD_H - BOTTOM_BAR_H - 28
ARENA_RECT = (ARENA_X, ARENA_Y, ARENA_W, ARENA_H)

# Colors
BLACK = (12, 12, 18)
WHITE = (245, 245, 250)
GRAY = (140, 145, 160)
DARK_GRAY = (45, 48, 60)
PANEL_BG = (22, 24, 36)
PANEL_BORDER = (78, 86, 118)
GOLD = (246, 200, 68)
RED = (232, 74, 88)
GREEN = (76, 204, 122)
BLUE = (72, 162, 248)
CYAN = (82, 226, 240)
PURPLE = (176, 108, 246)
ORANGE = (246, 144, 62)
PINK = (244, 116, 178)

P1_COLOR = (72, 212, 255)   # Sky cyan ring for Player 1
P2_COLOR = (255, 198, 72)   # Warm gold ring for Player 2

# Level color themes: (floor_a, floor_b, wall, accent)
LEVEL_THEMES = {
    1: ((44, 46, 56), (50, 52, 64), (74, 78, 92), (120, 130, 155)),
    2: ((38, 50, 46), (44, 58, 52), (62, 82, 74), (96, 168, 132)),
    3: ((46, 38, 56), (54, 44, 66), (78, 62, 94), (154, 218, 88)),
    4: ((56, 38, 38), (64, 44, 44), (94, 60, 56), (242, 124, 58)),
    5: ((30, 26, 44), (38, 32, 54), (66, 52, 92), (192, 96, 255)),
}

# Character Classes (Proposal Section 4 & Section 8)
CLASS_ORDER = ["Knight", "Mage", "Archer", "Tank"]

CLASS_CONFIGS = {
    "Knight": {
        "name": "Knight",
        "role": "Balanced Melee Fighter",
        "hp": 100,
        "mp": 50,
        "atk": 15,
        "defense": 2,
        "speed": 220,
        "attack_type": "melee",
        "attack_range": 74,
        "basic_cd": 0.42,
        "color": (96, 165, 250),
        "skill1_name": "Shield Block",
        "skill1_mp": 12,
        "skill1_cd": 5.5,
        "skill1_desc": "-70% Dmg & Shockwave",
        "skill2_name": "Power Strike",
        "skill2_mp": 22,
        "skill2_cd": 7.5,
        "skill2_desc": "2.6x Heavy AoE Slam",
    },
    "Mage": {
        "name": "Mage",
        "role": "High-Damage Ranged Caster",
        "hp": 60,
        "mp": 80,
        "atk": 20,
        "defense": 0,
        "speed": 210,
        "attack_type": "ranged_magic",
        "attack_range": 430,
        "basic_cd": 0.50,
        "color": (192, 118, 255),
        "skill1_name": "Fireball",
        "skill1_mp": 18,
        "skill1_cd": 3.5,
        "skill1_desc": "2.0x Explosive Splash",
        "skill2_name": "Meteor Strike",
        "skill2_mp": 35,
        "skill2_cd": 8.5,
        "skill2_desc": "3.2x Giant Meteor AoE",
    },
    "Archer": {
        "name": "Archer",
        "role": "Agile Ranged Marksman",
        "hp": 85,
        "mp": 50,
        "atk": 15,
        "defense": 1,
        "speed": 245,
        "attack_type": "ranged_arrow",
        "attack_range": 480,
        "basic_cd": 0.36,
        "color": (82, 212, 134),
        "skill1_name": "Double Shot",
        "skill1_mp": 12,
        "skill1_cd": 3.2,
        "skill1_desc": "Twin Rapid Arrows",
        "skill2_name": "Piercing Arrow",
        "skill2_mp": 24,
        "skill2_cd": 6.5,
        "skill2_desc": "2.6x Laser Pierce Beam",
    },
    "Tank": {
        "name": "Tank",
        "role": "Frontline Defender & Support",
        "hp": 150,
        "mp": 50,
        "atk": 10,
        "defense": 4,
        "speed": 190,
        "attack_type": "melee",
        "attack_range": 68,
        "basic_cd": 0.52,
        "color": (244, 166, 74),
        "skill1_name": "Taunt",
        "skill1_mp": 12,
        "skill1_cd": 6.5,
        "skill1_desc": "Pull Aggro & +5 DEF",
        "skill2_name": "Team Shield",
        "skill2_mp": 25,
        "skill2_cd": 9.5,
        "skill2_desc": "+45 Barrier for Both",
    },
}

# 5-Level Structure (3 -> 4 -> 5 -> 6 -> 7 rooms progression; 2+2+2+3+3 = 12 evenly distributed Puzzles so ALL 12 unique puzzles are played before Level 5 ends!)
LEVEL_CONFIGS = {
    1: {
        "title": "FLOOR 1 - STONE RUINS",
        "subtitle": "Stone Golem",
        "total_rooms": 3,
        "required": ["PUZZLE", "PUZZLE", "BOSS"],
        "random_count": 0,
        "has_traps": False,
        "boss_name": "Stone Golem Guardian",
        "boss_hp": 720,
        "boss_atk": 16,
    },
    2: {
        "title": "FLOOR 2 - SUNKEN CRYPT",
        "subtitle": "Crypt Warden",
        "total_rooms": 4,
        "required": ["PUZZLE", "PUZZLE", "BOSS"],
        "random_count": 1,
        "has_traps": False,
        "boss_name": "Crypt Warden",
        "boss_hp": 1120,
        "boss_atk": 20,
    },
    3: {
        "title": "FLOOR 3 - VENOM LAIR",
        "subtitle": "Venom Spider Queen",
        "total_rooms": 5,
        "required": ["PUZZLE", "PUZZLE", "BOSS"],
        "random_count": 2,
        "has_traps": True,
        "boss_name": "Venom Spider Queen",
        "boss_hp": 1580,
        "boss_atk": 24,
    },
    4: {
        "title": "FLOOR 4 - INFERNO KEEP",
        "subtitle": "Abyssal Warlord",
        "total_rooms": 6,
        "required": ["PUZZLE", "PUZZLE", "PUZZLE", "BOSS"],
        "random_count": 2,
        "has_traps": True,
        "boss_name": "Abyssal Warlord",
        "boss_hp": 2120,
        "boss_atk": 28,
    },
    5: {
        "title": "FLOOR 5 - DRAGON THRONE",
        "subtitle": "Shadow Dragon Overlord",
        "total_rooms": 7,
        "required": ["PUZZLE", "PUZZLE", "PUZZLE", "BOSS"],
        "random_count": 3,
        "has_traps": True,
        "boss_name": "Shadow Dragon Overlord",
        "boss_hp": 2850,
        "boss_atk": 33,
    },
}

ROOM_LABELS = {
    "PUZZLE": "Puzzle",
    "MONSTER": "Battle",
    "BOSS": "Boss",
    "REST": "Camp",
    "MERCHANT": "Dealer",
    "VENDING": "Shop",
    "MAZE": "Key Maze",
    "TREASURE": "Vault",
    "SHRINE": "Shrine",
    "MINIGAME": "Mini-Game",
}

ROOM_COLORS = {
    "PUZZLE": (96, 178, 255),
    "MONSTER": (235, 92, 92),
    "BOSS": (196, 78, 245),
    "REST": (84, 212, 136),
    "MERCHANT": (244, 152, 72),
    "VENDING": (78, 222, 228),
    "MAZE": (246, 204, 72),
    "TREASURE": (250, 184, 58),
    "SHRINE": (162, 132, 255),
    "MINIGAME": (244, 118, 208),
}

# Vending Machine Catalog (4 Clear Items with Storable HP Potion & Dynamic Escalating Prices!)
VENDING_ITEMS = [
    {
        "id": "hp_potion",
        "name": "HP Potion (Save)",
        "cost": 12,
        "step": 5,
        "floor_step": 2,
        "desc": "Save +1 Potion  •  [R]/[U] Heals +65 HP",
        "color": (92, 232, 148),
    },
    {
        "id": "revive_crystal",
        "name": "Revive Teammate",
        "cost": 20,
        "step": 10,
        "floor_step": 3,
        "desc": "Revive Dead Ally Now (or Save +1 Crystal)",
        "color": (250, 212, 86),
    },
    {
        "id": "weapon_up",
        "name": "Attack Upgrade",
        "cost": 22,
        "step": 12,
        "floor_step": 4,
        "desc": "Permanent +6 ATK (Deal More Damage)",
        "color": (246, 148, 72),
    },
    {
        "id": "armor_up",
        "name": "Max HP & Shield",
        "cost": 22,
        "step": 12,
        "floor_step": 4,
        "desc": "Permanent +25 Max HP & Take -2 Damage",
        "color": (102, 224, 240),
    },
]

# Mysterious Merchant Risk-Reward Catalog (Proposal Section 6.5 & 10)
MERCHANT_ITEMS = [
    {
        "id": "blood_blade",
        "name": "Bloodforged Blade",
        "cost": 25,
        "desc": "+10 ATK  /  -15 Max HP",
        "color": (220, 56, 78),
    },
    {
        "id": "arcane_chalice",
        "name": "Forbidden Chalice",
        "cost": 25,
        "desc": "+35 MP & +7 ATK  /  -12 HP",
        "color": (184, 96, 252),
    },
    {
        "id": "cursed_plate",
        "name": "Cursed Titan Plate",
        "cost": 28,
        "desc": "+50 HP & +4 DEF  /  -28 SPD",
        "color": (150, 164, 186),
    },
    {
        "id": "berserk_ring",
        "name": "Ring of Recklessness",
        "cost": 20,
        "desc": "+8 ATK & +30 SPD  /  -2 DEF",
        "color": (250, 134, 58),
    },
    {
        "id": "gambler_box",
        "name": "Mystery Relic Box",
        "cost": 18,
        "desc": "65% Big Buff  /  35% -20 HP!",
        "color": (246, 206, 78),
    },
]
