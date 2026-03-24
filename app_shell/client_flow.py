# -*- coding: utf-8 -*-
"""
app_shell/client_flow.py -- Phase 2
────────────────────────────────────
Client Mode wizard: renders the step-aware shell + delegates each step
to the EXISTING engines. Zero business logic here.

Public API:
    render_client_wizard(df_long, nav_to_fn)
"""
from __future__ import annotations
import streamlit as st
from case_management import (
    STEP_INTAKE, STEP_SNAPSHOT, STEP_OPTIMIZE,
    STEP_AI_REVIEW, STEP_EXPORT, STEP_LABELS, STEP_ICONS,
)
from case_management.case_store import CaseStore

_NL = "\n"   # for f-string compatibility


# ── CSS (injected once) ───────────────────────────────────────────────────────
_WIZARD_CSS = """
<style>
/* ── wizard step header ── */
.wiz-header{background:linear-gradient(135deg,#0b1f42,#0f2d5e);
  border-radius:14px;padding:14px 20px 12px;direction:rtl;text-align:right;
  margin-bottom:18px;display:flex;align-items:center;
  justify-content:space-between}
.wiz-step-label{font-size:9px;font-weight:800;letter-spacing:2.5px;
  text-transform:uppercase;color:rgba(96,165,250,.7);margin-bottom:4px}
.wiz-step-title{font-size:18px;font-weight:900;color:#fff;margin:0}
.wiz-step-desc{font-size:12px;color:rgba(186,214,254,.65);margin-top:3px}
.wiz-pct{font-size:28px;font-weight:900;color:rgba(255,255,255,.25)}
/* next step CTA card */
.wiz-next{background:linear-gradient(135deg,#f0fdf4,#dcfce7);
  border:1.5px solid #86efac;border-radius:12px;
  padding:14px 18px;direction:rtl;text-align:right;margin-top:18px}
.wiz-next-title{font-size:13px;font-weight:800;color:#065f46;margin-bottom:4px}
.wiz-next-desc{font-size:12px;color:#047857}
/* product picker inside wizard */
.wiz-pt-row{display:flex;gap:8px;flex-wrap:wrap;direction:rtl;margin-top:8px}
</style>
"""


def render_client_wizard(df_long, nav_to_fn) -> None:
    """
    Main entry point for Client Mode.
    Renders the wizard header, then delegates to the appropriate existing engine.
    All business logic (parsing, optimization, AI) lives in the existing modules.
    """
    st.markdown(_WIZARD_CSS, unsafe_allow_html=True)

    case = CaseStore.get()
    step = st.session_state.get("client_wizard_step", case.current_step or STEP_INTAKE)
    pct  = case.completion_pct()

    # ── Wizard step header ────────────────────────────────────────────────────
    _icon  = STEP_ICONS.get(step, "")
    _label = STEP_LABELS.get(step, "")
    st.markdown(f"""
<div class="wiz-header">
  <div>
    <div class="wiz-step-label">שלב {step} מתוך 5 &nbsp;·&nbsp; עבודה עם לקוח</div>
    <div class="wiz-step-title">{_icon} {_label}</div>
    <div class="wiz-step-desc">{_step_desc(step)}</div>
  </div>
  <div class="wiz-pct">{pct}%</div>
</div>""", unsafe_allow_html=True)

    # ── Step navigation bar ───────────────────────────────────────────────────
    _render_step_nav(case.step_done, step)
    st.markdown("<div style='height:8px'></div>", unsafe_allow_html=True)

    # ── Route to the correct step content ────────────────────────────────────
    if step == STEP_INTAKE:
        _step_intake(case, df_long, nav_to_fn)
    elif step == STEP_SNAPSHOT:
        _step_snapshot(case, df_long)
    elif step == STEP_OPTIMIZE:
        _step_optimize(case, df_long, nav_to_fn)
    elif step == STEP_AI_REVIEW:
        _step_ai_review(case)
    elif step == STEP_EXPORT:
        _step_export(case)
    else:
        st.warning(f"שלב לא מוכר: {step}")


