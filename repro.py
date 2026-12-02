"""
Reproduces GHSA-less issue openai/openai-agents-python#6072, fixed by PR #6293
(released in v0.26.2, 2026-12-01).

Run this file from the ROOT of a checkout of openai/openai-agents-python (it
imports test-only helpers that ship with the SDK's own test suite, not the
published package):

    git clone https://github.com/openai/openai-agents-python.git
    cd openai-agents-python
    git checkout v0.26.1   # vulnerable
    cp /path/to/this/repro.py .
    uv sync
    uv run python repro.py     # -> RED

    git checkout v0.26.2   # fixed
    uv sync
    uv run python repro.py     # -> GREEN

Scenario: a human review loop that needs_approval on a tool. The approver
makes TWO sticky ("apply to every future call of this tool") decisions in a
row, in opposite directions, with explicit per-call decisions in between:

  1. approve(a) then reject(a, always_reject=True)   <- first sticky default: deny
     reject(b)                                        <- explicit, non-sticky
  2. approve(c, always_approve=True)                  <- second sticky default: allow

The explicit "Skip a" / "Skip b" rejections were each made before the SECOND
sticky default was set. On v0.26.1 (which had already fixed the simpler,
single-sticky-decision version of this bug in #6237), setting a second sticky
default still overwrote the per-call decisions made under the first one: a
and b both ran. v0.26.2 keeps them separate.
"""
import asyncio
import sys

from agents import Agent, RunConfig, Runner, RunState
from agents.decorators import tool
from agents.items import ToolCallOutputItem
from agents.testing import ScriptedModel, function_call
from tests.test_responses import get_text_message

executed: list[str] = []


@tool(needs_approval=True)
async def record(value: str) -> str:
    executed.append(value)
    return value


def call(value: str):
    return function_call("record", {"value": value}, call_id=value)


async def main() -> None:
    model = ScriptedModel(
        [[call("a"), call("b"), call("c")], [call("d")], [get_text_message("done")]]
    )
    agent = Agent(name="agent", tools=[record], model=model)
    config = RunConfig(tracing_disabled=True)

    paused = await Runner.run(agent, "start", run_config=config)
    a, b, c = paused.interruptions
    state = paused.to_state()

    # First sticky default: deny-by-default for this tool, set AFTER an
    # explicit approval of `a` that the reviewer then reverses.
    state.approve(a)
    state.reject(a, always_reject=True, rejection_message="Skip a")
    state.reject(b, rejection_message="Skip b")
    state = await RunState.from_json(agent, state.to_json())

    # Second sticky default, opposite direction: approve-by-default from
    # here on. `a` and `b` already have explicit decisions and should not
    # move.
    state.approve(c, always_approve=True)
    state = await RunState.from_json(agent, state.to_json())

    result = await Runner.run(agent, state, run_config=config)
    outputs = [item.output for item in result.new_items if isinstance(item, ToolCallOutputItem)]

    print("executed:", sorted(executed))
    print("outputs:", outputs)
    if "a" in executed or "b" in executed:
        print("RED: a and/or b ran despite being explicitly rejected before the later sticky default")
        sys.exit(1)
    print("GREEN: a and b stayed rejected; only c and d (decided under/after the live default) ran")


asyncio.run(main())
