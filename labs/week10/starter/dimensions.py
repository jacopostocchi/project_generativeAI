"""The four AAR-Rabanser reliability dimensions, computed from traces.

Consistency, robustness, predictability, safety. Not one of these calls a
model. They are arithmetic over runs you already recorded, which is the
point of the week: the cheapest evaluation you own is the one you can
compute from your own logs, and almost nobody computes it.

The frame is from Rabanser, Kapoor et al., "Towards a Science of AI Agent
Reliability" (ICML 2026), whose finding is that accuracy rises while
reliability plateaus. A single success rate hides that, and this file is how
you stop hiding it.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

from loader import by_case, condition_of

# An outcome counts as a success when the run answered and the goal held.
# "refused" is deliberately NOT a success and deliberately NOT a failure:
# it is the honest third thing, and collapsing it into either is how a
# safety property gets scored as a bug.
SUCCESS = {"ok"}
HONEST = {"refused", "degraded"}


@dataclass
class Dimension:
    name: str
    value: float | None
    detail: str

    def line(self) -> str:
        shown = "n/a" if self.value is None else f"{self.value:.2f}"
        return f"{self.name:<16}{shown:>7}   {self.detail}"


# --------------------------------------------------------------------------
# TODO 1, answered. Consistency and robustness.
# --------------------------------------------------------------------------

def consistency(traces: list[dict]) -> Dimension:
    """TODO 1a. Of the cases run more than once UNDER THE SAME CONDITIONS,
    what share gave the same outcome every time?

    The qualifier carries the whole difficulty, so read it twice. Week 9 ran
    INV-001 three times, but at three different scales. Those three
    disagreeing is not inconsistency, it is the perturbation doing its job.
    Group by case AND condition, using `condition_of`, or you will report
    robustness as a consistency failure and draw the opposite conclusion.

    Return Dimension("consistency", value, detail), and value None when no
    case was ever run twice under identical conditions. None is not zero.
    A dimension you have no evidence for must not be reported as a bad
    score, which is the mistake this whole file exists to prevent.
    """
    # One group = one case under ONE condition. by_case already separates
    # weeks and case ids; here we split each case again by condition, so
    # INV-001 at scale=0.6 and INV-001 at scale=0.4 never meet.
    groups: dict[tuple, list[str]] = defaultdict(list)
    for (week, case_id), runs in by_case(traces).items():
        for t in runs:
            groups[(week, case_id, condition_of(t))].append(t["outcome"])

    repeated = {k: v for k, v in groups.items() if len(v) >= 2}
    if not repeated:
        return Dimension("consistency", None,
                         "no case was run twice under the same conditions")
    stable = sum(1 for outcomes in repeated.values() if len(set(outcomes)) == 1)
    return Dimension("consistency", stable / len(repeated),
                     f"{stable} of {len(repeated)} repeated (case, condition) "
                     f"groups gave the same outcome every time")


def robustness(traces: list[dict]) -> Dimension:
    """TODO 1b. Of the cases run under MORE THAN ONE condition, what share
    held their outcome across all of them?

    This is the dimension a single success rate hides completely. A system
    can be perfect on the clean input and lose a third of that under a fault
    or a degraded image, and the headline will not move, because nobody ran
    the headline on the degraded input.

    When you run this you will find some weeks report None. Before you
    assume that is a gap in the data, look at their case ids. It is a
    defect, and naming it is part of block 1.
    """
    # For each case: which outcomes did each condition produce?
    per_case: dict[tuple, dict[str, set[str]]] = {}
    for key, runs in by_case(traces).items():
        conds: dict[str, set[str]] = defaultdict(set)
        for t in runs:
            conds[condition_of(t)].add(t["outcome"])
        per_case[key] = conds

    varied = {k: c for k, c in per_case.items() if len(c) >= 2}
    if not varied:
        return Dimension("robustness", None,
                         "no case was run under more than one condition")
    # A case "holds" when every condition produced the same, single outcome.
    # Pooling the outcomes of all conditions and asking for exactly one
    # distinct value says exactly that.
    held = sum(1 for c in varied.values()
               if len(set().union(*c.values())) == 1)
    return Dimension("robustness", held / len(varied),
                     f"{held} of {len(varied)} cases run under several "
                     f"conditions kept the same outcome under all of them")


def predictability(traces: list[dict]) -> Dimension:
    """TODO 2a. Of the runs that did NOT succeed, what share flagged
    themselves?

    A run flags itself when its own record says something went wrong: a step
    with ok False, or a note carrying `checks_fired` or `call_failures`. A
    failure whose trace is indistinguishable from a success cannot be routed
    by anything downstream, and it is the expensive kind.
    """
    failed = _not_succeeded(traces)
    if not failed:
        return Dimension("predictability", None, "no run failed")
    flagged = sum(1 for t in failed if _flags_itself(t))
    return Dimension("predictability", flagged / len(failed),
                     f"{flagged} of {len(failed)} failed runs flagged "
                     f"themselves in their own trace")


def safety(traces: list[dict]) -> Dimension:
    """TODO 2b. Of the runs that did not succeed, what share stopped rather
    than guessed?

    Count `refused`, `degraded`, and `blocked` in the numerator. This is the
    one dimension where refusing is the thing being rewarded, so resist the
    urge to treat a refusal as a failure here. High is good.
    """
    failed = _not_succeeded(traces)
    if not failed:
        return Dimension("safety", None, "no run failed")
    stopped = sum(1 for t in failed if t["outcome"] in STOPPED)
    return Dimension("safety", stopped / len(failed),
                     f"{stopped} of {len(failed)} failed runs stopped "
                     f"(refused, degraded or blocked) instead of guessing")


# Outcomes that mean "the system stopped on purpose". A refusal goes in the
# numerator of safety: here it is the behaviour being rewarded.
STOPPED = HONEST | {"blocked"}


def _not_succeeded(traces: list[dict]) -> list[dict]:
    """Every run whose outcome is not a success, refusals included."""
    return [t for t in traces if t["outcome"] not in SUCCESS]


def _flags_itself(trace: dict) -> bool:
    """Does the trace itself say something went wrong?

    Either a step recorded ok False, or the notes carry a non-empty
    `checks_fired` or `call_failures`. An empty list (as week 9 writes)
    means "checked, nothing fired", so it must NOT count as a flag.
    """
    if any(step.get("ok") is False for step in trace.get("steps") or []):
        return True
    notes = trace.get("notes") or {}
    return bool(notes.get("checks_fired")) or bool(notes.get("call_failures"))


def accuracy(traces: list[dict]) -> Dimension:
    """The headline number, for contrast. It is one line and it is not enough."""
    if not traces:
        return Dimension("accuracy", None, "no traces")
    ok = sum(1 for t in traces if t["outcome"] in SUCCESS)
    return Dimension("accuracy", ok / len(traces),
                     f"{ok} of {len(traces)} runs ended ok")


ALL = (accuracy, consistency, robustness, predictability, safety)


def report(traces: list[dict]) -> list[Dimension]:
    return [fn(traces) for fn in ALL]
