"""Red Team vs. Blue Team autonomous multi-round chaos duel orchestrator."""

import asyncio
import json
import logging
import uuid
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from typing import Any

from controller.attacker import ALLOWED_ATTACK_TYPES, ALLOWED_TARGETS
from controller.llm import LLMClient
from controller.models import (
    AttackType,
    DuelRoundResult,
    DuelState,
    ExperimentPlan,
    ExperimentResult,
    FixConfig,
    Scorecard,
    Topology,
)

logger = logging.getLogger(__name__)

RED_TEAM_SYSTEM_PROMPT = (
    "You are a Red Team chaos adversary trying to break a Docker microservice app. "
    "Given the topology, already-hardened dependencies, and previous duel rounds, choose ONE "
    "attack that targets an unhardened dependency or escalates to a harder fault type. "
    "Respond with a single JSON object matching: "
    '{"type": "latency"|"jitter"|"reset_peer"|"bandwidth"|"kill"|"pause", '
    '"target": "payments"|"inventory", "hypothesis": "1-sentence attack thesis"}.'
)

ExecuteExperimentFn = Callable[[ExperimentPlan], Awaitable[ExperimentResult]]
ApplyFixFn = Callable[[FixConfig], Awaitable[dict[str, Any]]]
GetHardenedFn = Callable[[], Awaitable[list[str]]]
GetScorecardFn = Callable[[], Awaitable[Scorecard]]
GetTopologyFn = Callable[[], Topology]
BroadcastFn = Callable[[dict[str, Any]], Awaitable[None]]
WarRoomFn = Callable[[str, str, str, float | None], Awaitable[None]]
MarkResolvedFn = Callable[[], float | None]
RevertAllFn = Callable[[], Awaitable[None]]
IsAttackLockedFn = Callable[[], bool]


class DuelConflictError(RuntimeError):
    """Raised when starting a duel while another duel or attack is already running."""


def deterministic_red_team_plan(
    round_number: int,
    hardened: list[str],
    duration_s: int,
) -> ExperimentPlan:
    """Deterministic Red Team escalation ladder when LLM is unavailable or repeats."""
    hardened_set = set(hardened)

    if round_number == 1 and "payments" not in hardened_set:
        attack_type: AttackType = "latency"
        target = "payments"
        hypothesis = "Round 1: Inject 3000ms latency on payments to stall checkout."
    elif "inventory" not in hardened_set:
        attack_type = "reset_peer"
        target = "inventory"
        hypothesis = (
            "Round 2: Payments is hardened — adapting to hit inventory with TCP reset_peer faults."
        )
    elif "payments" not in hardened_set:
        attack_type = "reset_peer"
        target = "payments"
        hypothesis = "Adapting to hit unhardened payments with TCP reset_peer faults."
    else:
        attack_type = "bandwidth"
        target = "payments" if round_number % 2 == 1 else "inventory"
        hypothesis = (
            f"Escalation: Testing hardened {target} under 1 KB/s bandwidth starvation."
        )

    return ExperimentPlan(
        type=attack_type,
        target=target,
        duration_s=duration_s,
        hypothesis=hypothesis,
        predicted_impact=["orders", "gateway"],
        source="fallback",
    )


async def choose_red_team_plan(
    round_number: int,
    topology: Topology,
    hardened: list[str],
    previous_rounds: list[DuelRoundResult],
    duration_s: int,
    llm_client: LLMClient | None = None,
) -> ExperimentPlan:
    """Ask the Red Team LLM for an adaptive attack, falling back deterministically."""
    fallback = deterministic_red_team_plan(round_number, hardened, duration_s)
    client = llm_client or LLMClient()
    context = {
        "round": round_number,
        "hardened_dependencies": hardened,
        "previous_rounds": [
            {
                "round": r.round_number,
                "target": r.target,
                "type": r.attack_type,
                "red_breached": r.red_breached,
                "patch_verified": r.patch_verified,
            }
            for r in previous_rounds
        ],
        "nodes": [n.id for n in topology.nodes],
        "allowed_targets": sorted(ALLOWED_TARGETS),
        "allowed_types": sorted(ALLOWED_ATTACK_TYPES),
    }

    try:
        raw = await client.complete_json(
            system_prompt=RED_TEAM_SYSTEM_PROMPT,
            user_prompt=json.dumps(context),
        )
        attack_type = str(raw.get("type", "")).strip()
        target = str(raw.get("target", "")).strip()
        hypothesis = str(raw.get("hypothesis", "")).strip()

        if attack_type not in ALLOWED_ATTACK_TYPES or target not in ALLOWED_TARGETS or not hypothesis:
            raise ValueError("Invalid Red Team LLM output")

        # If an unhardened target exists, ensure Red Team adapts to it instead of repeating
        unhardened = [t for t in sorted(ALLOWED_TARGETS) if t not in set(hardened)]
        if unhardened and target in set(hardened):
            return fallback

        return ExperimentPlan(
            type=attack_type,  # type: ignore[arg-type]
            target=target,
            duration_s=duration_s,
            hypothesis=hypothesis,
            predicted_impact=["orders", "gateway"],
            source="llm",
        )
    except Exception as exc:
        logger.warning("Red Team planner using deterministic progression: %s", exc)
        return fallback


