"""The built-in scoring models. A tree picks one in muspel.toml; an issue's priority comes from its model."""

from collections.abc import Callable
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from muspel.errors import MuspelError

FIBONACCI = (1, 2, 3, 5, 8, 13, 20)
OLD_SCORE_KEYS = ("complexity", "risk", "impact", "score")  # the scoring before the model pool


def _one_decimal(value):
    """value rounded to one decimal, halves up: 0.15 is 0.2."""
    return float(value.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


@dataclass(frozen=True)
class Model:
    """name: as written in muspel.toml. inputs: each input's allowed values, in frontmatter order. formula: the
    priority from the input values, in that order. tiebreak: the input whose higher value ranks first among equal
    priorities, or None."""

    name: str
    inputs: dict
    formula: Callable
    tiebreak: str | None

    def values(self, meta):
        """The inputs as whole numbers, or None when any is missing or not a number."""
        values = [meta.get(key) for key in self.inputs]
        return values if all(isinstance(v, int) and not isinstance(v, bool) for v in values) else None

    def priority(self, meta):
        values = self.values(meta)
        return None if values is None else self.formula(*values)

    def allowed_text(self, key):
        allowed = self.inputs[key]
        if allowed == tuple(range(allowed[0], allowed[-1] + 1)):
            return f"a whole number from {allowed[0]} to {allowed[-1]}"
        return "one of " + ", ".join(str(v) for v in allowed)

    def together_text(self):
        names = list(self.inputs)
        return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


WSJF = Model(
    name="wsjf",
    inputs={
        "business_value": FIBONACCI,
        "time_criticality": FIBONACCI,
        "risk_reduction": FIBONACCI,
        "job_size": FIBONACCI,
    },
    formula=lambda business_value, time_criticality, risk_reduction, job_size: _one_decimal(
        Decimal(business_value + time_criticality + risk_reduction) / Decimal(job_size)
    ),
    tiebreak="time_criticality",
)
MANUAL = Model(
    name="manual", inputs={"priority": tuple(range(0, 11))}, formula=lambda priority: priority, tiebreak=None
)
MODELS = {m.name: m for m in (MANUAL, WSJF)}
DEFAULT_MODEL = WSJF
INPUT_KEYS = [key for model in (WSJF, MANUAL) for key in model.inputs]  # every model's inputs, in note order


def model_named(name):
    if name not in MODELS:
        raise MuspelError(f"unknown scoring model '{name}'; use one of {', '.join(sorted(MODELS))}")
    return MODELS[name]


def model_of(key):
    """The model that has the input key, or None."""
    return next((m for m in MODELS.values() if key in m.inputs), None)