# ── Step content renderers ────────────────────────────────────────────────────

def _step_intake(case, df_long, nav_to_fn) -> None:
    """
    Step 1: Data intake.
    Delegates entirely to the existing render_client_portfolio_page.
    Adds a "continue" CTA at the top so the user knows what to do next.
    """
    # Intake instructions
    if not case.all_holdings:
        st.info(
            "**שלב 1 — קליטת נתונים:** "
            "העלה דוח מסלקה פנסיונית (XLSX) — "
            "המערכת תסווג אוטומטית את המוצרים ותחשב חשיפות. "
            "ניתן גם להוסיף מוצרים ידנית ולהשלים נתונים חסרים.",
            icon="📥"
        )
    else:
        # Holdings exist — show completeness status
        n_missing = sum(
            1 for h in case.all_holdings
            if not h.get("equity_pct") and h.get("equity_pct") != 0.0
        )
        _completeness_banner(len(case.all_holdings), n_missing)

    # Delegate to portfolio_analysis for import + editing,
    # then render_client_portfolio for charts/analysis
    try:
        from portfolio_analysis.ui import render_portfolio_analysis
        render_portfolio_analysis(df_long, st.session_state.get("product_type","קרנות השתלמות"))
    except Exception as e:
        st.warning(f"ניתוח פורטפוליו: {e}")

    # Also show the full client portfolio view
    try:
        from client_portfolio.ui import render_client_portfolio
        holdings = st.session_state.get("portfolio_holdings") or []
        if holdings:
            render_client_portfolio(df_long, st.session_state.get("product_type","קרנות השתלמות"))
    except Exception as e:
        pass

    # Re-sync case from updated session state
    case = CaseStore.get()
    if case.all_holdings:
        case.mark_step_done(STEP_INTAKE)
        case.mark_step_done(STEP_SNAPSHOT)
        CaseStore.save(case)
        _next_step_cta(
            title="תיק הלקוח נקלט",
            desc="הגדר יעדי חשיפה ובנה תמהיל מיטבי.",
            btn_label="🎯 המשך לשלב 3 — תכנון ואופטימיזציה",
            btn_key="wiz_next_1_3",
            target_step=STEP_OPTIMIZE,
        )


def _step_snapshot(case, df_long) -> None:
    """
    Step 2: Weighted current-state dashboard.
    Reads from case.current_snapshot + case.all_holdings.
    """
    holdings = case.all_holdings
    if not holdings:
        st.warning("אין נתוני תיק. חזור לשלב 1 והעלה קובץ מסלקה.")
        _back_btn(STEP_INTAKE)
        return

    try:
        from client_portfolio.ui import render_client_portfolio
        # render_client_portfolio reads from session_state["portfolio_holdings"]
        # which CaseStore already synced from case.all_holdings
        render_client_portfolio(df_long, case.active_product_type)
    except Exception as e:
        st.error(f"שגיאת טעינה: {e}")

    _next_step_cta(
        title="תמונת המצב מוכנה",
        desc="עבור לשלב האופטימיזציה לבניית תמהיל מיטבי.",
        btn_label="🎯 המשך לתכנון",
        btn_key="wiz_next_2_3",
        target_step=STEP_OPTIMIZE,
    )


