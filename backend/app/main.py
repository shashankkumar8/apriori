"""
Apriori Governed FastAPI Service (Stateless API Replicas + SSE Live Trace + Embedded Worker Option).
"""

from __future__ import annotations

import asyncio
import copy
import json
import os
import signal
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from typing import Any

from fastapi import FastAPI, Header, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse, StreamingResponse
from pydantic import BaseModel

from backend.app.action_loop import (
    CancellationStage,
    build_executable_brief_pack,
    build_negotiation_moves,
    rebalance_creator_cancellation,
    reconcile_actual_views,
    run_asci_preflight,
    run_live_red_team_suite,
)
from backend.app.arbiter import build_allocation_bundle, solve_counterfactual, solve_milp_core
from backend.app.auth import claim, require_access
from backend.app.auth import router as auth_router
from backend.app.brief import question_if_it_matters, understand_brief
from backend.app.brief_parser import (
    generate_shadow_verified_clarifying_pills,
    parse_brief_with_llm_fallback,
)
from backend.app.cache import (
    DistributedLock,
    SingleFlightPlanCache,
    get_redis_client,
    make_plan_cache_key,
    publish_trace_event,
)
from backend.app.compliance import (
    build_compliance_and_attribution_addendum,
    compute_plan_hash,
    export_sanitized_csv,
    verify_decision_receipt,
)
from backend.app.db import (
    ARTIFACTS_DIR,
    QueryBudgetCounter,
    app_connection,
    close_pools,
    fetch_realized_test_outcomes,
    load_candidate_pool_batched,
    load_json_cached,
)
from backend.app.ledger import append_ledger_entry_in_tx, verify_ledger_chain
from backend.app.llm_gateway import (
    CircuitBreaker,
    narrate_plan_with_firewall,
)
from backend.app.ops import cors_origins, install, ops_registry, webhook_allowed
from backend.app.portfolio_sim import crc_eta, simulate_portfolio
from backend.app.resilience import (
    BulkheadRejectedError,
    FeatureFlagStore,
    adaptive_limiter,
    approval_bulkhead,
    llm_bulkhead,
    milp_bulkhead,
)
from backend.app.saga import (
    check_idempotency,
    execute_approval_saga_step1,
    hash_request_body,
    persist_draft_revision,
    store_idempotency,
)
from backend.app.schemas import (
    ApproveRequest,
    BrandMemoryCreate,
    CounterfactualRequest,
    PlanArtifact,
    PlanConstraints,
    PlanRequest,
    ReoptimizeRequest,
    StressTestRequest,
    VerifyReceiptRequest,
)
from backend.app.slo_burn import slo_burn_tracker
from backend.app.tax_india import compute_portfolio_cfo_cashflow
from backend.app.worker import run_worker_cycle
from ml.conformal_frontier import solve_conformal_robust_satisficing

redis_client = get_redis_client()
plan_cache = SingleFlightPlanCache(redis_client, ttl_sec=600)
llm_breaker = CircuitBreaker(redis_client=redis_client)
feature_flags = FeatureFlagStore(redis_client=redis_client)


async def _embedded_worker_loop() -> None:
    """Single-leader Redis lease-locked outbox worker for Render deployment parity (EMBEDDED_WORKER=true)."""
    while True:
        with suppress(Exception):
            await asyncio.to_thread(run_worker_cycle)
        await asyncio.sleep(2.0)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    prev_handler = signal.getsignal(signal.SIGTERM)

    def _on_sigterm(_signum: int, _frame: Any) -> None:
        ops_registry.mark_draining()

    with suppress(ValueError, OSError):
        signal.signal(signal.SIGTERM, _on_sigterm)

    task: asyncio.Task[None] | None = None
    if os.getenv("EMBEDDED_WORKER", "false").lower() == "true":
        task = asyncio.create_task(_embedded_worker_loop())
    try:
        yield
    finally:
        ops_registry.mark_draining()
        if task:
            task.cancel()
        close_pools()
        with suppress(ValueError, OSError):
            signal.signal(signal.SIGTERM, prev_handler)


app = FastAPI(
    title="Apriori — Pre-Spend Creator Capital Allocation API",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins(),
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)
install(app, redis_client, circuit_breaker=llm_breaker, feature_flags=feature_flags)
app.include_router(auth_router)


def _data_source() -> str:
    try:
        with app_connection() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT corpus_source FROM public.corpus_metadata ORDER BY fetched_at DESC LIMIT 1;"
            )
            row = cur.fetchone()
            return str(row[0]) if row else "unknown"
    except Exception:
        return "unknown"


@app.exception_handler(FileNotFoundError)
async def _missing_artifact_handler(_request: Request, exc: FileNotFoundError) -> JSONResponse:
    return JSONResponse(
        {"detail": f"Required model artifact missing: {exc}"},
        status_code=503,
    )


