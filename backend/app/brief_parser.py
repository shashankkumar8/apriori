"""
Apriori AI-Native Structured Brief Parser & Shadow-MILP Clarifying Question Engine.

Fixes two critical UX defects:
  1. Negation & multi-topic blindness:
     - "We don't want viral stuff" MUST map to protect_floor (NOT chase_upside).
     - "Launching a sunscreen for college students" MUST include BOTH skincare_beauty AND college_lifestyle.
  2. Real "Ask Only If The Plan Would Change" logic:
     - Parses unstructured manager briefs into structured constraints + explicit stated_assumptions
       (via Gemini JSON mode when available, or negation-aware deterministic parser offline).
     - Runs a live shadow MILP flipping each candidate ambiguity; emits a clarifying question /
       assumption pill ONLY when the alternative interpretation actually changes the optimal creator roster.
"""

from __future__ import annotations

import copy
import json
import os
import re
from collections.abc import Callable
from typing import Any

CREATOR_ID_RE = re.compile(r"\b(CR-\d{3,})\b", re.IGNORECASE)
BUDGET_LAKH_RE = re.compile(
    r"(?:₹|rs\.?|inr)?\s*(\d+(?:\.\d+)?)\s*(?:lakh|lakhs|l\b)", re.IGNORECASE
)
BUDGET_RAW_RE = re.compile(
    r"(?:budget|cut|set|to|cap|limit|have|spend)[^\d]{0,16}(?:₹|rs\.?|inr)?\s*([\d,]{5,})",
    re.IGNORECASE,
)
CAP_PCT_RE = re.compile(r"(?:cap|max|limit)[^\d]{0,24}(\d{1,2})\s*%", re.IGNORECASE)

NEGATION_PREFIX = r"(?:no|not|don'?t|do\s+not|avoid|never|without|skip|less)(?:\s+\w+){0,3}\s+"

VERTICAL_KEYWORDS: dict[str, tuple[str, ...]] = {
    "skincare_beauty": ("sunscreen", "spf", "skincare", "serum", "beauty", "acne", "dermat", "moisturizer"),
    "college_lifestyle": ("college", "hostel", "campus", "student", "students", "dorm", "university"),
    "tech_gadgets": ("laptop", "coding", "earbuds", "tech", "smartphone", "gadget", "developer"),
    "fitness_nutrition": ("protein", "whey", "gym", "fitness", "creatine", "workout", "nutrition"),
    "food_beverages": ("snack", "snacks", "coffee", "food", "recipe", "beverage", "drink"),
}


def _has_negated_term(text_lower: str, terms: tuple[str, ...]) -> bool:
    joined = "|".join(re.escape(t) for t in terms)
    return bool(re.search(rf"\b{NEGATION_PREFIX}(?:{joined})\b", text_lower))


def _has_positive_term(text_lower: str, terms: tuple[str, ...]) -> bool:
    for term in terms:
        if re.search(rf"\b{re.escape(term)}\b", text_lower) and not _has_negated_term(text_lower, (term,)):
            return True
    return False