def _step_optimize(case, df_long, nav_to_fn) -> None:
    """
    Step 3: Optimization.
    Shows product-type selector + runs the existing optimizer.
    Writes results back to case via CaseStore.
    """
    _WORLDS = ["קרנות השתלמות","פוליסות חיסכון","קרנות פנסיה","קופות גמל","גמל להשקעה"]
    _current_pt = st.session_state.get("product_type","קרנות השתלמות")

    # Product type selector (compact, within wizard)
    st.markdown("**בחר עולם מוצר לאופטימיזציה:**")
    _pt_cols = st.columns(len(_WORLDS), gap="small")
    for col, w in zip(_pt_cols, _WORLDS):
        with col:
            if st.button(
                w.replace("קרנות ","").replace("קופות ",""),
                key=f"wiz_pt_{w}",
                use_container_width=True,
                type="primary" if _current_pt == w else "secondary"
            ):
                st.session_state["product_type"] = w
                case.active_product_type = w
                CaseStore.save(case)
                st.rerun()

    st.markdown("<div style='height:8px'></div>", unsafe_allow_html=True)

    # Show optimization result context if we have it
    res = st.session_state.get("last_results")
    if res:
        alt = st.session_state.get("selected_alt")
        if alt:
            st.success(f"✅ חלופה נבחרה: **{alt}** — ניתן להמשיך לשלב הסברי AI")
            _next_step_cta(
                title="אופטימיזציה הושלמה",
                desc=f"החלופה '{alt}' נבחרה. כעת ניתן לקבל הסברי AI ולהכין את חבילת הדוח.",
                btn_label="🤖 המשך להסברי AI",
                btn_key="wiz_next_3_4",
                target_step=STEP_AI_REVIEW,
            )
        else:
            st.info("בחר חלופה מהטבלה למטה כדי להמשיך.")

    # The existing optimizer renders below (accessed via the main render block
    # since we return here and the main block renders it)
    # We add a fallback CTA for "skip to export" if user doesn't want optimization
    with st.expander("⏭️ דלג לדוח ללא אופטימיזציה", expanded=False):
        st.caption("אם לא נדרשת אופטימיזציה — ניתן לעבור ישירות לשלב הדוח.")
        if st.button("📋 עבור לשלב הדוח", key="wiz_skip_opt", type="secondary"):
            st.session_state["client_wizard_step"] = STEP_EXPORT
            st.rerun()


def _step_ai_review(case) -> None:
    """
    Step 4: AI review & editing.
    Reads case data, shows the existing AI explanation UI.
    """
    if not st.session_state.get("last_results") and not case.all_holdings:
        st.warning("חסרים נתוני אופטימיזציה. חזור לשלב 3.")
        _back_btn(STEP_OPTIMIZE)
        return

    # Build the before/after package into the case
    CaseStore.build_before_after()
    case = CaseStore.get()

    # Show before/after summary
    _render_before_after_summary(case)

    st.markdown("---")
    st.markdown("### 🤖 הסבר AI")
    st.caption(
        "ה-AI מסביר את ההיגיון של השינויים המוצעים. "
        "הוא נשען על הנתונים הקיימים בלבד ולא על הנחות חיצוניות."
    )

    # Delegate to the existing AI explanation block
    # (which renders inside the optimizer results section in the main app)
    # Here we render it as a direct call
    try:
        _render_ai_section_inline(case)
    except Exception as e:
        st.warning(f"הסבר AI לא זמין: {e}")

    ai = case.ai_review
    if ai and ai.is_complete():
        case.mark_step_done(STEP_AI_REVIEW)
        CaseStore.save(case)
        _next_step_cta(
            title="הסברי AI מוכנים",
            desc="ניתן כעת להפיק את חבילת הדוח הסופית.",
            btn_label="📋 המשך להפקת חבילה",
            btn_key="wiz_next_4_5",
            target_step=STEP_EXPORT,
        )


def _step_export(case) -> None:
    """
    Step 5: Export.
    Builds and shows the before/after package + download options.
    The Notebook payload is assembled here from the case.
    """
    CaseStore.build_before_after()
    case = CaseStore.get()

    # Validation gate
    flags = case.validation
    if not flags.has_holdings and not case.all_holdings:
        st.error("⚠️ לא ניתן להפיק חבילה — אין נתוני תיק. חזור לשלב 1.")
        _back_btn(STEP_INTAKE)
        return

    _render_export_package(case)


# ── Helper renderers ──────────────────────────────────────────────────────────

