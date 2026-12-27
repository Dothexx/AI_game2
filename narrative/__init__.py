"""``narrative``: 离散状态驱动的 storylet 叙事与可学习路由。"""

from .world import Storylet, StateError, check, apply_effects, validate_transition

__all__ = ["Storylet", "StateError", "check", "apply_effects", "validate_transition"]
