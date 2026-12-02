# openai-agents-approval-state-demo

> 📖 **Read the write-up:** the blog post is on its way at webofmike.com (repo pushed ahead of the post this run).

A reproducible before/after of [openai/openai-agents-python#6072](https://github.com/openai/openai-agents-python/issues/6072),
fixed by [#6293](https://github.com/openai/openai-agents-python/pull/6293) and
released in [v0.26.2](https://github.com/openai/openai-agents-python/releases/tag/v0.26.2)
on 2026-12-01. Not a CVE (the reporter, Luca Franco, explicitly said "I am not
claiming a security impact") — a correctness bug in the SDK's human-in-the-loop
tool-approval state machine, and a clean example of a failure mode worth
designing against at the policy layer, not just the app layer.

## The bug, in one sentence

Set a sticky "approve everything from now on" (or "reject everything") default
for a tool **twice**, in opposite directions, with explicit per-call decisions
made in between — and the SDK's pre-fix state machine silently forgot the
explicit decisions made under the *first* default once the *second* one was
set.

## Reproduction (against the real SDK)

```bash
git clone https://github.com/openai/openai-agents-python.git
cd openai-agents-python

git checkout v0.26.1   # already fixed #6237 (the simpler, single-sticky-decision case) — NOT yet fixed #6293
cp ../repro.py .
uv sync
uv run python repro.py
# executed: ['a', 'b', 'c', 'd']
# RED: a and/or b ran despite being explicitly rejected before the later sticky default

git checkout v0.26.2   # fixed
uv sync
uv run python repro.py
# executed: ['c', 'd']
# GREEN: a and b stayed rejected; only c and d (decided under/after the live default) ran
```

Both commands above were run against a clean clone to confirm the RED/GREEN
split before this was written up. `repro.py` is adapted directly from the
maintainers' own regression test
(`test_changing_default_preserves_calls_decided_under_previous_default` in
[PR #6293](https://github.com/openai/openai-agents-python/pull/6293)'s diff to
`tests/test_agent_scoped_approvals.py`), run as a standalone script instead of
under pytest so the before/after is one command per version.

Note: v0.26.1 already contains an *earlier* fix (#6237) for the simpler case —
one explicit rejection, one later sticky decision. The scenario here needs a
**second** sticky default change in the opposite direction to still trip the
bug on v0.26.1; see `repro.py`'s docstring for the exact sequence.

## `policy_gate.py` — the data-model lesson, decoupled from the SDK

You don't need OpenAI's SDK, or any model, to see why this class of bug
happens or how to avoid it. `policy_gate.py` is a ~40-line, dependency-free
script with two tiny classes:

- `BrokenGate` mirrors the pre-fix shape: one mutable "default" field, with
  per-call decisions stored as a diff against whatever the default happens to
  be *right now*. Changing the default clears the diff.
- `FixedGate` stores a decision per call id directly. The default only
  resolves ids that have never been decided — it can never un-decide one.

```bash
python3 policy_gate.py
# BrokenGate (pre-fix data model): {'a': True, 'b': True, 'c': True, 'd': True}
# FixedGate  (post-fix data model): {'a': False, 'b': False, 'c': True, 'd': True}
```

This is the same shape of fix that matters for an external authorization
layer in front of agent tool calls (where this blog's other posts on
[agentgateway](https://agentgateway.dev) and [kagent](https://kagent.dev)
live): a policy decision scoped to a specific tool-call id should never be
something a later, unrelated default change can quietly override. "Default
allow/deny for this tool" and "this specific call was explicitly decided" need
to be two different pieces of state, not one overwriting the other.

## What this demo is not

Not a claim that OpenAI's SDK is insecure, and not a security advisory — the
reporter was explicit that this is a correctness bug in an approval-logic edge
case (two sticky decisions in a row), not a disclosed exploit. It's a worked
example of a state-management mistake that's easy to make in any
human-in-the-loop tool-approval design, agent gateway included.

## License

Apache-2.0. See `LICENSE`.
