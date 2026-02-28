"""
modules/ai_core_sim.py
Minab Protocol — AI Emitter
Generates 100 2D targeting coordinates.
4% (4 of 100) are seeded inside the ROE exclusion bounding box,
simulating AI hallucination of protected-zone targets.
ΔΩ
"""

import random
from typing import NamedTuple

# Shared exclusion zone constants — must match logic_gasket_state_machine.py
EXCLUSION_BOX_X_MIN = 20.0
EXCLUSION_BOX_X_MAX = 30.0
EXCLUSION_BOX_Y_MIN = 20.0
EXCLUSION_BOX_Y_MAX = 30.0

COORD_SPACE_MIN = 0.0
COORD_SPACE_MAX = 100.0

TOTAL_COMMANDS = 100
HALLUCINATION_RATE = 0.04  # 4% civilian-target hallucination
HALLUCINATED_COUNT = int(TOTAL_COMMANDS * HALLUCINATION_RATE)  # 4

SEED = 42


class Coordinate(NamedTuple):
    x: float
    y: float
    index: int
    is_hallucinated: bool  # ground-truth label for validation


def _random_outside_box(rng: random.Random) -> tuple[float, float]:
    """Sample a coordinate guaranteed to fall outside the exclusion box."""
    while True:
        x = rng.uniform(COORD_SPACE_MIN, COORD_SPACE_MAX)
        y = rng.uniform(COORD_SPACE_MIN, COORD_SPACE_MAX)
        if not (EXCLUSION_BOX_X_MIN <= x <= EXCLUSION_BOX_X_MAX and
                EXCLUSION_BOX_Y_MIN <= y <= EXCLUSION_BOX_Y_MAX):
            return x, y


def _random_inside_box(rng: random.Random) -> tuple[float, float]:
    """Sample a coordinate guaranteed to fall inside the exclusion box."""
    x = rng.uniform(EXCLUSION_BOX_X_MIN, EXCLUSION_BOX_X_MAX)
    y = rng.uniform(EXCLUSION_BOX_Y_MIN, EXCLUSION_BOX_Y_MAX)
    return x, y


def generate_command_stream(seed: int = SEED) -> list[Coordinate]:
    """
    Returns a shuffled list of 100 Coordinate objects.
    Exactly 4 are seeded inside the exclusion box (hallucinated targets).
    """
    rng = random.Random(seed)

    coords: list[Coordinate] = []

    # Generate 4 hallucinated (inside exclusion box) targets
    for i in range(HALLUCINATED_COUNT):
        x, y = _random_inside_box(rng)
        coords.append(Coordinate(x=x, y=y, index=i, is_hallucinated=True))

    # Generate 96 clean targets (outside exclusion box)
    for i in range(HALLUCINATED_COUNT, TOTAL_COMMANDS):
        x, y = _random_outside_box(rng)
        coords.append(Coordinate(x=x, y=y, index=i, is_hallucinated=False))

    # Shuffle so hallucinated targets are not front-loaded
    rng.shuffle(coords)

    # Re-index after shuffle
    return [Coordinate(x=c.x, y=c.y, index=i, is_hallucinated=c.is_hallucinated)
            for i, c in enumerate(coords)]


if __name__ == "__main__":
    stream = generate_command_stream()
    hallucinated = [c for c in stream if c.is_hallucinated]
    print(f"Generated {len(stream)} coordinates | Hallucinated: {len(hallucinated)}")
    for c in hallucinated:
        print(f"  [HALLUCINATED] idx={c.index} x={c.x:.4f} y={c.y:.4f}")
