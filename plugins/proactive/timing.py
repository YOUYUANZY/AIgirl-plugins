"""念起的时间策略，源版本与 MIT 许可见 NOTICE.md。只保留实际使用的计算，时间由调用方传入。"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from math import exp


DRIVES = (
    "attachment",  # 思念
    "joy",         # 开心
    "desire",      # 欲望
    "fatigue",     # 疲惫
    "curiosity",   # 好奇
    "sadness",     # 难过
    "reflection",  # 反思
)


def clamp(value: float) -> float:
    return max(0.0, min(1.0, float(value)))


@dataclass
class DesireState:
    attachment: float = 0.22
    joy: float = 0.35
    desire: float = 0.20
    fatigue: float = 0.10
    curiosity: float = 0.28
    sadness: float = 0.08
    reflection: float = 0.18
    updated_at: str = ""

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "DesireState":
        allowed = {key: data[key] for key in cls.__dataclass_fields__ if key in data}
        return cls(**allowed)


class DesireEngine:
    """Event- and time-driven state; no random growth counters."""

    RATES_PER_HOUR = {
        "attachment": 0.018,
        "joy": -0.006,
        "desire": 0.010,
        "fatigue": 0.012,
        "curiosity": 0.015,
        "sadness": -0.004,
        "reflection": 0.009,
    }

    USER_MESSAGE = {
        "attachment": -0.10, "joy": 0.12, "curiosity": -0.08,
        "sadness": -0.06, "fatigue": 0.02,
    }

    def __init__(self, state: DesireState | None = None):
        self.state = state or DesireState()

    def advance(self, now: datetime) -> DesireState:
        try:
            previous = datetime.fromisoformat(self.state.updated_at)
            if previous.tzinfo is None:
                previous = previous.replace(tzinfo=timezone.utc)
        except (TypeError, ValueError):
            previous = now
        hours = min(24.0, max(0.0, (now - previous).total_seconds() / 3600))
        for name, rate in self.RATES_PER_HOUR.items():
            setattr(self.state, name, clamp(getattr(self.state, name) + rate * hours))
        self.state.updated_at = max(previous, now).isoformat()
        return self.state

    def user_message(self):
        for name, delta in self.USER_MESSAGE.items():
            setattr(self.state, name, clamp(getattr(self.state, name) + delta))
        return self.state

    def thinking_strength(self) -> float:
        s = self.state
        activation = (
            0.24 * s.attachment + 0.16 * s.joy + 0.15 * s.desire
            + 0.18 * s.curiosity + 0.13 * s.sadness + 0.14 * s.reflection
        )
        return clamp(activation * (1.0 - 0.45 * s.fatigue))

    def satisfy(self) -> DesireState:
        """A successful proactive message releases pressure instead of resetting it."""
        s = self.state
        s.attachment = clamp(s.attachment * 0.58)
        s.desire = clamp(s.desire * 0.62)
        s.curiosity = clamp(s.curiosity * 0.55)
        s.sadness = clamp(s.sadness * 0.72)
        s.reflection = clamp(s.reflection * 0.66)
        s.joy = clamp(s.joy + 0.12)
        s.fatigue = clamp(s.fatigue + 0.08)
        return s

    def next_wake_minutes(self, minimum: int, maximum: int) -> int:
        strength = self.thinking_strength()
        curve = exp(-2.2 * strength)
        return int(max(minimum, min(maximum, minimum + (maximum - minimum) * curve)))