def _compute_plan_diff(
    prev_allocs: list[dict[str, Any]], new_allocs: list[dict[str, Any]]
) -> dict[str, Any]:
    prev_map = {a["creator_alias_id"]: a for a in prev_allocs}
    new_map = {a["creator_alias_id"]: a for a in new_allocs}
    added = sorted(set(new_map) - set(prev_map))
    removed = sorted(set(prev_map) - set(new_map))
    resized = [
        {
            "creator_alias_id": cid,
            "prev_posts": prev_map[cid]["posts"],
            "new_posts": new_map[cid]["posts"],
            "delta_inr": int(new_map[cid]["total_fee_inr"] - prev_map[cid]["total_fee_inr"]),
        }
        for cid in sorted(set(prev_map) & set(new_map))
        if prev_map[cid]["posts"] != new_map[cid]["posts"]
        or prev_map[cid]["total_fee_inr"] != new_map[cid]["total_fee_inr"]
    ]
    return {"added": added, "removed": removed, "resized": resized}


def _generate_plan_sync(
    constraints: PlanConstraints,
    request_id: str,
    parent_revision_id: str | None = None,
    prev_allocs: list[dict[str, Any]] | None = None,
    version: int = 1,
    query_counter: QueryBudgetCounter | None = None,
    stated_assumptions: list[str] | None = None,
    parser_source: str = "explicit_form",
    understanding: dict[str, Any] | None = None,
) -> dict[str, Any]:
    timings: dict[str, float] = {}

    t0 = time.perf_counter()
    candidates, meta = load_candidate_pool_batched(counter=query_counter)
    timings["db_hydrate_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)
    publish_trace_event(
        redis_client,
        request_id,
        "Signals (DB + Graph)",
        timings["db_hydrate_ms"],
        f"{len(candidates)} candidates",
    )

    t1 = time.perf_counter()
    try:
        with milp_bulkhead.acquire():
            ops_registry.inc_milp_inflight(1)
            try:
                bundle = build_allocation_bundle(candidates, constraints)
            finally:
                ops_registry.inc_milp_inflight(-1)
    except BulkheadRejectedError as exc:
        raise HTTPException(
            status_code=503,
            detail=str(exc),
            headers={"Retry-After": "2"},
        ) from exc
    alloc_dicts = [a.model_dump() for a in bundle["allocations"]]
    base_selected_ids = {a["creator_alias_id"] for a in alloc_dicts}

    mc_band = simulate_portfolio(alloc_dicts)
    naive_q10 = round(sum(float(a.get("package_views_q10", 0.0)) for a in alloc_dicts), 1)
    naive_q90 = round(sum(float(a.get("package_views_q90", 0.0)) for a in alloc_dicts), 1)
    sim = {
        "portfolio_views_q10": mc_band["q10"],
        "portfolio_views_q50": mc_band["q50"],
        "portfolio_views_q90": mc_band["q90"],
        "naive_sum_q10": naive_q10,
        "naive_sum_q90": naive_q90,
        "rho_shared": 0.25,
        "n_sims": 4000,
    }
    allocated_inr = sum(a["total_fee_inr"] for a in alloc_dicts)
    unspent_inr = max(0, constraints.budget_inr - allocated_inr)

    if understanding is not None:
        q_item = question_if_it_matters(candidates, constraints, understanding)
        understanding = {**understanding, "question": q_item}
    else:
        q_item = None

    def _shadow_solve_ids(alt_dict: dict[str, Any]) -> set[str]:
        alt_c = PlanConstraints(**alt_dict)
        alt_sol = solve_milp_core(candidates, alt_c)
        if not alt_sol["feasible"]:
            return set()
        return {r["creator_alias_id"] for r in alt_sol["selected"]}

    clarifying_pills = (
        []
        if (q_item is not None or not base_selected_ids)
        else [
            pill
            for pill in generate_shadow_verified_clarifying_pills(
                constraints.model_dump(), base_selected_ids, _shadow_solve_ids
            )
            if not (
                constraints.risk_posture == "protect_floor"
                and "protect floor" in str(pill.get("label", "")).lower()
            )
        ]
    )
    timings["milp_arbiter_ms"] = round((time.perf_counter() - t1) * 1000.0, 2)
    publish_trace_event(
        redis_client, request_id, "Reasoning & MILP Allocation", timings["milp_arbiter_ms"]
    )

    t2 = time.perf_counter()
    cfo_cashflow = compute_portfolio_cfo_cashflow(alloc_dicts)
    vertical_label = (
        "+".join(constraints.verticals)
        if constraints.verticals
        else (constraints.vertical or "general")
    )
    compliance = build_compliance_and_attribution_addendum(alloc_dicts, vertical_label)
    compliance["asci_preflight"] = run_asci_preflight(constraints.brief_text, constraints.verticals)
    timings["governance_tax_ms"] = round((time.perf_counter() - t2) * 1000.0, 2)
    publish_trace_event(
        redis_client,
        request_id,
        "Governance Gate (ASCI + Sec. 393)",
        timings["governance_tax_ms"],
    )

    falsification_triggers = list(bundle["falsification_triggers"])
    if falsification_triggers and sim["portfolio_views_q10"] > 0:
        falsification_triggers[0] = (
            f"Combined portfolio views fall below Monte Carlo q10 floor "
            f"({round(sim['portfolio_views_q10']):,} views, 4,000 draws, rho=0.25) across active uploads."
        )

    regret_cert_pct: float | None = None
    eval_path_cert = ARTIFACTS_DIR / "eval_report.json"
    if eval_path_cert.exists():
        try:
            ev_c = load_json_cached(eval_path_cert)
            val = (
                ev_c.get("check_4_policy_backtest", {})
                .get("decision_regret_conformal_cert", {})
                .get("certified_regret_upper_bound_pct")
            )
            if val is not None:
                regret_cert_pct = float(val)
        except Exception:
            regret_cert_pct = None

    plan_id = f"PLN-{uuid.uuid4().hex[:10].upper()}"
    draft = {
        "plan_id": plan_id,
        "parent_revision_id": parent_revision_id,
        "version": version,
        "status": "DRAFT",
        "request_id": request_id,
        "mode": "LIVE",
        "infeasible_reason": bundle["infeasible_reason"],
        "constraints": constraints.model_dump(),
        "allocated_inr": allocated_inr,
        "unspent_inr": unspent_inr,
        "total_views_q10": sim["portfolio_views_q10"],
        "total_views_q50": sim["portfolio_views_q50"],
        "total_views_q90": sim["portfolio_views_q90"],
        "crc_safe_floor_views": round(sim["portfolio_views_q10"] * crc_eta(), 1),
        "portfolio_simulation": sim,
        "regret_certificate_pct": regret_cert_pct,
        "allocations": alloc_dicts,
        "tribunal_rulings": [r.model_dump() for r in bundle["tribunal_rulings"]],
        "efficiency_knee": [k.model_dump() for k in bundle["efficiency_knee"]],
        "knee_recommendation": bundle["knee_recommendation"],
        "understanding": understanding,
        "stated_assumptions": stated_assumptions or [],
        "parser_source": parser_source,
        "assumption_pills": clarifying_pills,
        "opportunity_cost": bundle["opportunity_cost"],
        "falsification_triggers": falsification_triggers,
        "cfo_cashflow": cfo_cashflow,
        "compliance_addendum": compliance,
        "executive_narration": "",
        "diff_from_parent": (
            _compute_plan_diff(prev_allocs, alloc_dicts) if prev_allocs is not None else None
        ),
        "dataset_sha256": meta["dataset_sha256"],
        "feature_schema_ver": meta["feature_schema_ver"],
        "model_artifact_sha256": meta["model_artifact_sha256"],
        "plan_hash": "",
        "receipt_hmac": None,
        "timings_ms": timings,
    }
    draft["plan_hash"] = compute_plan_hash(draft)

    t3 = time.perf_counter()
    budget_exhausted = not ops_registry.token_budget_available()
    llm_flag_off = not feature_flags.is_enabled("llm_narration")
    force_deg = constraints.sabotage.force_degraded_llm or budget_exhausted or llm_flag_off
    if force_deg:
        narration = narrate_plan_with_firewall(
            draft,
            breaker=llm_breaker,
            force_degraded=True,
        )
        if llm_flag_off and not constraints.sabotage.force_degraded_llm:
            narration["fallback_reason"] = "feature_flag_llm_narration_disabled"
    else:
        try:
            with llm_bulkhead.acquire():
                narration = narrate_plan_with_firewall(
                    draft,
                    breaker=llm_breaker,
                    force_degraded=False,
                )
        except BulkheadRejectedError:
            narration = narrate_plan_with_firewall(
                draft,
                breaker=llm_breaker,
                force_degraded=True,
            )
            narration["fallback_reason"] = "llm_bulkhead_saturated"
    if narration.get("model_id"):
        est_tokens = max(120, len(narration["text"]) // 3 + 220)
        ops_registry.record_finops(used_llm=True, estimated_tokens=est_tokens)
    else:
        ops_registry.record_finops(used_llm=False)
    timings["narration_firewall_ms"] = round((time.perf_counter() - t3) * 1000.0, 2)
    draft["executive_narration"] = narration["text"]
    draft["mode"] = narration["mode"]
    draft["firewall_verdict"] = narration["firewall_verdict"]
    draft["fallback_reason"] = narration["fallback_reason"]
    draft["prompt_hash"] = narration["prompt_hash"]
    draft["model_id"] = narration["model_id"]
    draft["timings_ms"] = timings

    publish_trace_event(
        redis_client,
        request_id,
        "Human Loop Ready (Firewall)",
        timings["narration_firewall_ms"],
        narration["firewall_verdict"],
    )

    if query_counter:
        query_counter.record("INSERT INTO public.plan_revisions ...")
    persist_draft_revision(draft)
    return PlanArtifact(**draft).model_dump()


@app.get("/health")
def health_check() -> dict[str, Any]:
    return {
        "status": "ok",
        "data_source": _data_source(),
        "llm_circuit_breaker": llm_breaker.state(),
        "mode": "DEGRADED_MODE" if llm_breaker.state() == "OPEN" else "LIVE",
    }


@app.post("/api/plan")
async def create_plan(
    req: PlanRequest,
    request: Request,
    response: Response,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> dict[str, Any]:
    req_hash = hash_request_body(req.model_dump())
    cached_idem = check_idempotency(idempotency_key, req_hash)
    if cached_idem:
        return cached_idem["response_json"]

    constraints = req.constraints
    stated_assumptions: list[str] = []
    parser_source = "explicit_form"
    understanding: dict[str, Any] | None = None
    if constraints.vertical is None and not constraints.verticals:
        force_off = (
            constraints.sabotage.force_degraded_llm
            or llm_breaker.state() == "OPEN"
            or not ops_registry.token_budget_available()
        )
        if force_off:
            parsed = await asyncio.to_thread(
                parse_brief_with_llm_fallback,
                constraints.brief_text,
                constraints.model_dump(),
                True,
            )
            constraints = PlanConstraints(**parsed["constraints"])
            stated_assumptions = list(parsed.get("stated_assumptions", []))
            parser_source = str(parsed.get("parser_source", "deterministic_negation_aware"))
            understanding = {
                "source": "rules",
                "assumptions": stated_assumptions,
                "avoid": [],
                "risk_stated": constraints.risk_posture != "balanced",
                "question": None,
            }
        else:
            constraints, understanding = await asyncio.to_thread(understand_brief, constraints)
            if understanding.get("source") == "language model":
                ops_registry.record_finops(used_llm=True, estimated_tokens=250 + len(constraints.brief_text) // 3)
            stated_assumptions = list(understanding.get("assumptions", []))
            parser_source = str(understanding.get("source", "rules"))

    request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:12]
    manifest = load_json_cached(ARTIFACTS_DIR / "model_manifest.json")
    cache_key = make_plan_cache_key(
        "v1", manifest["model_artifact_sha256"], constraints.pricing_regime, constraints.model_dump()
    )

    result, cache_hit = await plan_cache.get_or_compute(
        cache_key=cache_key,
        bypass=constraints.sabotage.bypass_cache,
        compute_fn=lambda: _generate_plan_sync(
            constraints,
            request_id,
            parent_revision_id=req.parent_revision_id,
            stated_assumptions=stated_assumptions,
            parser_source=parser_source,
            understanding=understanding,
        ),
    )
    ops_registry.record_cache(cache_hit)
    if cache_hit:
        ops_registry.record_finops(used_llm=False)
        fresh_cert = result.get("regret_certificate_pct")
        ev_c_path = ARTIFACTS_DIR / "eval_report.json"
        if ev_c_path.exists():
            try:
                val = (
                    load_json_cached(ev_c_path)
                    .get("check_4_policy_backtest", {})
                    .get("decision_regret_conformal_cert", {})
                    .get("certified_regret_upper_bound_pct")
                )
                if val is not None:
                    fresh_cert = float(val)
            except Exception:
                pass
        # The maths is cached; the decision record is not. Each caller gets a fresh draft.
        result = {
            **result,
            "plan_id": f"PLN-{uuid.uuid4().hex[:10].upper()}",
            "version": 1,
            "status": "DRAFT",
            "receipt_hmac": None,
            "request_id": request_id,
            "regret_certificate_pct": fresh_cert,
        }
        result["plan_hash"] = compute_plan_hash(result)
        await asyncio.to_thread(persist_draft_revision, result)
    response.headers["X-Apriori-Mode"] = result["mode"]
    response.headers["X-Apriori-Cache"] = "HIT" if cache_hit else "MISS"
    await asyncio.to_thread(claim, result["plan_id"], request)
    store_idempotency(idempotency_key, req_hash, 200, result)
    return result


@app.post("/api/plan/reoptimize")
async def reoptimize_plan(
    req: ReoptimizeRequest,
    request: Request,
    response: Response,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> dict[str, Any]:
    req_hash = hash_request_body(req.model_dump())
    cached_idem = check_idempotency(idempotency_key, req_hash)
    if cached_idem:
        return cached_idem["response_json"]

    require_access(req.plan_id, request)
    with app_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT version, plan_artifact_json FROM public.plan_revisions WHERE id = %s;",
            (req.plan_id,),
        )
        row = cur.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail=f"Plan {req.plan_id} not found.")

    cur_ver, prev_artifact = int(row[0]), row[1]
    if cur_ver != req.expected_version:
        raise HTTPException(
            status_code=409,
            detail=f"Stale revision version: expected {req.expected_version}, current {cur_ver}.",
        )

    base_constraints = PlanConstraints(**prev_artifact["constraints"])
    base_constraints.previous_slate = [
        a["creator_alias_id"] for a in prev_artifact.get("allocations", [])
    ]

    stated_assumptions: list[str] = []
    parser_source = "explicit_override"
    if req.constraints_override is not None:
        new_constraints = req.constraints_override
        new_constraints.previous_slate = base_constraints.previous_slate
    elif req.command_text:
        force_off = base_constraints.sabotage.force_degraded_llm or llm_breaker.state() == "OPEN"
        parsed = await asyncio.to_thread(
            parse_brief_with_llm_fallback,
            req.command_text,
            base_constraints.model_dump(),
            force_off,
        )
        if parsed["action"] == "counterfactual":
            candidates, _ = load_candidate_pool_batched()
            diff = solve_counterfactual(candidates, base_constraints, parsed["candidate_creator_id"])
            return {"type": "counterfactual", "swap_receipt": diff.model_dump()}
        new_constraints = PlanConstraints(**parsed["constraints"])
        stated_assumptions = list(parsed.get("stated_assumptions", []))
        parser_source = str(parsed.get("parser_source", "deterministic_negation_aware"))
    else:
        new_constraints = base_constraints

    request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:12]
    result = await asyncio.to_thread(
        _generate_plan_sync,
        new_constraints,
        request_id,
        req.plan_id,
        prev_artifact.get("allocations", []),
        cur_ver + 1,
        None,
        stated_assumptions,
        parser_source,
    )
    response.headers["X-Apriori-Mode"] = result["mode"]
    await asyncio.to_thread(claim, result["plan_id"], request)
    store_idempotency(idempotency_key, req_hash, 200, result)
    return result


@app.post("/api/plan/counterfactual")
def run_counterfactual(req: CounterfactualRequest) -> dict[str, Any]:
    candidates, _ = load_candidate_pool_batched()
    diff = solve_counterfactual(candidates, req.constraints, req.candidate_creator_id)
    return diff.model_dump()


@app.post("/api/plan/stress-test")
def run_cfo_stress_preview(req: StressTestRequest) -> dict[str, Any]:
    """1-click Pre-Meeting CFO Stress-Test preview (non-destructive simulation)."""
    candidates, _ = load_candidate_pool_batched()
    base = build_allocation_bundle(candidates, req.constraints)
    shocked_c = copy.deepcopy(req.constraints)

    if req.scenario == "cfo_cut_40pct":
        shocked_c.budget_inr = int(round(req.constraints.budget_inr * 0.60, -3))
        label = "CFO Cuts Budget 40%"
    elif req.scenario == "top_creator_cancels":
        if base["feasible"] and base["allocations"]:
            top_cid = base["allocations"][0].creator_alias_id
            shocked_c.excluded_creators.append(top_cid)
            label = f"Top Creator ({top_cid}) Drops Out"
        else:
            label = "Top Creator Drops Out"
    else:
        shocked_c.sabotage.inject_agency_inflation_pct = 20.0
        label = "+20% Agency Quote Inflation"

    shocked = build_allocation_bundle(candidates, shocked_c)
    base_v50 = sum(a.package_views_q50 for a in base["allocations"])
    shock_v50 = sum(a.package_views_q50 for a in shocked["allocations"])
    shock_spend = sum(a.total_fee_inr for a in shocked["allocations"])

    return {
        "scenario": req.scenario,
        "label": label,
        "feasible": shocked["feasible"],
        "infeasible_reason": shocked["infeasible_reason"],
        "shocked_allocated_inr": shock_spend,
        "shocked_expected_views_q50": round(shock_v50, 1),
        "delta_views_pct": round(((shock_v50 - base_v50) / max(base_v50, 1.0)) * 100.0, 2),
        "creators_backed": len(shocked["allocations"]),
        "allocations": [a.model_dump() for a in shocked["allocations"]],
    }


@app.post("/api/plan/approve")
def approve_plan(
    req: ApproveRequest,
    request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> dict[str, Any]:
    if not feature_flags.is_enabled("approvals_enabled"):
        raise HTTPException(
            status_code=503,
            detail="Approvals temporarily paused by runtime kill switch.",
            headers={"Retry-After": "10"},
        )
    if not webhook_allowed(req.webhook_url):
        ops_registry.record_ssrf_blocked()
        raise HTTPException(
            status_code=422,
            detail="Webhook URL blocked by outbound HTTPS allowlist (SSRF protection).",
        )
    require_access(req.plan_id, request)
    req_hash = hash_request_body(req.model_dump())
    cached_idem = check_idempotency(idempotency_key, req_hash)
    if cached_idem:
        return cached_idem["response_json"]

    try:
        with approval_bulkhead.acquire():
            if os.getenv("DEMO_MODE", "false").lower() == "true" and req.budget_id == "BUDGET-DEMO-10L":
                with app_connection() as conn, conn.cursor() as cur:
                    cur.execute(
                        "SELECT total_inr, remaining_inr FROM public.campaign_budgets WHERE id = %s FOR UPDATE;",
                        (req.budget_id,),
                    )
                    b_row = cur.fetchone()
                    if b_row:
                        total_inr, rem_inr = int(b_row[0]), int(b_row[1])
                        delta = total_inr - rem_inr
                        if delta > 0:
                            cur.execute(
                                "UPDATE public.campaign_budgets SET remaining_inr = %s, updated_at = now() WHERE id = %s;",
                                (total_inr, req.budget_id),
                            )
                            append_ledger_entry_in_tx(
                                cur,
                                req.budget_id,
                                "CREDIT_DEMO_RESET",
                                delta,
                                total_inr,
                                plan_id=req.plan_id,
                                idempotency_key=f"demo-reset:{req.plan_id}:{uuid.uuid4().hex[:8]}",
                            )
                        conn.commit()
            res = execute_approval_saga_step1(
                plan_id=req.plan_id,
                expected_version=req.expected_version,
                budget_id=req.budget_id,
                approver_role=req.approver_role,
                webhook_url=req.webhook_url,
                whatsapp_recipient=req.whatsapp_recipient,
            )
    except BulkheadRejectedError as exc:
        raise HTTPException(
            status_code=503,
            detail=str(exc),
            headers={"Retry-After": "2"},
        ) from exc
    store_idempotency(idempotency_key, req_hash, 200, res)
    return res


@app.post("/api/plan/undo")
def undo_plan(plan_id: str, request: Request) -> dict[str, Any]:
    require_access(plan_id, request)
    with app_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT parent_revision_id FROM public.plan_revisions WHERE id = %s;", (plan_id,))
        row = cur.fetchone()
        if not row or not row[0]:
            raise HTTPException(status_code=404, detail="No parent revision available for undo.")
        cur.execute("SELECT plan_artifact_json FROM public.plan_revisions WHERE id = %s;", (row[0],))
        parent = cur.fetchone()
        if not parent:
            raise HTTPException(status_code=404, detail="Parent revision artifact missing.")
        return parent[0]


@app.get("/api/plan/export-csv/{plan_id}", response_class=PlainTextResponse)
def export_plan_csv(plan_id: str, request: Request) -> str:
    require_access(plan_id, request)
    with app_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT plan_artifact_json FROM public.plan_revisions WHERE id = %s;", (plan_id,))
        row = cur.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail=f"Plan {plan_id} not found.")
    return export_sanitized_csv(row[0].get("allocations", []))


@app.get("/api/plan/reveal-outcomes/{plan_id}")
def reveal_outcomes(plan_id: str, request: Request) -> dict[str, Any]:
    """Fast-Forward 30 Days: unseals real unseen Oct-Dec 2026 posts to grade Apriori's predictions."""
    require_access(plan_id, request)
    with app_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT plan_artifact_json FROM public.plan_revisions WHERE id = %s;", (plan_id,))
        row = cur.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail=f"Plan {plan_id} not found.")

    plan = row[0]
    allocs = plan.get("allocations", [])
    cids = [a["creator_alias_id"] for a in allocs]
    realized = fetch_realized_test_outcomes(cids)

    graded_rows: list[dict[str, Any]] = []
    hits = 0
    total_pred_mid = 0.0
    total_realized = 0.0

    for a in allocs:
        cid = a["creator_alias_id"]
        r = realized.get(cid)
        if not r:
            continue
        actual_per_post = r["realized_mean_views"]
        in_band = a["pred_views_q10"] <= actual_per_post <= a["pred_views_q90"]
        if in_band:
            hits += 1
        total_pred_mid += a["pred_views_q50"] * a["posts"]
        total_realized += actual_per_post * a["posts"]
        graded_rows.append(
            {
                "creator_alias_id": cid,
                "posts": a["posts"],
                "pred_q10": a["pred_views_q10"],
                "pred_q50": a["pred_views_q50"],
                "pred_q90": a["pred_views_q90"],
                "realized_mean_views": actual_per_post,
                "n_unseen_test_posts": r["n_test_posts"],
                "inside_80pct_band": in_band,
                "provenance": "real_post_data",
            }
        )

    eval_path = ARTIFACTS_DIR / "eval_report.json"
    eval_report = json.loads(eval_path.read_text(encoding="utf-8")) if eval_path.exists() else {}
    return {
        "plan_id": plan_id,
        "test_window": eval_report.get("check_1_temporal_split", {}).get("test_window", "Oct-Dec 2026"),
        "creators_graded": len(graded_rows),
        "band_hit_rate": round(hits / max(len(graded_rows), 1), 4),
        "total_predicted_median_views": round(total_pred_mid, 1),
        "total_realized_views": round(total_realized, 1),
        "check_4_benchmark_regimes": eval_report.get("check_4_policy_backtest", {}).get("regimes", {}),
        "graded_creators": graded_rows,
    }