def parse_brief_deterministic_negation_aware(
    brief_text: str,
    current_dict: dict[str, Any],
) -> dict[str, Any]:
    """
    Negation-aware, multi-vertical deterministic parser.
    Works 100% offline in DEGRADED_MODE and serves as a safety validator for LLM brief extraction.
    """
    text = (brief_text or "").strip()
    low = text.lower()
    out = copy.deepcopy(current_dict)
    assumptions: list[str] = []

    cf_m = CREATOR_ID_RE.search(text)
    if ("why not" in low or "what if" in low) and cf_m:
        return {
            "action": "counterfactual",
            "candidate_creator_id": cf_m.group(1).upper(),
            "constraints": out,
            "stated_assumptions": [],
            "parser_source": "deterministic_router",
        }

    lakh_m = BUDGET_LAKH_RE.search(text)
    raw_m = BUDGET_RAW_RE.search(text)
    if lakh_m:
        out["budget_inr"] = round(float(lakh_m.group(1)) * 100_000)
    elif raw_m:
        digits = raw_m.group(1).replace(",", "")
        if digits.isdigit():
            out["budget_inr"] = int(digits)

    cap_m = CAP_PCT_RE.search(text)
    if cap_m:
        pct = int(cap_m.group(1))
        if 5 <= pct <= 100:
            out["max_creator_share"] = round(pct / 100.0, 2)

    matched_verticals: list[str] = []
    for vert, kws in VERTICAL_KEYWORDS.items():
        if _has_positive_term(low, kws):
            matched_verticals.append(vert)

    if matched_verticals:
        out["verticals"] = matched_verticals
        out["vertical"] = matched_verticals[0] if len(matched_verticals) == 1 else None
        if len(matched_verticals) > 1:
            assumptions.append(
                f"Multi-vertical brief detected ({', '.join(matched_verticals)}): pooling eligible creators across all matched categories."
            )
    else:
        out.setdefault("verticals", [out["vertical"]] if out.get("vertical") else [])

    viral_terms = ("viral", "aggressive", "high risk", "gamble", "boom or bust")
    floor_terms = ("predictable", "safe", "conservative", "cfo", "steady", "protect floor", "reliable", "floor")
    if _has_negated_term(low, viral_terms) or _has_positive_term(low, floor_terms):
        out["risk_posture"] = "protect_floor"
        if _has_negated_term(low, viral_terms):
            assumptions.append("Negation detected ('avoid viral/high-risk'): shifted risk posture to Protect Floor.")
    elif _has_positive_term(low, viral_terms) or _has_positive_term(low, ("chase upside", "max reach")):
        out["risk_posture"] = "chase_upside"
    elif "balanced" in low:
        out["risk_posture"] = "balanced"
    else:
        assumptions.append("No explicit risk tolerance stated: defaulting to Balanced posture (65% median / 35% floor).")

    if _has_positive_term(low, ("shorts only", "short-form", "reels", "shorts")) and not _has_negated_term(low, ("shorts", "short-form")):
        out["target_format"] = "short"
    elif _has_positive_term(low, ("long-form", "tutorials", "deep dive", "long videos")) and not _has_negated_term(low, ("long-form", "tutorials")):
        out["target_format"] = "long"

    if any(kw in low for kw in ("rising", "emerging", "mid-tier", "undiscovered", "up and coming")):
        out["reserve_rising_slot"] = True
        assumptions.append("Reserved at least 1 allocation slot for a rising mid-tier creator with accelerating momentum.")

    cids = [c.upper() for c in CREATOR_ID_RE.findall(text)]
    if cids:
        if any(w in low for w in ("exclude", "drop", "remove", "no ", "skip")):
            excl = set(out.get("excluded_creators", []))
            pins = set(out.get("pinned_creators", []))
            for cid in cids:
                excl.add(cid)
                pins.discard(cid)
            out["excluded_creators"] = sorted(excl)
            out["pinned_creators"] = sorted(pins)
        elif any(w in low for w in ("pin", "lock", "keep", "must include")):
            pins = set(out.get("pinned_creators", []))
            excl = set(out.get("excluded_creators", []))
            for cid in cids:
                pins.add(cid)
                excl.discard(cid)
            out["pinned_creators"] = sorted(pins)
            out["excluded_creators"] = sorted(excl)

    return {
        "action": "reoptimize",
        "constraints": out,
        "stated_assumptions": assumptions,
        "parser_source": "deterministic_negation_aware",
    }


def parse_brief_with_llm_fallback(
    brief_text: str,
    current_dict: dict[str, Any],
    force_offline: bool = False,
) -> dict[str, Any]:
    """
    Uses Gemini structured JSON mode when LLM_API_KEY is available to extract multi-vertical intent,
    negations, risk posture, and stated assumptions; falls back seamlessly to the negation-aware
    deterministic parser when offline or if the LLM output violates schema bounds.
    """
    det = parse_brief_deterministic_negation_aware(brief_text, current_dict)
    if det["action"] == "counterfactual" or force_offline:
        return det

    api_key = os.getenv("LLM_API_KEY", "").strip()
    model_id = os.getenv("LLM_MODEL_ID", "gemini-2.5-flash")
    if not api_key or api_key.startswith("optional-"):
        return det

    try:
        import httpx

        valid_verticals = list(VERTICAL_KEYWORDS.keys())
        prompt = (
            "Extract campaign constraints from this brand manager brief into strict JSON with keys: "
            f"verticals (subset of {valid_verticals}), budget_inr (int or null), "
            "risk_posture ('protect_floor'|'balanced'|'chase_upside'), "
            "target_format ('any'|'short'|'long'), reserve_rising_slot (bool), "
            "stated_assumptions (list of <=2 short strings). "
            "Respect negations carefully (e.g., 'no viral stuff' -> 'protect_floor'). "
            f"Brief: {json.dumps(brief_text)}"
        )
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_id}:generateContent"
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": 0.0,
                "responseMimeType": "application/json",
                "maxOutputTokens": 256,
            },
        }
        with httpx.Client(timeout=httpx.Timeout(connect=2.0, read=6.0, write=4.0, pool=4.0)) as client:
            resp = client.post(url, headers={"x-goog-api-key": api_key}, json=payload)
            resp.raise_for_status()
            data = resp.json()
        raw_text = "".join(
            p.get("text", "") for p in data.get("candidates", [{}])[0].get("content", {}).get("parts", [])
        ).strip()
        parsed = json.loads(raw_text)

        merged = copy.deepcopy(det["constraints"])
        if isinstance(parsed.get("verticals"), list):
            clean_v = [v for v in parsed["verticals"] if v in VERTICAL_KEYWORDS]
            if clean_v:
                merged["verticals"] = clean_v
                merged["vertical"] = clean_v[0] if len(clean_v) == 1 else None
        if isinstance(parsed.get("budget_inr"), int) and parsed["budget_inr"] >= 10_000:
            merged["budget_inr"] = parsed["budget_inr"]
        if parsed.get("risk_posture") in (
            "protect_floor",
            "balanced",
            "chase_upside",
        ) and not _has_negated_term(brief_text.lower(), ("viral", "aggressive", "high risk")):
            merged["risk_posture"] = parsed["risk_posture"]
        if parsed.get("target_format") in ("any", "short", "long"):
            merged["target_format"] = parsed["target_format"]
        if isinstance(parsed.get("reserve_rising_slot"), bool):
            merged["reserve_rising_slot"] = parsed["reserve_rising_slot"]

        assumptions = [str(s)[:160] for s in parsed.get("stated_assumptions", [])[:2]] or det["stated_assumptions"]
        return {
            "action": "reoptimize",
            "constraints": merged,
            "stated_assumptions": assumptions,
            "parser_source": f"llm_structured:{model_id}",
        }
    except Exception:
        return det


