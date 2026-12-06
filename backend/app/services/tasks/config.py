"""任务引擎配置（docs/21 §21.2.4）。"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from ...core.errors import priority_weights_invalid

WEIGHT_KEYS = ("bi", "ug", "dp", "rk")


@dataclass(frozen=True)
class TaskEngineConfig:
    draft_ttl_hours: int = 24
    priority_weights: dict[str, float] = field(
        default_factory=lambda: {"bi": 0.35, "ug": 0.25, "dp": 0.20, "rk": 0.20}
    )
    productivity_default: float = 1.0
    productivity_fallback: Literal["default", "strict"] = "default"
    epsilon: float = 1e-6
    dep_similarity_threshold: float = 0.60
    load_cap: int = 10
    subtask_max: int = 12
    duration_cap_days: float = 1000.0
    owner_weights: tuple[float, float, float] = (0.5, 0.3, 0.2)

    def __post_init__(self) -> None:
        weights = dict(self.priority_weights or {})
        missing = [key for key in WEIGHT_KEYS if key not in weights]
        if missing:
            raise priority_weights_invalid(
                f"优先级权重缺少字段：{'、'.join(missing)}", missing=missing
            )
        negative = [key for key, value in weights.items() if value < 0]
        if negative:
            raise priority_weights_invalid(
                f"优先级权重不能为负：{'、'.join(negative)}", negative=negative
            )
        total = sum(weights[key] for key in WEIGHT_KEYS)
        if abs(total - 1.0) > 1e-6:
            raise priority_weights_invalid(
                f"优先级权重之和必须为 1，当前为 {total:.6f}",
                sum=round(total, 6),
                weights={key: weights[key] for key in WEIGHT_KEYS},
            )
        if not 1 <= self.draft_ttl_hours <= 168:
            raise ValueError("DRAFT_TTL_HOURS 必须在 1—168 之间")
        if not 0.30 <= self.dep_similarity_threshold <= 0.95:
            raise ValueError("DEP_SIMILARITY_THRESHOLD 必须在 0.30—0.95 之间")
        if not 1 <= self.load_cap <= 50:
            raise ValueError("LOAD_CAP 必须在 1—50 之间")
        if not 1 <= self.subtask_max <= 30:
            raise ValueError("SUBTASK_MAX 必须在 1—30 之间")
        if not 0.1 <= self.productivity_default <= 10.0:
            raise ValueError("PRODUCTIVITY_DEFAULT 必须在 0.1—10.0 之间")
        if not 1.0 <= self.duration_cap_days <= 10000.0:
            raise ValueError("DURATION_CAP_DAYS 必须在 1—10000 之间")

    @classmethod
    def from_settings(cls, settings: Any) -> TaskEngineConfig:
        """从 `Settings` 读配置；`Settings` 尚无这些字段时用 §21.2.4 的默认值。"""

        def read(name: str, default: Any) -> Any:
            return getattr(settings, name.lower(), default)

        raw_weights = getattr(settings, "priority_weights", None)
        weights = None
        if isinstance(raw_weights, dict) and raw_weights:
            weights = {str(key): float(value) for key, value in raw_weights.items()}
        return cls(
            draft_ttl_hours=int(read("DRAFT_TTL_HOURS", 24)),
            priority_weights=weights
            or {"bi": 0.35, "ug": 0.25, "dp": 0.20, "rk": 0.20},
            productivity_default=float(read("PRODUCTIVITY_DEFAULT", 1.0)),
            productivity_fallback=read("PRODUCTIVITY_FALLBACK", "default"),
            epsilon=float(read("EPSILON", 1e-6)),
            dep_similarity_threshold=float(read("DEP_SIMILARITY_THRESHOLD", 0.60)),
            load_cap=int(read("LOAD_CAP", 10)),
            subtask_max=int(read("SUBTASK_MAX", 12)),
            duration_cap_days=float(read("DURATION_CAP_DAYS", 1000.0)),
        )


__all__ = ["TaskEngineConfig", "WEIGHT_KEYS"]
