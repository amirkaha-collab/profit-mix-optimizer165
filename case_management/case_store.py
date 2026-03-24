# -*- coding: utf-8 -*-
"""
case_management/case_store.py -- Phase 2
Deep sync between AdvisoryCase and legacy session_state.
"""
from __future__ import annotations
import math, uuid
from datetime import datetime
from typing import Optional

import streamlit as st
from case_management import (
    AdvisoryCase, AIReview, ValidationFlags,
    STEP_INTAKE, STEP_SNAPSHOT, STEP_OPTIMIZE, STEP_AI_REVIEW, STEP_EXPORT,
)

_KEY = "advisory_case"


class CaseStore:

    # ── Public API ────────────────────────────────────────────────────────────

    @classmethod
    def get(cls) -> AdvisoryCase:
        """Get current case, syncing ALL legacy state into it."""
        if _KEY not in st.session_state:
            cls.save(cls._new())
        case = cls._from_dict(st.session_state.get(_KEY, {}))
        cls._sync_from_legacy(case)
        return case

    @classmethod
    def save(cls, case: AdvisoryCase) -> None:
        """Save case AND mirror back to all legacy keys so engines keep working."""
        cls._validate(case)
        cls._sync_to_legacy(case)
        st.session_state[_KEY] = cls._to_dict(case)

    @classmethod
    def reset(cls) -> None:
        """Start fresh case. Clears all case/optimization state."""
        if _KEY in st.session_state:
            del st.session_state[_KEY]
        for k in ["last_results","selected_alt","run_history","portfolio_holdings",
                  "portfolio_baseline","portfolio_total","portfolio_managers",
                  "quick_profile_active","final_report_sections","planning_actions",
                  "planning_proposed_portfolio","_client_report_html",
                  "_client_report_comparison","_client_report_actions"]:
            st.session_state[k] = ([] if k in ("run_history",) else None)

    @classmethod
    def set_mode(cls, mode: str) -> None:
        st.session_state["app_mode"] = mode
        case = cls.get()
        case.mode = mode
        cls.save(case)

    @classmethod
    def get_mode(cls) -> str:
        return st.session_state.get("app_mode", "home")

    @classmethod
    def mark_step(cls, step: int) -> None:
        """Convenience: mark a step done and save."""
        case = cls.get()
        case.mark_step_done(step)
        cls.save(case)

    @classmethod
    def build_before_after(cls) -> None:
        """
        Compute before/after package from current case + legacy state.
        Safe to call even with partial data.
        """
        case = cls.get()
        ss   = st.session_state

        # Before
        bl = ss.get("portfolio_baseline") or {}
        if bl:
            case.before_snapshot = dict(bl)
        elif case.current_snapshot:
            case.before_snapshot = dict(case.current_snapshot)

        # After — from selected optimization row
        res  = ss.get("last_results")
        recs = {}
        if res and res.get("solutions_all") is not None:
            try:
                import sys, os
                sys.path.insert(0, os.path.dirname(__file__) + "/..")
                # Use the existing _pick_recommendations logic indirectly
                sols = res["solutions_all"]
                best = sols.iloc[0].to_dict() if not sols.empty else {}
                if best:
                    case.after_snapshot = {
                        "stocks":   float(best.get("מניות (%)",   math.nan) or math.nan),
                        "foreign":  float(best.get('חו"ל (%)',    math.nan) or math.nan),
                        "fx":       float(best.get('מט"ח (%)',    math.nan) or math.nan),
                        "illiquid": float(best.get("לא־סחיר (%)",math.nan) or math.nan),
                        "sharpe":   float(best.get("שארפ משוקלל",math.nan) or math.nan),
                        "service":  float(best.get("שירות משוקלל",math.nan)or math.nan),
                    }
            except Exception:
                pass

        # Compute deltas
        if case.before_snapshot and case.after_snapshot:
            for key in ["stocks","foreign","fx","illiquid","sharpe","service"]:
                bv = case.before_snapshot.get(key, math.nan)
                av = case.after_snapshot.get(key, math.nan)
                if bv and av and not (math.isnan(float(bv or math.nan)) or math.isnan(float(av or math.nan))):
                    case.delta_allocations[key] = round(float(av) - float(bv), 2)

        cls.save(case)

    # ── Validation ────────────────────────────────────────────────────────────

    @classmethod
    def _validate(cls, case: AdvisoryCase) -> None:
        f = ValidationFlags()
        h = case.all_holdings
        f.has_holdings       = bool(h)
        f.has_snapshot       = bool(case.current_snapshot)
        f.has_optimization   = bool(st.session_state.get("last_results"))
        f.has_selected_alt   = bool(case.selected_alt)
        f.has_ai_review      = bool(case.ai_review and case.ai_review.is_complete())
        f.has_before_after   = case.has_before_after()
        f.has_export_package = bool(case.export_payload)
        f.missing_alloc_count = sum(
            1 for x in h
            if math.isnan(float(x.get("equity_pct", math.nan) or math.nan))
        )
        if not f.has_holdings:
            f.warnings.append("טרם יובאו נתוני תיק")
        if f.missing_alloc_count:
            f.warnings.append(f"{f.missing_alloc_count} מוצרים ללא נתוני חשיפה")
        if not f.has_optimization and case.flow_intent == "full":
            f.warnings.append("אופטימיזציה טרם בוצעה")
        case.validation = f

    # ── Sync helpers ──────────────────────────────────────────────────────────

    @classmethod
    def _sync_from_legacy(cls, case: AdvisoryCase) -> None:
        """Pull ALL relevant legacy session_state into the case."""
        ss = st.session_state
        # Holdings
        leg_h = ss.get("portfolio_holdings")
        if leg_h:
            case.holdings_imported = leg_h
            if not case.holdings_normalized:
                case.holdings_normalized = leg_h
            case.step_done[STEP_INTAKE]   = True
            case.step_done[STEP_SNAPSHOT] = True
        # Baseline
        bl = ss.get("portfolio_baseline")
        if bl:
            case.current_snapshot = bl
            case.before_snapshot  = dict(bl)
        # Total
        tot = ss.get("portfolio_total")
        if tot:
            case.current_total = float(tot)
        # Optimization results
        if ss.get("last_results"):
            case.step_done[STEP_OPTIMIZE] = True
        # Selected alt
        alt = ss.get("selected_alt")
        if alt:
            case.selected_alt = alt
            case.step_done[STEP_OPTIMIZE] = True
        # AI sections
        secs = ss.get("final_report_sections")
        if secs:
            if not case.ai_review:
                case.ai_review = AIReview()
            case.ai_review.executive_summary   = secs.get("executive_summary","")
            case.ai_review.current_weaknesses  = secs.get("current_weaknesses","")
            case.ai_review.planning_principles = secs.get("planning_principles","")
            case.ai_review.change_advantages   = secs.get("change_advantages","")
            case.ai_review.risks               = secs.get("risks_considerations","")
            case.ai_review.final_summary       = secs.get("final_summary","")
            if case.ai_review.is_complete():
                case.step_done[STEP_AI_REVIEW] = True
        # Product type
        pt = ss.get("product_type")
        if pt:
            case.active_product_type = pt
        # Optimizer targets
        tgts = ss.get("targets")
        if tgts:
            case.optimizer_targets = dict(tgts)
        # Planning actions
        pa = ss.get("planning_actions")
        if pa:
            case.planned_changes = pa
        # Export
        ep = ss.get("notebook_export_payload")
        if ep:
            case.export_payload = ep
            case.step_done[STEP_EXPORT] = True

    @classmethod
    def _sync_to_legacy(cls, case: AdvisoryCase) -> None:
        """Mirror case back to legacy keys so ALL existing engines keep working."""
        ss = st.session_state
        h = case.all_holdings
        if h:
            ss["portfolio_holdings"] = h
        if case.current_snapshot:
            ss["portfolio_baseline"] = case.current_snapshot
        if case.current_total:
            ss["portfolio_total"] = case.current_total
        if case.selected_alt:
            ss["selected_alt"] = case.selected_alt
        if case.active_product_type:
            ss["product_type"] = case.active_product_type
        if case.optimizer_targets:
            ss["targets"] = case.optimizer_targets
        if case.planned_changes:
            ss["planning_actions"] = case.planned_changes
        if case.ai_review:
            ss["final_report_sections"] = {
                "executive_summary":    case.ai_review.executive_summary,
                "current_weaknesses":   case.ai_review.current_weaknesses,
                "planning_principles":  case.ai_review.planning_principles,
                "change_advantages":    case.ai_review.change_advantages,
                "risks_considerations": case.ai_review.risks,
                "final_summary":        case.ai_review.final_summary,
            }
        if case.export_payload:
            ss["notebook_export_payload"] = case.export_payload
        ss["app_mode"] = case.mode

    # ── Serialization ─────────────────────────────────────────────────────────

    @classmethod
    def _new(cls) -> AdvisoryCase:
        return AdvisoryCase(
            case_id    = str(uuid.uuid4())[:8],
            created_at = datetime.now().strftime("%Y-%m-%d %H:%M"),
            mode       = st.session_state.get("app_mode", "home"),
        )

    @classmethod
    def _to_dict(cls, case: AdvisoryCase) -> dict:
        def clean(v):
            if isinstance(v, float) and (math.isnan(v) or math.isinf(v)): return None
            if isinstance(v, dict): return {k: clean(x) for k, x in v.items()}
            if isinstance(v, list): return [clean(x) for x in v]
            return v
        return {
            "case_id": case.case_id, "client_name": case.client_name,
            "created_at": case.created_at, "mode": case.mode,
            "flow_intent": case.flow_intent,
            "current_step": case.current_step,
            "step_done": {str(k): v for k, v in case.step_done.items()},
            "active_product_type": case.active_product_type,
            "selected_alt": case.selected_alt,
            # Holdings — kept small (no full df rows with NaN)
            "holdings_imported": clean(case.holdings_imported)[:50],   # cap size
            "holdings_manual":   clean(case.holdings_manual),
            "current_snapshot":  clean(case.current_snapshot),
            "current_total":     clean(case.current_total),
            "before_snapshot":   clean(case.before_snapshot),
            "after_snapshot":    clean(case.after_snapshot),
            "delta_allocations": clean(case.delta_allocations),
            "optimizer_targets": clean(case.optimizer_targets),
            "planned_changes":   clean(case.planned_changes),
            "assumptions":       case.assumptions,
            "missing_data_notes": case.missing_data_notes,
            "ai_review": {
                "executive_summary":   case.ai_review.executive_summary,
                "current_weaknesses":  case.ai_review.current_weaknesses,
                "planning_principles": case.ai_review.planning_principles,
                "change_advantages":   case.ai_review.change_advantages,
                "risks":               case.ai_review.risks,
                "final_summary":       case.ai_review.final_summary,
                "tone":                case.ai_review.tone,
            } if case.ai_review else None,
        }

    @classmethod
    def _from_dict(cls, d: dict) -> AdvisoryCase:
        if not isinstance(d, dict): return cls._new()
        case = AdvisoryCase(
            case_id             = d.get("case_id",""),
            client_name         = d.get("client_name","לקוח"),
            created_at          = d.get("created_at",""),
            mode                = d.get("mode","home"),
            flow_intent         = d.get("flow_intent","full"),
            current_step        = int(d.get("current_step", STEP_INTAKE)),
            step_done           = {int(k):v for k,v in d.get("step_done",{}).items()} or {s:False for s in range(1,6)},
            active_product_type = d.get("active_product_type","קרנות השתלמות"),
            selected_alt        = d.get("selected_alt"),
            holdings_imported   = d.get("holdings_imported") or [],
            holdings_manual     = d.get("holdings_manual") or [],
            current_snapshot    = d.get("current_snapshot"),
            current_total       = float(d.get("current_total") or 0.0),
            before_snapshot     = d.get("before_snapshot"),
            after_snapshot      = d.get("after_snapshot"),
            delta_allocations   = d.get("delta_allocations") or {},
            optimizer_targets   = d.get("optimizer_targets") or {},
            planned_changes     = d.get("planned_changes") or [],
            assumptions         = d.get("assumptions") or [],
            missing_data_notes  = d.get("missing_data_notes") or [],
        )
        ai = d.get("ai_review")
        if ai:
            case.ai_review = AIReview(**{k:v for k,v in ai.items() if k in AIReview.__dataclass_fields__})
        return case