def generate_shadow_verified_clarifying_pills(
    base_constraints_dict: dict[str, Any],
    base_selected_ids: set[str],
    solve_ids_fn: Callable[[dict[str, Any]], set[str]],
) -> list[dict[str, Any]]:
    """
    AI-Native Rule: Ask a clarifying question / offer an assumption pill ONLY if flipping
    that ambiguity actually changes the MILP creator slate (shadow_ids != base_selected_ids).
    """
    candidates_to_test: list[dict[str, Any]] = []

    cur_posture = base_constraints_dict.get("risk_posture", "balanced")
    alt_posture = "protect_floor" if cur_posture != "protect_floor" else "balanced"
    candidates_to_test.append(
        {
            "question": (
                "Should we prioritize a tighter downside floor over median reach?"
                if alt_posture == "protect_floor"
                else "Should we switch from Floor-First to Balanced upside?"
            ),
            "label": (
                "Prioritize Downside Floor (CFO Safe)"
                if alt_posture == "protect_floor"
                else "Switch to Balanced Upside"
            ),
            "patch": {"risk_posture": alt_posture},
        }
    )

    verts = base_constraints_dict.get("verticals") or []
    if len(verts) > 1:
        candidates_to_test.append(
            {
                "question": f"Keep creators pooled across {', '.join(verts)}, or restrict strictly to {verts[0]}?",
                "label": f"Restrict strictly to {verts[0].replace('_', ' ')}",
                "patch": {"verticals": [verts[0]], "vertical": verts[0]},
            }
        )

    if not base_constraints_dict.get("reserve_rising_slot", False):
        candidates_to_test.append(
            {
                "question": "Should we reserve 1 slot for a rising mid-tier creator with accelerating momentum?",
                "label": "Reserve 1 Rising-Creator Slot",
                "patch": {"reserve_rising_slot": True},
            }
        )

    if float(base_constraints_dict.get("max_creator_share", 0.30)) > 0.20:
        candidates_to_test.append(
            {
                "question": "Should we tighten single-creator concentration from 30% down to 20%?",
                "label": "Cap single creator at 20%",
                "patch": {"max_creator_share": 0.20},
            }
        )

    verified: list[dict[str, Any]] = []
    for item in candidates_to_test:
        alt_c = copy.deepcopy(base_constraints_dict)
        alt_c.update(item["patch"])
        try:
            alt_ids = solve_ids_fn(alt_c)
        except Exception:
            continue
        if alt_ids and alt_ids != base_selected_ids:
            swapped_in = sorted(alt_ids - base_selected_ids)
            swapped_out = sorted(base_selected_ids - alt_ids)
            verified.append(
                {
                    "question": item["question"],
                    "label": item["label"],
                    "patch": item["patch"],
                    "plan_impact": f"Changes slate: +{len(swapped_in)} / -{len(swapped_out)} creator(s).",
                }
            )
        if len(verified) >= 2:
            break

    return verified