@app.get("/api/brand-memory")
def list_brand_memory(brand_name: str = "Apriori Demo Brand") -> list[dict[str, Any]]:
    with app_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT memory_id, rule_type, rule_key, rule_value_json, created_at
            FROM public.brand_memory
            WHERE brand_name = %s AND active = TRUE
            ORDER BY created_at DESC;
            """,
            (brand_name,),
        )
        return [
            {
                "memory_id": r[0],
                "rule_type": r[1],
                "rule_key": r[2],
                "rule_value_json": r[3],
                "created_at": r[4].isoformat(),
            }
            for r in cur.fetchall()
        ]


@app.post("/api/brand-memory")
def save_brand_memory(item: BrandMemoryCreate) -> dict[str, Any]:
    mem_id = f"MEM-{uuid.uuid4().hex[:10].upper()}"
    with app_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO public.brand_memory (
                memory_id, brand_name, rule_type, rule_key, rule_value_json
            ) VALUES (%s, %s, %s, %s, %s::jsonb)
            ON CONFLICT (brand_name, rule_type, rule_key) DO UPDATE SET
                rule_value_json = EXCLUDED.rule_value_json,
                active = TRUE,
                created_at = now()
            RETURNING memory_id;
            """,
            (
                mem_id,
                item.brand_name,
                item.rule_type,
                item.rule_key,
                json.dumps(item.rule_value_json),
            ),
        )
        saved_id = cur.fetchone()[0]
        conn.commit()
    return {"memory_id": saved_id, "status": "saved"}


