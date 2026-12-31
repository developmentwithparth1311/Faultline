"""Tests for Red Team vs. Blue Team autonomous duel orchestrator."""

import asyncio
from typing import Any

import pytest

from controller.discovery import discover_topology
from controller.duel import (
    DuelConflictError,
    DuelOrchestrator,
    deterministic_red_team_plan,
)
from controller.models import (
    ExperimentPlan,
    ExperimentReport,
    ExperimentResult,
    FixConfig,
    Scorecard,
)


def test_deterministic_red_team_escalation_progression() -> None:
    r1 = deterministic_red_team_plan(1, [], 10)
    assert r1.target == "payments"
    assert r1.type == "latency"

    r2 = deterministic_red_team_plan(2, ["payments"], 10)
    assert r2.target == "inventory"
    assert r2.type == "reset_peer"

    r3 = deterministic_red_team_plan(3, ["payments", "inventory"], 10)
    assert r3.type == "bandwidth"
    assert r3.target in {"payments", "inventory"}


def test_duel_two_round_autonomous_flow_and_409_lock() -> None:
    hardened: set[str] = set()
    events: list[dict[str, Any]] = []
    reverted = False

    async def _exec(plan: ExperimentPlan) -> ExperimentResult:
        # Simulate breach if target not hardened, clean pass if hardened
        impact = [] if plan.target in hardened else ["gateway", "orders"]
        return ExperimentResult(
            id=f"exp-{plan.target}-{plan.type}",
            plan=plan,
            observed_impact=impact,
            prediction_score=1.0,
            recovered=True,
            report=ExperimentReport(),
        )

    async def _apply_fix(fix: FixConfig) -> dict[str, Any]:
        hardened.add(fix.dependency)
        return {dep: {"timeout_ms": 800, "fallback": True} for dep in hardened}

    async def _get_hardened() -> list[str]:
        return sorted(hardened)

    async def _get_scorecard() -> Scorecard:
        return Scorecard(
            grade="A+" if len(hardened) == 2 else "B",
            avg_prediction_score=1.0,
            recovery_rate=1.0,
            total_experiments=4,
            hardened_dependencies=sorted(hardened),
        )

    async def _broadcast(ev: dict[str, Any]) -> None:
        events.append(ev)

    async def _war_room(_sev: str, _actor: str, _msg: str, _mttr: float | None) -> None:
        pass

    async def _revert_all() -> None:
        nonlocal reverted
        reverted = True

    orch = DuelOrchestrator(
        execute_experiment=_exec,
        apply_fix=_apply_fix,
        get_hardened=_get_hardened,
        get_scorecard=_get_scorecard,
        get_topology=discover_topology,
        broadcast=_broadcast,
        emit_war_room=_war_room,
        mark_resolved=lambda: 12.5,
        revert_all=_revert_all,
        is_attack_locked=lambda: False,
    )

    async def _run() -> None:
        started = await orch.start(rounds=2, round_duration_s=5)
        assert started.status == "running"

        # Starting a second duel while running must raise DuelConflictError (409)
        with pytest.raises(DuelConflictError):
            await orch.start(rounds=2, round_duration_s=5)

        assert orch._task is not None
        await orch._task

        final = orch.get_duel(started.duel_id)
        assert final is not None
        assert final.status == "completed"
        assert len(final.rounds) == 2
        assert final.red_breaches == 2
        assert final.patches_deployed == 2
        assert final.blue_resilience_score == 100
        assert final.scorecard is not None
        assert final.scorecard.grade == "A+"
        assert hardened == {"payments", "inventory"}
        assert any(e["event"] == "duel_complete" for e in events)

    asyncio.run(_run())


def test_duel_safe_abort_reverts_faults() -> None:
    reverted = False
    started_attack = asyncio.Event()

    async def _slow_exec(plan: ExperimentPlan) -> ExperimentResult:
        started_attack.set()
        await asyncio.sleep(5.0)
        return ExperimentResult(
            id="never",
            plan=plan,
            observed_impact=[],
            prediction_score=1.0,
            recovered=True,
            report=ExperimentReport(),
        )

    async def _revert_all() -> None:
        nonlocal reverted
        reverted = True

    orch = DuelOrchestrator(
        execute_experiment=_slow_exec,
        apply_fix=lambda _f: asyncio.sleep(0, result={}),
        get_hardened=lambda: asyncio.sleep(0, result=[]),
        get_scorecard=lambda: asyncio.sleep(
            0,
            result=Scorecard(
                grade="C",
                avg_prediction_score=0.0,
                recovery_rate=1.0,
                total_experiments=0,
            ),
        ),
        get_topology=discover_topology,
        broadcast=lambda _e: asyncio.sleep(0),
        emit_war_room=lambda _a, _b, _c, _d: asyncio.sleep(0),
        mark_resolved=lambda: None,
        revert_all=_revert_all,
        is_attack_locked=lambda: False,
    )

    async def _run() -> None:
        await orch.start(rounds=2, round_duration_s=5)
        await started_attack.wait()
        stopped = await orch.stop()
        assert stopped is not None
        assert stopped.status == "stopped"
        assert reverted is True
        assert orch.is_running is False

    asyncio.run(_run())
