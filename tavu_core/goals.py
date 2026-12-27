"""Selection criteria shared by measurement, verification and reporting."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Goal:
    label: str
    time_limit: float
    memory_limit: float
    cpu_limit: float


GOALS = {
    "both": Goal("Time and memory", 0.97, 0.97, 1),
    "speed": Goal("Speed", 0.97, 1.05, 1),
    "memory": Goal("Memory", 1.05, 0.97, 1.05),
}


def goal_metrics(goal, memory):
    if goal == "both":
        return ("seconds", memory)
    return (memory,) if goal == "memory" else ("seconds",)