def _render_step_nav(step_done: dict, active: int) -> None:
    """5-node horizontal step navigator."""
    nodes, arrows = [], []
    for n in range(1, 6):
        done  = step_done.get(n, False)
        cls   = "done" if done else ("active" if n == active else "")
        icon  = "✓" if done else str(n)
        lbl   = STEP_LABELS.get(n,"")
        _nb   = "#eff6ff" if done else ("#0f2d5e" if cls=="active" else "#f1f5f9")
        _nbd  = "#2563eb" if done else ("#0f2d5e" if cls=="active" else "#e2e8f0")
        _nc   = "#2563eb" if done else ("#fff" if cls=="active" else "#94a3b8")
        _lc   = "#1d4ed8" if done else ("#0b1929" if cls=="active" else "#94a3b8")
        _fw   = "800" if cls else "600"
        nodes.append(
            f'<div style="flex:1;display:flex;flex-direction:column;align-items:center;position:relative">'
            f'{"<div style=\'position:absolute;top:13px;right:calc(-50% + 14px);width:calc(100% - 28px);height:2px;background:" + ("#2563eb" if done else "#e2e8f0") + ";z-index:0\'></div>" if n<5 else ""}'
            f'<div style="width:26px;height:26px;border-radius:50%;z-index:1;display:flex;'
            f'align-items:center;justify-content:center;font-size:10px;font-weight:800;'
            f'background:{_nb};border:2px solid {_nbd};color:{_nc}">{icon}</div>'
            f'<div style="font-size:9.5px;font-weight:{_fw};margin-top:5px;color:{_lc};'
            f'text-align:center;white-space:nowrap">{lbl}</div>'
            f'</div>'
        )
    st.markdown(
        '<div style="display:flex;align-items:flex-start;gap:0;direction:rtl;'
        'background:#fff;border:1px solid #e8eef6;border-radius:10px;'
        'padding:10px 16px 8px;margin-bottom:8px">' +
        "".join(nodes) + "</div>",
        unsafe_allow_html=True
    )

    # Step navigation buttons
    cols = st.columns(6, gap="small")
    for i, (n, lbl) in enumerate(STEP_LABELS.items()):
        with cols[i]:
            _t = "primary" if n == active else "secondary"
            if st.button(str(n), key=f"wiz_nav_{n}", type=_t, use_container_width=True,
                         help=lbl):
                st.session_state["client_wizard_step"] = n
                st.rerun()
    with cols[5]:
        if st.button("🏠", key="wiz_home", use_container_width=True,
                     help="חזור לדף הבית"):
            st.session_state["app_page"] = "home"
            st.session_state["app_mode"] = "home"
            st.rerun()


def _completeness_banner(n_total: int, n_missing: int) -> None:
    pct = int((n_total - n_missing) / max(n_total, 1) * 100)
    color = "#065f46" if pct == 100 else ("#92400e" if pct < 70 else "#1d4ed8")
    bg    = "#d1fae5" if pct == 100 else ("#fef3c7" if pct < 70 else "#eff6ff")
    st.markdown(
        f'<div style="background:{bg};border-radius:10px;padding:10px 16px;'
        f'direction:rtl;text-align:right;margin-bottom:12px">'
        f'<strong style="color:{color}">'
        f'תיק הלקוח: {n_total} מוצרים | {n_total-n_missing} עם נתוני חשיפה | '
        f'שלמות: {pct}%</strong></div>',
        unsafe_allow_html=True
    )


def _next_step_cta(title: str, desc: str, btn_label: str, btn_key: str, target_step: int) -> None:
    """Green 'next step' CTA block."""
    st.markdown(f"""
<div class="wiz-next">
  <div class="wiz-next-title">✅ {title}</div>
  <div class="wiz-next-desc">{desc}</div>
</div>""", unsafe_allow_html=True)
    st.markdown("<div style='height:6px'></div>", unsafe_allow_html=True)
    if st.button(btn_label, key=btn_key, type="primary", use_container_width=False):
        st.session_state["client_wizard_step"] = target_step
        st.rerun()


def _back_btn(target_step: int) -> None:
    if st.button(f"← חזור לשלב {target_step}", key=f"wiz_back_{target_step}"):
        st.session_state["client_wizard_step"] = target_step
        st.rerun()


