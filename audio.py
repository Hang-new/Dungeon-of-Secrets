"""
audio.py
Pure-Python procedural sound effect and chiptune BGM synthesizer for Pygame.
Requires zero external audio files and zero extra packages beyond pygame.
"""

import io
import math
import os
import random
import struct
import wave
import pygame

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ASSETS_DIR = os.path.join(BASE_DIR, "assets")


SAMPLE_RATE = 22050


def _make_wav_bytes(samples):
    """Pack float samples (-1.0 to 1.0) into an in-memory 16-bit mono WAV."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        clipped = [max(-1.0, min(1.0, s)) for s in samples]
        ints = [int(s * 32767) for s in clipped]
        wf.writeframes(struct.pack("<" + "h" * len(ints), *ints))
    return buf.getvalue()


def _osc(wave_type, phase):
    """Basic retro waveform oscillator."""
    p = phase % 1.0
    if wave_type == "sine":
        return math.sin(2.0 * math.pi * p)
    if wave_type == "square":
        return 1.0 if p < 0.5 else -1.0
    if wave_type == "triangle":
        return 4.0 * p - 1.0 if p < 0.5 else 3.0 - 4.0 * p
    if wave_type == "saw":
        return 2.0 * p - 1.0
    if wave_type == "noise":
        return random.uniform(-1.0, 1.0)
    return 0.0


def _synth_sweep(duration, f_start, f_end, wave_type="square", volume=0.32, decay=2.0):
    """Synthesize a frequency sweep sound effect."""
    n = int(SAMPLE_RATE * duration)
    out = []
    phase = 0.0
    for i in range(n):
        t = i / max(1, n - 1)
        freq = f_start + (f_end - f_start) * t
        phase += freq / SAMPLE_RATE
        env = ((1.0 - t) ** decay) * volume
        out.append(_osc(wave_type, phase) * env)
    return out


def _synth_notes(notes, wave_type="square", volume=0.25):
    """Synthesize a sequence of (freq_hz, duration_sec) notes."""
    out = []
    for freq, dur in notes:
        n = int(SAMPLE_RATE * dur)
        phase = 0.0
        for i in range(n):
            t = i / max(1, n - 1)
            attack = min(1.0, t * 14.0)
            release = min(1.0, (1.0 - t) * 6.0)
            env = attack * release * volume
            if freq <= 0:
                out.append(0.0)
            else:
                phase += freq / SAMPLE_RATE
                out.append(_osc(wave_type, phase) * env)
    return out


def _mix(*tracks):
    """Mix multiple sample lists together."""
    max_len = max((len(tr) for tr in tracks), default=0)
    out = [0.0] * max_len
    for tr in tracks:
        for i, val in enumerate(tr):
            out[i] += val
    return out


def _build_dungeon_bgm():
    """Create a seamless looping mysterious chiptune dungeon track."""
    # A-minor pentatonic / dungeon motif (16 steps * 2 bars)
    step = 0.22
    melody = [
        (220.0, step), (261.6, step), (329.6, step), (293.7, step),
        (220.0, step), (0, step), (196.0, step), (220.0, step),
        (261.6, step), (329.6, step), (392.0, step), (329.6, step),
        (293.7, step), (261.6, step), (246.9, step), (220.0, step),
        (220.0, step), (293.7, step), (329.6, step), (392.0, step),
        (440.0, step), (392.0, step), (329.6, step), (293.7, step),
        (261.6, step), (246.9, step), (220.0, step), (196.0, step),
        (164.8, step), (196.0, step), (220.0, step), (0, step),
    ]
    bass = [
        (110.0, step * 2), (110.0, step * 2), (98.0, step * 2), (110.0, step * 2),
        (130.8, step * 2), (130.8, step * 2), (123.5, step * 2), (110.0, step * 2),
        (110.0, step * 2), (146.8, step * 2), (164.8, step * 2), (146.8, step * 2),
        (130.8, step * 2), (110.0, step * 2), (82.4, step * 2), (110.0, step * 2),
    ]
    lead_track = _synth_notes(melody, "triangle", 0.14)
    bass_track = _synth_notes(bass, "square", 0.06)
    return _mix(lead_track, bass_track)


def _build_boss_bgm():
    """Create a faster looping boss battle chiptune track."""
    step = 0.15
    melody = [
        (220.0, step), (220.0, step), (261.6, step), (220.0, step),
        (311.1, step), (293.7, step), (261.6, step), (246.9, step),
        (220.0, step), (220.0, step), (329.6, step), (311.1, step),
        (293.7, step), (261.6, step), (246.9, step), (196.0, step),
        (293.7, step), (293.7, step), (349.2, step), (329.6, step),
        (392.0, step), (349.2, step), (329.6, step), (293.7, step),
        (329.6, step), (311.1, step), (293.7, step), (261.6, step),
        (246.9, step), (220.0, step), (196.0, step), (164.8, step),
    ]
    bass = [
        (110.0, step), (110.0, step), (110.0, step), (130.8, step),
        (110.0, step), (110.0, step), (98.0, step), (110.0, step),
    ] * 4
    lead_track = _synth_notes(melody, "square", 0.12)
    bass_track = _synth_notes(bass, "saw", 0.07)
    return _mix(lead_track, bass_track)


class SoundManager:
    """Manages synthesized SFX and looping BGM with mute controls."""

    def __init__(self):
        self.enabled = False
        self.sfx_muted = False
        self.bgm_muted = False
        self.bgm_volume = 0.65
        self.sfx_volume = 0.75
        self.sounds = {}
        self.bgm_tracks = {}
        self.bgm_files = {}
        self.using_music_stream = False
        self.bgm_channel = None
        self.current_bgm = None

        try:
            if not pygame.mixer.get_init():
                pygame.mixer.init(frequency=44100, size=-16, channels=2, buffer=512)
            pygame.mixer.set_num_channels(16)
            self.bgm_channel = pygame.mixer.Channel(0)
            self.enabled = True
            self._generate_all()
            self._load_asset_audio()
            self.apply_volumes()
        except Exception:
            # Audio device unavailable; continue silently without crashing
            self.enabled = False

    def _register_sfx(self, name, samples):
        wav = _make_wav_bytes(samples)
        self.sounds[name] = pygame.mixer.Sound(io.BytesIO(wav))

    def _generate_all(self):
        # Combat sounds
        self._register_sfx("sword", _mix(
            _synth_sweep(0.14, 620, 180, "saw", 0.25, 1.8),
            _synth_sweep(0.11, 900, 300, "noise", 0.16, 2.5),
        ))
        self._register_sfx("magic", _mix(
            _synth_sweep(0.18, 520, 1180, "sine", 0.26, 1.5),
            _synth_sweep(0.18, 780, 1420, "triangle", 0.14, 1.8),
        ))
        self._register_sfx("arrow", _mix(
            _synth_sweep(0.10, 950, 320, "triangle", 0.24, 1.6),
            _synth_sweep(0.08, 1200, 600, "noise", 0.12, 2.2),
        ))
        self._register_sfx("bash", _mix(
            _synth_sweep(0.16, 220, 75, "square", 0.30, 1.6),
            _synth_sweep(0.14, 400, 120, "noise", 0.20, 2.2),
        ))
        self._register_sfx("shield", _synth_notes(
            [(392, 0.06), (523, 0.08), (659, 0.12)], "triangle", 0.28
        ))
        self._register_sfx("fireball", _mix(
            _synth_sweep(0.26, 360, 90, "saw", 0.28, 1.4),
            _synth_sweep(0.28, 500, 80, "noise", 0.26, 1.8),
        ))
        self._register_sfx("meteor", _mix(
            _synth_sweep(0.42, 260, 48, "saw", 0.34, 1.3),
            _synth_sweep(0.45, 420, 55, "noise", 0.34, 1.5),
        ))
        self._register_sfx("pierce", _synth_sweep(0.22, 1380, 460, "square", 0.25, 1.4))
        self._register_sfx("taunt", _synth_notes(
            [(196, 0.09), (146.8, 0.11), (220, 0.18)], "saw", 0.26
        ))
        self._register_sfx("hit_enemy", _mix(
            _synth_sweep(0.09, 320, 110, "square", 0.26, 2.0),
            _synth_sweep(0.07, 700, 250, "noise", 0.16, 2.5),
        ))
        self._register_sfx("hit_player", _synth_sweep(0.16, 180, 65, "saw", 0.32, 1.7))
        self._register_sfx("enemy_die", _synth_sweep(0.20, 420, 85, "square", 0.25, 1.6))

        # Rewards, items, puzzles, UI
        self._register_sfx("coin", _synth_notes(
            [(987.8, 0.06), (1318.5, 0.13)], "square", 0.22
        ))
        self._register_sfx("potion", _synth_notes(
            [(440, 0.06), (554.4, 0.06), (659.3, 0.08), (880, 0.12)], "sine", 0.26
        ))
        self._register_sfx("revive", _synth_notes(
            [(392, 0.08), (493.9, 0.08), (587.3, 0.08), (784, 0.22)], "triangle", 0.30
        ))
        self._register_sfx("buy", _synth_notes(
            [(587.3, 0.06), (880.0, 0.12)], "triangle", 0.25
        ))
        self._register_sfx("error", _synth_notes(
            [(180, 0.09), (140, 0.14)], "saw", 0.24
        ))
        self._register_sfx("switch", _synth_notes(
            [(523.3, 0.05), (698.5, 0.08)], "square", 0.20
        ))
        self._register_sfx("puzzle_clear", _synth_notes(
            [(523.3, 0.08), (659.3, 0.08), (784.0, 0.08), (1046.5, 0.22)], "square", 0.24
        ))
        self._register_sfx("trap", _synth_sweep(0.14, 720, 220, "noise", 0.26, 2.0))
        self._register_sfx("boss_roar", _mix(
            _synth_sweep(0.55, 150, 52, "saw", 0.34, 1.2),
            _synth_sweep(0.52, 240, 60, "noise", 0.26, 1.4),
        ))
        self._register_sfx("menu_move", _synth_sweep(0.05, 520, 660, "triangle", 0.18, 1.5))
        self._register_sfx("menu_select", _synth_notes(
            [(523.3, 0.05), (784.0, 0.09)], "triangle", 0.22
        ))
        self._register_sfx("victory", _synth_notes(
            [(523.3, 0.12), (659.3, 0.12), (784.0, 0.12), (1046.5, 0.18),
             (784.0, 0.10), (1046.5, 0.32)], "square", 0.25
        ))
        self._register_sfx("gameover", _synth_notes(
            [(392.0, 0.18), (349.2, 0.18), (329.6, 0.18), (261.6, 0.42)], "saw", 0.24
        ))
        self._register_sfx("dash", _mix(
            _synth_sweep(0.11, 640, 220, "triangle", 0.22, 1.8),
            _synth_sweep(0.09, 1400, 420, "noise", 0.14, 2.2),
        ))
        self._register_sfx("crit", _mix(
            _synth_notes([(880.0, 0.04), (1318.5, 0.08)], "square", 0.25),
            _synth_sweep(0.10, 900, 240, "noise", 0.16, 2.0),
        ))
        self._register_sfx("explode", _mix(
            _synth_sweep(0.38, 190, 36, "saw", 0.36, 1.2),
            _synth_sweep(0.42, 620, 50, "noise", 0.36, 1.4),
        ))
        self._register_sfx("synergy", _synth_notes(
            [(587.3, 0.05), (880.0, 0.06), (1174.7, 0.14)], "triangle", 0.28
        ))

        # Looping BGM tracks (fallback synthesized chiptunes)
        self.bgm_tracks["dungeon"] = pygame.mixer.Sound(io.BytesIO(_make_wav_bytes(_build_dungeon_bgm())))
        self.bgm_tracks["boss"] = pygame.mixer.Sound(io.BytesIO(_make_wav_bytes(_build_boss_bgm())))

    def _load_asset_audio(self):
        """Override combat/coin SFX and BGM with high-quality WAV/MP3 files from assets/ when present."""
        wav_Overrides = {
            "sword": "knight_atk.wav",
            "magic": "mage_atk.wav",
            "arrow": "archer_atk.wav",
            "bash": "tank_atk.wav",
            "coin": "coin.wav",
        }
        for key, fname in wav_Overrides.items():
            fpath = os.path.join(ASSETS_DIR, fname)
            if os.path.isfile(fpath):
                try:
                    self.sounds[key] = pygame.mixer.Sound(fpath)
                except Exception:
                    pass

        for track_key, fname in (("dungeon", "bgm.mp3"), ("boss", "boss_bgm.mp3")):
            fpath = os.path.join(ASSETS_DIR, fname)
            if os.path.isfile(fpath):
                self.bgm_files[track_key] = fpath

    def apply_volumes(self):
        if not self.enabled:
            return
        eff_bgm = 0.0 if self.bgm_muted else self.bgm_volume
        eff_sfx = 0.0 if self.sfx_muted else self.sfx_volume
        try:
            pygame.mixer.music.set_volume(eff_bgm)
        except Exception:
            pass
        for tr in self.bgm_tracks.values():
            try:
                tr.set_volume(eff_bgm)
            except Exception:
                pass
        for snd in self.sounds.values():
            try:
                snd.set_volume(eff_sfx * 0.75)
            except Exception:
                pass

    def set_bgm_volume(self, vol):
        self.bgm_volume = max(0.0, min(1.0, round(float(vol), 2)))
        self.apply_volumes()

    def set_sfx_volume(self, vol):
        self.sfx_volume = max(0.0, min(1.0, round(float(vol), 2)))
        self.apply_volumes()

    def play(self, name):
        """Play a sound effect once."""
        if not self.enabled or self.sfx_muted or self.sfx_volume <= 0:
            return
        snd = self.sounds.get(name)
        if snd:
            ch = pygame.mixer.find_channel(True)
            if ch and ch != self.bgm_channel:
                ch.play(snd)
            else:
                snd.play()

    def play_bgm(self, track_name):
        """Switch or start looping background music (prefers assets/*.mp3)."""
        if not self.enabled:
            return
        mp3_path = self.bgm_files.get(track_name)
        if mp3_path:
            if self.current_bgm == track_name and self.using_music_stream and pygame.mixer.music.get_busy():
                return
            self.current_bgm = track_name
            if self.bgm_channel:
                self.bgm_channel.stop()
            if self.bgm_muted:
                try:
                    pygame.mixer.music.stop()
                except Exception:
                    pass
                return
            try:
                pygame.mixer.music.load(mp3_path)
                pygame.mixer.music.set_volume(self.bgm_volume)
                pygame.mixer.music.play(-1)
                self.using_music_stream = True
                return
            except Exception:
                self.using_music_stream = False

        if self.bgm_channel is None:
            return
        if self.current_bgm == track_name and not self.using_music_stream and self.bgm_channel.get_busy():
            return
        self.current_bgm = track_name
        self.using_music_stream = False
        if self.bgm_muted:
            self.bgm_channel.stop()
            return
        snd = self.bgm_tracks.get(track_name)
        if snd:
            snd.set_volume(self.bgm_volume)
            self.bgm_channel.play(snd, loops=-1)

    def stop_bgm(self):
        if not self.enabled:
            return
        if self.bgm_channel:
            self.bgm_channel.stop()
        try:
            pygame.mixer.music.stop()
        except Exception:
            pass
        self.current_bgm = None
        self.using_music_stream = False

    def toggle_bgm(self):
        self.bgm_muted = not self.bgm_muted
        if not self.enabled:
            return
        if self.bgm_muted:
            if self.bgm_channel:
                self.bgm_channel.stop()
            try:
                pygame.mixer.music.pause()
            except Exception:
                pass
        else:
            prev = self.current_bgm or "dungeon"
            self.current_bgm = None
            self.play_bgm(prev)

    def toggle_sfx(self):
        self.sfx_muted = not self.sfx_muted
        self.apply_volumes()
