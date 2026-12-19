"""Notification sounds, synthesised at first run (no bundled audio assets needed)."""

from __future__ import annotations

import logging
import math
import struct
import wave
from pathlib import Path

from focus_exe.core.settings import SOUND_CHOICES
from focus_exe.paths import cache_dir

log = logging.getLogger(__name__)

RATE = 44100
_VERSION = 2  # bump to regenerate cached files after changing a recipe

SOUND_LABELS = {"chime": "Chime", "bell": "Bell", "digital": "Digital", "soft": "Soft"}


def _envelope(t: float, attack: float, decay: float) -> float:
    if t < attack:
        return t / attack
    return math.exp(-(t - attack) / decay)


def _tone(freqs: list[tuple[float, float]], duration: float, attack: float, decay: float, start: float = 0.0):
    """Yield (sample_index_offset, samples) for a note made of (frequency, amplitude) partials."""
    count = int(duration * RATE)
    out = []
    for i in range(count):
        t = i / RATE
        env = _envelope(t, attack, decay)
        out.append(env * sum(a * math.sin(2 * math.pi * f * t) for f, a in freqs))
    return int(start * RATE), out


def _render(name: str) -> list[float]:
    notes = []
    if name == "chime":
        notes.append(_tone([(1318.5, 0.6), (2637.0, 0.15)], 0.9, 0.005, 0.25, 0.0))
        notes.append(_tone([(987.8, 0.6), (1975.5, 0.15)], 1.3, 0.005, 0.35, 0.18))
    elif name == "bell":
        notes.append(_tone([(660, 0.55), (660 * 2.76, 0.2), (660 * 5.4, 0.08), (660 * 0.5, 0.15)], 2.2, 0.003, 0.6))
    elif name == "digital":
        for k in range(3):
            notes.append(_tone([(1760, 0.45), (3520, 0.08)], 0.09, 0.002, 0.5, k * 0.16))
    else:  # soft
        notes.append(_tone([(523.25, 0.5), (1046.5, 0.08)], 1.6, 0.12, 0.45, 0.0))
        notes.append(_tone([(659.25, 0.35)], 1.4, 0.12, 0.45, 0.25))
    total = max(off + len(s) for off, s in notes)
    mix = [0.0] * total
    for off, samples in notes:
        for i, v in enumerate(samples):
            mix[off + i] += v
    peak = max(abs(v) for v in mix) or 1.0
    fade = int(0.02 * RATE)
    for i in range(fade):  # avoid a click at the end
        mix[-1 - i] *= i / fade
    return [v / peak * 0.85 for v in mix]


def sound_file(name: str) -> Path:
    if name not in SOUND_CHOICES:
        name = SOUND_CHOICES[0]
    path = cache_dir() / f"sound-{name}-v{_VERSION}.wav"
    if not path.exists():
        samples = _render(name)
        tmp = path.with_suffix(".tmp")
        with wave.open(str(tmp), "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(RATE)
            wav.writeframes(b"".join(struct.pack("<h", int(v * 32767)) for v in samples))
        tmp.replace(path)
    return path


class SoundPlayer:
    """Plays the configured sound. Degrades to a no-op if QtMultimedia is unavailable."""

    def __init__(self) -> None:
        self.enabled = True
        self.volume = 0.7
        self.name = "chime"
        self._effects: dict[str, object] = {}
        try:
            from PySide6.QtMultimedia import QSoundEffect  # noqa: F401

            self._available = True
        except ImportError as exc:  # pragma: no cover - depends on the Qt build
            log.warning("QtMultimedia unavailable, sounds disabled: %s", exc)
            self._available = False

    @property
    def available(self) -> bool:
        return self._available

    def _effect(self, name: str):
        from PySide6.QtCore import QUrl
        from PySide6.QtMultimedia import QSoundEffect

        effect = self._effects.get(name)
        if effect is None:
            effect = QSoundEffect()
            effect.setSource(QUrl.fromLocalFile(str(sound_file(name))))
            self._effects[name] = effect
        return effect

    def play(self, name: str | None = None, *, force: bool = False) -> None:
        if not self._available or not (self.enabled or force):
            return
        try:
            effect = self._effect(name or self.name)
            effect.setVolume(max(0.0, min(1.0, self.volume)))
            effect.play()
        except Exception as exc:
            log.warning("Could not play sound: %s", exc)