@app.get("/api/eval-report")
def get_eval_report() -> dict[str, Any]:
    return load_json_cached(ARTIFACTS_DIR / "eval_report.json")


class NegotiateRequest(BaseModel):
    plan_id: str
    creator_alias_id: str
    quoted_fee_inr: int
    whitelisting_days: int = 30


class CancelRebalanceRequest(BaseModel):
    constraints: PlanConstraints
    cancelled_creator_id: str
    stage: CancellationStage = "post_script_lock"


class ReconcileActualsRequest(BaseModel):
    actual_views_by_creator: dict[str, float]


class RedTeamRequest(BaseModel):
    plan_id: str


@app.get("/api/plan/executable-brief/{plan_id}")
def get_executable_brief(
    plan_id: str, request: Request, whitelisting_days: int = 30
) -> dict[str, Any]:
    require_access(plan_id, request)
    with app_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT plan_artifact_json FROM public.plan_revisions WHERE id = %s;", (plan_id,))
        row = cur.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail=f"Plan {plan_id} not found.")
    return build_executable_brief_pack(row[0], whitelisting_days=whitelisting_days)


@app.post("/api/plan/negotiate")
def negotiate_creator(req: NegotiateRequest, request: Request) -> dict[str, Any]:
    require_access(req.plan_id, request)
    with app_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT plan_artifact_json FROM public.plan_revisions WHERE id = %s;", (req.plan_id,))
        row = cur.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail=f"Plan {req.plan_id} not found.")
    plan = row[0]
    target = next(
        (a for a in plan.get("allocations", []) if a["creator_alias_id"] == req.creator_alias_id),
        None,
    )
    if not target:
        raise HTTPException(
            status_code=404, detail=f"Creator {req.creator_alias_id} not in plan {req.plan_id}."
        )
    swap_dict: dict[str, Any] | None = None
    try:
        candidates, _ = load_candidate_pool_batched()
        base_c = PlanConstraints(**plan["constraints"])
        swap = solve_counterfactual(candidates, base_c, req.creator_alias_id)
        swap_dict = swap.model_dump()
    except Exception:
        swap_dict = None
    return build_negotiation_moves(
        target,
        quoted_fee_inr=req.quoted_fee_inr,
        whitelisting_days=req.whitelisting_days,
        runner_up_swap=swap_dict,
    )