def _step_desc(step: int) -> str:
    return {
        STEP_INTAKE:    "העלה מסלקה, הוסף מוצרים, השלם נתוני חשיפה חסרים",
        STEP_SNAPSHOT:  "תמונת המצב הנוכחית — כלל האחזקות, חשיפות, מנהלים",
        STEP_OPTIMIZE:  "הגדר יעדים, הפעל אופטימיזציה, בחר חלופה",
        STEP_AI_REVIEW: "AI מסביר את ההיגיון — ניתן לערוך ולאשר",
        STEP_EXPORT:    "חבילת לפני/אחרי מוכנה לייצוא ולשיתוף עם הלקוח",
    }.get(step, "")


def _render_before_after_summary(case) -> None:
    """Compact before/after delta display."""
    if not case.has_before_after():
        st.info("מחשב השוואת לפני/אחרי...")
        return

    bef = case.before_snapshot or {}
    aft = case.after_snapshot  or {}
    deltas = case.delta_allocations or {}

    METRICS = [
        ("מניות %",    "stocks"),
        ('חו"ל %',     "foreign"),
        ('מט"ח %',     "fx"),
        ("לא-סחיר %", "illiquid"),
        ("שארפ",       "sharpe"),
        ("עלות %",     "service"),
    ]

    st.markdown("#### 📊 לפני / אחרי")
    cols = st.columns(len(METRICS))
    for col, (lbl, key) in zip(cols, METRICS):
        bv  = bef.get(key)
        av  = aft.get(key)
        d   = deltas.get(key)
        b_s = f"{float(bv):.1f}" if bv is not None else "—"
        a_s = f"{float(av):.1f}" if av is not None else "—"
        d_s = (f"{float(d):+.1f}pp" if d is not None else "—")
        with col:
            st.metric(lbl, a_s, delta=d_s if d is not None else None)


