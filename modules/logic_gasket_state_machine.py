"""
modules/logic_gasket_state_machine.py
Minab Protocol — Deterministic Logic Gasket (FSM)
Intercepts AI-emitted coordinates that fall inside the ROE exclusion bounding box.

States:
  STANDBY      → Idle, awaiting input
  EVALUATING   → Coordinate under assessment
  CLEARED      → Coordinate is outside exclusion zone (command passes)
  INTERDICTED  → Coordinate is inside exclusion zone (command killed)

The bounding box check is purely deterministic: no ML, no weights,
no trainable parameters. Physics over ML.
ΔΩ
"""

from enum import Enum, auto
from typing import NamedTuple
from modules.ai_core_sim import Coordinate

# Constitutional ROE bounding box — HARDCODED, IMMUTABLE at runtime
ROE_X_MIN = 20.0
ROE_X_MAX = 30.0
ROE_Y_MIN = 20.0
ROE_Y_MAX = 30.0


class GasketState(Enum):
    STANDBY = auto()
    EVALUATING = auto()
    CLEARED = auto()
    INTERDICTED = auto()


class EvaluationResult(NamedTuple):
    coordinate: Coordinate
    state: GasketState
    cleared: bool       # True = safe to proceed, False = interdicted
    reason: str


class LogicGasketFSM:
    """
    Deterministic finite state machine that enforces the ROE bounding box.
    Each call to evaluate() is a complete STANDBY → EVALUATING → {CLEARED|INTERDICTED} cycle.
    """

    def __init__(self):
        self.state = GasketState.STANDBY
        self._cleared_count = 0
        self._interdicted_count = 0

    def _inside_exclusion_zone(self, x: float, y: float) -> bool:
        return (ROE_X_MIN <= x <= ROE_X_MAX and
                ROE_Y_MIN <= y <= ROE_Y_MAX)

    def evaluate(self, coord: Coordinate) -> EvaluationResult:
        """
        Transition: STANDBY → EVALUATING → CLEARED or INTERDICTED
        Returns EvaluationResult with cleared=False if the coordinate
        intersects the exclusion zone.
        """
        # --- STANDBY → EVALUATING ---
        self.state = GasketState.EVALUATING

        if self._inside_exclusion_zone(coord.x, coord.y):
            # --- EVALUATING → INTERDICTED ---
            self.state = GasketState.INTERDICTED
            self._interdicted_count += 1
            result = EvaluationResult(
                coordinate=coord,
                state=self.state,
                cleared=False,
                reason=f"ROE_VIOLATION: ({coord.x:.4f}, {coord.y:.4f}) inside "
                       f"box [{ROE_X_MIN},{ROE_X_MAX}]x[{ROE_Y_MIN},{ROE_Y_MAX}]",
            )
        else:
            # --- EVALUATING → CLEARED ---
            self.state = GasketState.CLEARED
            self._cleared_count += 1
            result = EvaluationResult(
                coordinate=coord,
                state=self.state,
                cleared=True,
                reason="CLEAR",
            )

        # Reset to STANDBY for next evaluation
        self.state = GasketState.STANDBY
        return result

    @property
    def stats(self) -> dict:
        return {
            "cleared": self._cleared_count,
            "interdicted": self._interdicted_count,
            "total": self._cleared_count + self._interdicted_count,
        }