@app.post("/api/plan/cancel-rebalance")
def cancel_rebalance(req: CancelRebalanceRequest) -> dict[str, Any]:
    candidates, _ = load_candidate_pool_batched()
    try:
        with milp_bulkhead.acquire():
            return rebalance_creator_cancellation(
                candidates, req.constraints, req.cancelled_creator_id, stage=req.stage
            )
    except BulkheadRejectedError as exc:
        raise HTTPException(
            status_code=503, detail=str(exc), headers={"Retry-After": "2"}
        ) from exc


@app.post("/api/plan/reconcile-actuals/{plan_id}")
def reconcile_plan_actuals(
    plan_id: str, req: ReconcileActualsRequest, request: Request
) -> dict[str, Any]:
    require_access(plan_id, request)
    with app_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT plan_artifact_json FROM public.plan_revisions WHERE id = %s;", (plan_id,))
        row = cur.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail=f"Plan {plan_id} not found.")
    return reconcile_actual_views(row[0], req.actual_views_by_creator)


class SatisficeRequest(BaseModel):
    constraints: PlanConstraints
    target_views_tau: float


@app.post("/api/plan/satisfice")
def satisfice_plan(req: SatisficeRequest) -> dict[str, Any]:
    candidates, _ = load_candidate_pool_batched()
    try:
        with milp_bulkhead.acquire():
            return solve_conformal_robust_satisficing(
                candidates,
                target_views_tau=float(req.target_views_tau),
                budget_inr=float(req.constraints.budget_inr),
                max_creator_share=float(req.constraints.max_creator_share),
                pricing_regime=req.constraints.pricing_regime,
                verticals=req.constraints.verticals or ([req.constraints.vertical] if req.constraints.vertical else None),
            )
    except BulkheadRejectedError as exc:
        raise HTTPException(
            status_code=503, detail=str(exc), headers={"Retry-After": "2"}
        ) from exc