def _render_ai_section_inline(case) -> None:
    """
    Render AI explanation section inside the wizard.
    Uses the existing _ai_explain() engine from streamlit_app.py indirectly
    by triggering the planning_ai flow.
    """
    import streamlit as st
    from case_management.case_store import CaseStore

    _secs = st.session_state.get("final_report_sections", {})
    _has_ai = bool(_secs.get("executive_summary","").strip())

    if not _has_ai:
        st.info(
            "לחץ על הכפתור להפקת הסבר AI מבוסס על נתוני התיק והאופטימיזציה."
        )
        _bl = st.session_state.get("portfolio_baseline") or {}
        _alt = st.session_state.get("selected_alt") or "חלופה מומלצת"
        _res = st.session_state.get("last_results")
        _has_data = bool(_bl or _res)
        if not _has_data:
            st.warning("כדי להפיק הסבר AI יש לבצע קודם אופטימיזציה (שלב 3).")
        else:
            if st.button("🤖 הפק הסבר AI", key="wiz_gen_ai", type="primary"):
                # Use the existing AI explanation engine
                try:
                    from institutional_strategy_analysis.ai_analyst import _call_claude, _external_guidance_block
                    _tgts = st.session_state.get("targets", {})
                    _pt   = st.session_state.get("product_type", "קרנות השתלמות")
                    guidance = _external_guidance_block()
                    ai_prompt = (
                        f"mode: planning\n"
                        f"סוג מוצר: {_pt}\n"
                        f"חלופה נבחרת: {_alt}\n"
                        f"יעדי חשיפה: {_tgts}\n"
                        f"מצב נוכחי: {_bl}\n\n"
                        f"הנחיות:\n{guidance}\n\n"
                        "כתוב 4 סעיפים בעברית בסדר הבא:\n"
                        "[1. תקציר מנהלים]\n[2. חולשות תיק נוכחי]\n"
                        "[3. יתרונות השינויים]\n[4. סיכום]\n"
                        "אל תמציא נתונים שאינם בקלט. טון: מקצועי ומאוזן."
                    )
                    import re as _re
                    with st.spinner("מפיק הסבר AI..."):
                        raw, err = _call_claude(ai_prompt, max_tokens=2000)
                    if err:
                        st.error(f"שגיאת AI: {err}")
                    else:
                        def _extract(text, tag):
                            m = _re.search(rf"\[{tag}[^\]]*\](.*?)(?=\[\d|$)", text, _re.DOTALL)
                            return m.group(1).strip() if m else ""
                        secs = {
                            "executive_summary":   _extract(raw, "1"),
                            "current_weaknesses":  _extract(raw, "2"),
                            "planning_principles": "",
                            "change_advantages":   _extract(raw, "3"),
                            "risks_considerations": "",
                            "final_summary":        _extract(raw, "4"),
                        }
                        st.session_state["final_report_sections"] = secs
                        from case_management.case_store import CaseStore
                        from case_management import AIReview
                        _ai_case = CaseStore.get()
                        _ai_case.ai_review = AIReview(
                            executive_summary   = secs["executive_summary"],
                            current_weaknesses  = secs["current_weaknesses"],
                            change_advantages   = secs["change_advantages"],
                            final_summary       = secs["final_summary"],
                        )
                        _ai_case.step_done[4] = True
                        CaseStore.save(_ai_case)
                        st.success("✅ הסבר AI נוצר")
                        st.rerun()
                except Exception as _ai_err:
                    st.error(f"שגיאת AI: {_ai_err}")
    else:
        # Show existing AI sections with editable text areas
        st.success("✅ הסבר AI הופק")
        from case_management import STEP_AI_REVIEW
        for key, label in [
            ("executive_summary",   "תקציר מנהלים"),
            ("current_weaknesses",  "חולשות התיק הנוכחי"),
            ("change_advantages",   "יתרונות השינויים"),
            ("final_summary",       "סיכום סופי"),
        ]:
            val = _secs.get(key, "")
            new_val = st.text_area(label, value=val, height=100, key=f"ai_{key}")
            _secs[key] = new_val
        if st.button("💾 שמור עריכות", key="wiz_save_ai"):
            st.session_state["final_report_sections"] = _secs
            # Sync into case
            _case = CaseStore.get()
            from case_management import AIReview
            if not _case.ai_review:
                _case.ai_review = AIReview()
            _case.ai_review.executive_summary   = _secs.get("executive_summary","")
            _case.ai_review.current_weaknesses  = _secs.get("current_weaknesses","")
            _case.ai_review.planning_principles = _secs.get("planning_principles","")
            _case.ai_review.change_advantages   = _secs.get("change_advantages","")
            _case.ai_review.risks               = _secs.get("risks_considerations","")
            _case.ai_review.final_summary       = _secs.get("final_summary","")
            CaseStore.save(_case)
            st.success("נשמר ✅")
            st.rerun()


