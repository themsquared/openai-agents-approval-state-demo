"""
A minimal illustration of the data-model fix, decoupled from the SDK.

The bug in openai/openai-agents-python#6072 was never about async code or
race conditions. It was a data-model choice: approval state was kept as ONE
mutable "default" field per tool, and a per-call decision was a diff against
whatever the default happened to be at write time. Change the default twice
and the second change rewrites the diff, not just the default.

The fix (and the pattern below) is the same thing agent gateways use for
request-level authorization: never store "what the default is now", store
"what was explicitly decided about this ID", and resolve a new ID against the
CURRENT default only once. Once a call_id has a decision, that decision is
terminal and no later default change can move it.

This script does not call OpenAI or any model. It is a standalone demonstration
you can run with no dependencies beyond the standard library:

    python3 policy_gate.py
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class BrokenGate:
    """Mirrors the pre-fix shape: one mutable default, decisions as a diff."""

    default_allow: bool = False
    rejected_ids: set[str] = field(default_factory=set)
    approved_ids: set[str] = field(default_factory=set)

    def set_default(self, allow: bool) -> None:
        # The bug: changing the default silently clears the diff sets kept
        # against the PREVIOUS default, because the pre-fix code treated an
        # id's membership in "rejected" as only meaningful relative to
        # whatever default was live when it was recorded.
        self.default_allow = allow
        self.rejected_ids.clear()
        self.approved_ids.clear()

    def decide(self, call_id: str, allow: bool) -> None:
        (self.approved_ids if allow else self.rejected_ids).add(call_id)

    def is_allowed(self, call_id: str) -> bool:
        if call_id in self.rejected_ids:
            return False
        if call_id in self.approved_ids:
            return True
        return self.default_allow


@dataclass
class FixedGate:
    """Each call_id's decision, once made, is terminal. The default only
    resolves ids that have never been decided."""

    default_allow: bool = False
    decisions: dict[str, bool] = field(default_factory=dict)

    def set_default(self, allow: bool) -> None:
        self.default_allow = allow  # no clearing of `decisions`

    def decide(self, call_id: str, allow: bool) -> None:
        self.decisions[call_id] = allow

    def is_allowed(self, call_id: str) -> bool:
        return self.decisions.get(call_id, self.default_allow)


def run_scenario(gate) -> dict[str, bool]:
    gate.set_default(False)        # first sticky default: deny
    gate.decide("a", True)         # explicit approve ...
    gate.decide("a", False)        # ... reversed to an explicit reject
    gate.decide("b", False)        # explicit reject, never approved

    gate.set_default(True)         # second sticky default: approve (opposite direction)
    gate.decide("c", True)         # explicit approve under the new default

    return {cid: gate.is_allowed(cid) for cid in ("a", "b", "c", "d")}


if __name__ == "__main__":
    broken = run_scenario(BrokenGate())
    fixed = run_scenario(FixedGate())

    print("BrokenGate (pre-fix data model):", broken)
    print("FixedGate  (post-fix data model):", fixed)

    assert broken["a"] is True, "expected the broken model to lose a's rejection"
    assert broken["b"] is True, "expected the broken model to lose b's rejection"
    assert fixed == {"a": False, "b": False, "c": True, "d": True}, "fixed model should hold every explicit decision and only default unseen ids"
    print("\nOK: BrokenGate silently un-rejects a and b once the default flips; FixedGate does not.")