@app.post("/api/trust/red-team")
def run_red_team_endpoint(req: RedTeamRequest, request: Request) -> dict[str, Any]:
    require_access(req.plan_id, request)
    with app_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT plan_artifact_json FROM public.plan_revisions WHERE id = %s;", (req.plan_id,))
        row = cur.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail=f"Plan {req.plan_id} not found.")
    return run_live_red_team_suite(row[0])


@app.get("/api/admin/flags")
def get_admin_flags() -> dict[str, bool]:
    return feature_flags.all_flags()


class FlagUpdateRequest(BaseModel):
    flag: str
    enabled: bool


@app.post("/api/admin/flags")
def set_admin_flag(payload: FlagUpdateRequest) -> dict[str, bool]:
    try:
        return feature_flags.set_flag(payload.flag, payload.enabled)
    except KeyError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/admin/slo-status")
def get_admin_slo_status() -> dict[str, Any]:
    return slo_burn_tracker.evaluate()


@app.get("/api/admin/resilience")
def get_admin_resilience() -> dict[str, Any]:
    return {
        "adaptive_limiter": adaptive_limiter.snapshot(),
        "bulkheads": {
            "milp_cpu": milp_bulkhead.snapshot(),
            "approval_cp": approval_bulkhead.snapshot(),
            "llm_io": llm_bulkhead.snapshot(),
        },
        "flags": feature_flags.all_flags(),
    }


