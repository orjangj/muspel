"""The scoring model: WSJF. An issue's priority comes from it."""

from collections.abc import Callable
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

FIBONACCI = (1, 2, 3, 5, 8, 13, 20)
OLD_SCORE_KEYS = ("complexity", "risk", "impact")  # the scoring before the model pool
OLD_SCORE_VALUES = ("confident", "uncertain")  # what `score` held then


def _one_decimal(value):
    """value rounded to one decimal, halves up: 0.15 is 0.2."""
    return float(value.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


@dataclass(frozen=True)
class Model:
    """name: the model's name in messages. inputs: each stored input's allowed values, in frontmatter order. formula:
    the priority from the stored input values, in that order, and time_criticality by name, which comes from the due
    date. tiebreak: the input whose higher value ranks first among equal priorities, or None."""

    name: str
    inputs: dict
    formula: Callable
    tiebreak: str | None

    def values(self, score):
        """The inputs as whole numbers, or None when any is missing or not a number."""
        values = [score.get(key) for key in self.inputs]
        return values if all(isinstance(v, int) and not isinstance(v, bool) for v in values) else None

    def priority(self, score, time_criticality=1):
        values = self.values(score)
        return None if values is None else self.formula(*values, time_criticality=time_criticality)

    def allowed_text(self, key):
        allowed = self.inputs[key]
        if allowed == tuple(range(allowed[0], allowed[-1] + 1)):
            return f"a whole number from {allowed[0]} to {allowed[-1]}"
        return "one of " + ", ".join(str(v) for v in allowed)

    def together_text(self):
        names = list(self.inputs)
        return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


DERIVED = "time_criticality"  # a WSJF input muspel works out from the due date; never stored
WSJF = Model(
    name="wsjf",
    inputs={"business_value": FIBONACCI, "risk_reduction": FIBONACCI, "job_size": FIBONACCI},
    formula=lambda business_value, risk_reduction, job_size, time_criticality: _one_decimal(
        Decimal(business_value + time_criticality + risk_reduction) / Decimal(job_size)
    ),
    tiebreak=DERIVED,
)
COST_OF_DELAY = Model(
    name="cost of delay",
    inputs={"business_value": FIBONACCI, "risk_reduction": FIBONACCI},
    formula=lambda business_value, risk_reduction, time_criticality: float(
        business_value + time_criticality + risk_reduction
    ),
    tiebreak=DERIVED,
)  # an epic's score: WSJF without the job size, which an epic does not have


def time_criticality(due, today):
    """WSJF time criticality from the days left to due: none or more than 90 gives 1, 30 to 90 gives 3, 7 to 29
    gives 5, fewer than 7 or overdue gives 8."""
    if due is None:
        return 1
    left = (due - today).days
    if left > 90:
        return 1
    if left >= 30:
        return 3
    if left >= 7:
        return 5
    return 8


DEFAULT_MODEL = WSJF  # the one scoring model; a second comes back only when a user asks for one