class DuelOrchestrator:
    """Manages autonomous Red Team vs. Blue Team duels with safe abort and cleanup."""

    def __init__(
        self,
        *,
        execute_experiment: ExecuteExperimentFn,
        apply_fix: ApplyFixFn,
        get_hardened: GetHardenedFn,
        get_scorecard: GetScorecardFn,
        get_topology: GetTopologyFn,
        broadcast: BroadcastFn,
        emit_war_room: WarRoomFn,
        mark_resolved: MarkResolvedFn,
        revert_all: RevertAllFn,
        is_attack_locked: IsAttackLockedFn,
    ) -> None:
        self._execute_experiment = execute_experiment
        self._apply_fix = apply_fix
        self._get_hardened = get_hardened
        self._get_scorecard = get_scorecard
        self._get_topology = get_topology
        self._broadcast = broadcast
        self._emit_war_room = emit_war_room
        self._mark_resolved = mark_resolved
        self._revert_all = revert_all
        self._is_attack_locked = is_attack_locked

        self._duels: dict[str, DuelState] = {}
        self._active_duel_id: str | None = None
        self._task: asyncio.Task[None] | None = None
        self._stop_requested = False

    @property
    def is_running(self) -> bool:
        return self._active_duel_id is not None

    def get_duel(self, duel_id: str) -> DuelState | None:
        return self._duels.get(duel_id)

    def _now_iso(self) -> str:
        return datetime.now(timezone.utc).isoformat()

    async def _publish_update(self, state: DuelState, event: str = "duel_update") -> None:
        self._duels[state.duel_id] = state
        await self._broadcast(
            {
                "event": event,
                "duel": state.model_dump(),
                "ts": self._now_iso(),
            }
        )

    async def start(self, rounds: int = 2, round_duration_s: int = 10) -> DuelState:
        """Start an asynchronous multi-round duel; raises DuelConflictError if busy."""
        if self.is_running or self._is_attack_locked():
            raise DuelConflictError("A duel or attack is already in progress")

        duel_id = str(uuid.uuid4())
        state = DuelState(
            duel_id=duel_id,
            status="running",
            total_rounds=rounds,
            current_round=0,
            phase="red_planning",
        )
        self._duels[duel_id] = state
        self._active_duel_id = duel_id
        self._stop_requested = False

        self._task = asyncio.create_task(
            self._run_duel(duel_id, rounds, round_duration_s),
            name=f"faultline-duel-{duel_id[:8]}",
        )
        return state

    async def stop(self) -> DuelState | None:
        """Request safe abort of the active duel and revert any active faults."""
        if self._active_duel_id is None:
            return None
        self._stop_requested = True
        duel_id = self._active_duel_id
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        await self._revert_all()
        state = self._duels.get(duel_id)
        if state is not None and state.status == "running":
            state = state.model_copy(
                update={
                    "status": "stopped",
                    "phase": "stopped",
                    "active_target": None,
                    "active_attack_type": None,
                }
            )
            await self._publish_update(state, event="duel_complete")
        self._active_duel_id = None
        return state

    async def _run_duel(self, duel_id: str, total_rounds: int, round_duration_s: int) -> None:
        state = self._duels[duel_id]
        try:
            await self._emit_war_room(
                "info",
                "Faultline-AI",
                f"Red vs. Blue Duel started ({total_rounds} rounds, {round_duration_s}s each).",
                None,
            )

            for round_num in range(1, total_rounds + 1):
                if self._stop_requested:
                    break

                # 1. Red Team Planning
                hardened = await self._get_hardened()
                state = state.model_copy(
                    update={
                        "current_round": round_num,
                        "phase": "red_planning",
                    }
                )
                await self._publish_update(state)

                plan = await choose_red_team_plan(
                    round_number=round_num,
                    topology=self._get_topology(),
                    hardened=hardened,
                    previous_rounds=state.rounds,
                    duration_s=round_duration_s,
                )

                # 2. Red Team Attack
                state = state.model_copy(
                    update={
                        "phase": "red_attacking",
                        "active_target": plan.target,
                        "active_attack_type": plan.type,
                    }
                )
                await self._publish_update(state)
                await self._emit_war_room(
                    "action",
                    "Red-Team",
                    f"Round {round_num}/{total_rounds}: Launching {plan.type} against {plan.target}. {plan.hypothesis}",
                    None,
                )

                attack_res = await self._execute_experiment(plan)
                red_breached = len(attack_res.observed_impact) > 0

                blue_patch: FixConfig | None = None
                after_impact: list[str] = []
                patch_verified = not red_breached
                verify_id: str | None = None

                # 3. Blue Team Countermeasure & Verification if breached
                if red_breached and not self._stop_requested:
                    state = state.model_copy(update={"phase": "blue_hardening"})
                    await self._publish_update(state)

                    fix = FixConfig(
                        dependency=plan.target,  # type: ignore[arg-type]
                        timeout_ms=800,
                        fallback=True,
                    )
                    blue_patch = fix
                    await self._apply_fix(fix)
                    await self._emit_war_room(
                        "action",
                        "Blue-Team",
                        f"Round {round_num}/{total_rounds}: Breached! Hardening {fix.dependency} (timeout={fix.timeout_ms}ms, fallback=true) and verifying...",
                        None,
                    )

                    # Quick 6s verification rerun
                    state = state.model_copy(update={"phase": "verifying"})
                    await self._publish_update(state)

                    verify_duration = min(6, round_duration_s)
                    verify_plan = plan.model_copy(
                        update={
                            "duration_s": verify_duration,
                            "predicted_impact": [],
                        }
                    )
                    verify_res = await self._execute_experiment(verify_plan)
                    verify_id = verify_res.id
                    after_impact = verify_res.observed_impact
                    patch_verified = len(after_impact) == 0 and verify_res.recovered

                    if patch_verified:
                        mttr_s = self._mark_resolved()
                        await self._emit_war_room(
                            "resolved",
                            "Blue-Team",
                            f"Round {round_num}/{total_rounds}: Patch verified! {fix.dependency} held under {plan.type} with 0 cascading failures.",
                            mttr_s,
                        )
                elif not red_breached:
                    await self._emit_war_room(
                        "resolved",
                        "Blue-Team",
                        f"Round {round_num}/{total_rounds}: Blue Team held! Existing resilience neutralized {plan.type} on {plan.target}.",
                        None,
                    )

                round_result = DuelRoundResult(
                    round_number=round_num,
                    attack_type=plan.type,
                    target=plan.target,
                    hypothesis=plan.hypothesis,
                    red_breached=red_breached,
                    before_impact=attack_res.observed_impact,
                    blue_patch=blue_patch,
                    after_impact=after_impact,
                    patch_verified=patch_verified,
                    winner="blue" if patch_verified else "red",
                    experiment_id=attack_res.id,
                    verify_experiment_id=verify_id,
                )

                new_rounds = [*state.rounds, round_result]
                breaches = sum(1 for r in new_rounds if r.red_breached)
                patches = sum(1 for r in new_rounds if r.blue_patch is not None)
                blue_wins = sum(1 for r in new_rounds if r.winner == "blue")
                blue_score = round((blue_wins / len(new_rounds)) * 100)

                state = state.model_copy(
                    update={
                        "rounds": new_rounds,
                        "red_breaches": breaches,
                        "patches_deployed": patches,
                        "blue_resilience_score": blue_score,
                        "active_target": None,
                        "active_attack_type": None,
                    }
                )
                await self._publish_update(state)

            final_scorecard = await self._get_scorecard()
            final_status = "stopped" if self._stop_requested else "completed"
            state = state.model_copy(
                update={
                    "status": final_status,
                    "phase": final_status,
                    "active_target": None,
                    "active_attack_type": None,
                    "scorecard": final_scorecard,
                }
            )
            await self._publish_update(state, event="duel_complete")
            await self._emit_war_room(
                "info",
                "Faultline-AI",
                (
                    f"Duel {final_status}: {state.red_breaches} breach(es) found, "
                    f"{state.patches_deployed} patch(es) deployed, "
                    f"Blue Resilience {state.blue_resilience_score}%, Grade {final_scorecard.grade}."
                ),
                None,
            )
        except asyncio.CancelledError:
            await self._revert_all()
            raise
        except Exception as exc:
            logger.exception("Duel %s failed: %s", duel_id, exc)
            await self._revert_all()
            state = state.model_copy(
                update={
                    "status": "error",
                    "phase": "stopped",
                    "active_target": None,
                    "active_attack_type": None,
                    "error": str(exc),
                }
            )
            await self._publish_update(state, event="duel_complete")
        finally:
            self._active_duel_id = None
            self._task = None