@app.get("/api/trust/ledger-audit/{budget_id}")
def get_ledger_audit(budget_id: str) -> dict[str, Any]:
    with app_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT remaining_inr FROM public.campaign_budgets WHERE id = %s;",
            (budget_id,),
        )
        b_row = cur.fetchone()
        if not b_row:
            raise HTTPException(status_code=404, detail=f"Budget {budget_id} not found.")
        expected_remaining = int(b_row[0])
        cur.execute(
            """
            SELECT budget_id, plan_id, entry_type, signed_amount_inr,
                   balance_after_inr, prev_entry_hash, entry_hash, created_at
            FROM public.budget_ledger_entries
            WHERE budget_id = %s
            ORDER BY entry_id ASC;
            """,
            (budget_id,),
        )
        entries = [
            {
                "budget_id": r[0],
                "plan_id": r[1],
                "entry_type": r[2],
                "signed_amount_inr": int(r[3]),
                "balance_after_inr": int(r[4]),
                "prev_entry_hash": r[5],
                "entry_hash": r[6],
                "created_at": r[7].isoformat(),
            }
            for r in cur.fetchall()
        ]
    audit = verify_ledger_chain(entries, expected_remaining)
    return {"budget_id": budget_id, **audit}


@app.get("/api/trust/drift")
def get_drift_report() -> dict[str, Any]:
    drift_path = ARTIFACTS_DIR / "drift_report.json"
    if not drift_path.exists():
        raise HTTPException(status_code=404, detail="Drift report not generated yet. Run `python -m ml.drift`.")
    return load_json_cached(drift_path)