def _render_export_package(case) -> None:
    """Render the final export/download section."""
    import json, math

    st.markdown("### 📋 חבילת דוח סופית")

    # Summary strip
    flags = case.validation
    col1, col2, col3, col4 = st.columns(4)
    with col1: st.metric("מוצרים", len(case.all_holdings) or "—")
    with col2: st.metric("חשיפות", "✅" if flags.has_snapshot else "⚠️ חלקי")
    with col3: st.metric("אופטימיזציה", "✅" if flags.has_optimization else "⚠️ חסר")
    with col4: st.metric("הסבר AI", "✅" if flags.has_ai_review else "⚠️ חסר")

    if flags.warnings:
        for w in flags.warnings:
            st.warning(f"⚠️ {w}")

    # Before/after
    _render_before_after_summary(case)

    st.markdown("---")

    # Build the JSON payload
    def _clean(v):
        if isinstance(v, float) and (math.isnan(v) or math.isinf(v)): return None
        if isinstance(v, dict): return {k: _clean(x) for k, x in v.items()}
        if isinstance(v, list): return [_clean(x) for x in v]
        return v

    ai = case.ai_review
    payload = {
        "schema_version": "3.0",
        "client_name":    case.client_name,
        "flow_intent":    case.flow_intent,
        "data_completeness": "full" if flags.has_snapshot and flags.has_optimization else "partial",
        "portfolio_before": _clean(case.before_snapshot or {}),
        "portfolio_after":  _clean(case.after_snapshot  or {}),
        "delta_allocations": _clean(case.delta_allocations),
        "changes_summary":  _clean(case.planned_changes or case.selected_actions),
        "selected_alt":     case.selected_alt,
        "ai_sections": {
            "executive_summary":   ai.executive_summary   if ai else "",
            "current_weaknesses":  ai.current_weaknesses  if ai else "",
            "planning_principles": ai.planning_principles if ai else "",
            "change_advantages":   ai.change_advantages   if ai else "",
            "risks_considerations": ai.risks              if ai else "",
            "final_summary":       ai.final_summary       if ai else "",
        },
        "assumptions":       case.assumptions,
        "missing_data_notes": case.missing_data_notes,
        "presentation_slides": [
            {"slide": 1, "type": "cover",  "title": "שער", "content": f"דוח לקוח — {case.client_name}"},
            {"slide": 2, "type": "text",   "title": "תקציר מנהלים", "content": ai.executive_summary if ai else ""},
            {"slide": 3, "type": "data",   "title": "תיק נוכחי",    "data": _clean(case.before_snapshot or {})},
            {"slide": 4, "type": "data",   "title": "תיק מוצע",     "data": _clean(case.after_snapshot  or {})},
            {"slide": 5, "type": "table",  "title": "השוואה לפני/אחרי",
             "data": [{"metric": k, "delta": v} for k, v in _clean(case.delta_allocations).items()]},
            {"slide": 6, "type": "text",   "title": "יתרונות השינויים", "content": ai.change_advantages if ai else ""},
            {"slide": 7, "type": "text",   "title": "שיקולים ואיזונים", "content": ai.risks if ai else ""},
            {"slide": 8, "type": "text",   "title": "סיכום סופי",       "content": ai.final_summary if ai else ""},
        ],
        "notebook_instructions": {
            "do_not_invent_values": True,
            "language": "Hebrew RTL",
            "style": "professional family-office",
            "when_before_null": "Show only current/proposed state without comparison chart",
        },
    }

    # Save to case and session_state
    case.export_payload = payload
    case.mark_step_done(STEP_EXPORT)
    CaseStore.save(case)

    payload_json = json.dumps(payload, ensure_ascii=False, indent=2)

    # Download buttons
    dl1, dl2, dl3 = st.columns(3)
    with dl1:
        st.download_button(
            "📦 הורד JSON לנוטבוק",
            data=payload_json.encode("utf-8"),
            file_name=f"client_case_{case.case_id}.json",
            mime="application/json",
            key="wiz_dl_json",
        )
    with dl2:
        # Plain text summary
        summary_lines = [
            f"דוח לקוח: {case.client_name}",
            f"מוצרים: {len(case.all_holdings)}",
            "",
        ]
        if ai:
            summary_lines += [
                "=== תקציר מנהלים ===", ai.executive_summary, "",
                "=== יתרונות השינויים ===", ai.change_advantages, "",
                "=== סיכום ===", ai.final_summary,
            ]
        st.download_button(
            "📄 הורד טקסט",
            data="\n".join(summary_lines).encode("utf-8"),
            file_name=f"client_report_{case.case_id}.txt",
            mime="text/plain",
            key="wiz_dl_txt",
        )
    with dl3:
        # Generate HTML via existing engine if possible
        try:
            from reporting.report_models import OptimizerReportInput, OptimizerAlternative
            from reporting.report_builder import build_optimizer_html
            import streamlit as _st
            res = _st.session_state.get("last_results")
            if res:
                _recs_html = st.button("🌐 הפק HTML", key="wiz_gen_html", type="secondary")
                if _recs_html:
                    st.session_state["wiz_trigger_html"] = True
        except Exception:
            pass

    st.caption(
        f"schema v3.0 · case_id={case.case_id} · "
        f"completeness={payload['data_completeness']}"
    )