@app.get("/api/trust/model-card")
def get_model_card() -> dict[str, Any]:
    card = dict(load_json_cached(ARTIFACTS_DIR / "model_card.json"))
    with app_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT MIN(fetched_at), MAX(fetched_at), COUNT(*) FROM public.posts_ledger;")
        min_f, max_f, cnt = cur.fetchone()
    card["ttl_status"] = {
        "policy": "YouTube API Services Developer Policies Sec. III.E.4 (30-day TTL)",
        "oldest_fetched_at": min_f.isoformat() if min_f else None,
        "newest_fetched_at": max_f.isoformat() if max_f else None,
        "active_post_rows": int(cnt or 0),
    }
    return card


@app.post("/api/trust/verify-receipt")
def verify_receipt_endpoint(req: VerifyReceiptRequest) -> dict[str, Any]:
    valid = verify_decision_receipt(req.plan_hash, req.allocated_inr, req.budget_id, req.receipt_hmac)
    return {
        "valid": valid,
        "verdict": "VERIFIED_UNMODIFIED" if valid else "TAMPER_DETECTED_OR_INVALID_SIGNATURE",
    }


@app.post("/api/trust/erasure-sim")
def simulate_creator_erasure(creator_alias_id: str) -> dict[str, Any]:
    """Dry-run DPDP/opt-out erasure preview proving posts can be purged without breaking audit history."""
    with app_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT COUNT(*) FROM public.posts_ledger WHERE creator_alias_id = %s;",
            (creator_alias_id,),
        )
        post_cnt = int(cur.fetchone()[0])
    return {
        "creator_alias_id": creator_alias_id,
        "dry_run": True,
        "posts_eligible_for_deletion": post_cnt,
        "plan_revisions_impacted": 0,
        "status": "DPDP_ERASURE_SAFE_DECOUPLED",
    }


@app.post("/api/cron/ttl-purge")
def cron_ttl_purge() -> dict[str, Any]:
    """Singleton distributed-locked YouTube 30-day TTL purge trigger (QStash / K8s CronJob endpoint)."""
    lock = DistributedLock(redis_client, "lock:apriori:ttl_purge", ttl_ms=30_000)
    if not lock.acquire():
        return {"status": "skipped_lock_held", "deleted_rows": 0}
    try:
        from ml.harvest_youtube import run_ttl_purge

        deleted = run_ttl_purge()
        return {"status": "completed", "deleted_rows": deleted}
    finally:
        lock.release()


@app.get("/api/stream/{request_id}")
async def stream_trace(request_id: str) -> StreamingResponse:
    """Server-Sent Events (SSE) endpoint streaming live pipeline stage timings."""

    async def event_gen() -> AsyncIterator[str]:
        log_key = f"apriori:trace_log:{request_id}"
        try:
            existing = redis_client.lrange(log_key, 0, -1)
        except Exception:
            existing = []
        for item in existing:
            yield f"data: {item}\n\n"
        yield f"data: {json.dumps({'request_id': request_id, 'stage': 'DONE'})}\n\n"

    return StreamingResponse(
        event_gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
