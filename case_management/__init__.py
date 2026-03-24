# -*- coding: utf-8 -*-
"""
case_management/__init__.py  -- Phase 2
Full AdvisoryCase: all fields, complete model.
"""
from __future__ import annotations
import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional

STEP_INTAKE=1; STEP_SNAPSHOT=2; STEP_OPTIMIZE=3; STEP_AI_REVIEW=4; STEP_EXPORT=5

STEP_LABELS = {1:"קליטת נתונים",2:"תמונת מצב",3:"תכנון",4:"הסברי AI",5:"חבילת לקוח"}
STEP_ICONS  = {1:"📥",2:"📊",3:"🎯",4:"🤖",5:"📋"}


@dataclass
class AIReview:
    executive_summary:   str = ""
    current_weaknesses:  str = ""
    planning_principles: str = ""
    change_advantages:   str = ""
    risks:               str = ""
    final_summary:       str = ""
    generated_at:        str = ""
    tone:                str = "professional"

    def is_complete(self) -> bool:
        return bool(self.executive_summary.strip() and self.final_summary.strip())


@dataclass
class ValidationFlags:
    has_holdings:       bool = False
    has_snapshot:       bool = False
    has_optimization:   bool = False
    has_selected_alt:   bool = False
    has_ai_review:      bool = False
    has_before_after:   bool = False
    has_export_package: bool = False
    missing_alloc_count: int = 0
    warnings: List[str] = field(default_factory=list)
    blockers: List[str] = field(default_factory=list)

    def is_export_ready(self) -> bool:
        return bool(not self.blockers and self.has_optimization)


@dataclass
class AdvisoryCase:
    """Central state for one client engagement. All UI reads/writes here."""
    # Identity
    case_id:             str  = ""
    client_name:         str  = "לקוח"
    created_at:          str  = ""
    mode:                str  = "client"
    flow_intent:         str  = "full"  # "full"|"analysis_only"

    # Workflow state
    current_step:        int  = STEP_INTAKE
    step_done:           Dict[int, bool] = field(default_factory=lambda: {s: False for s in range(1,6)})

    # Data layer
    holdings_imported:   List[Dict] = field(default_factory=list)
    holdings_manual:     List[Dict] = field(default_factory=list)
    holdings_normalized: List[Dict] = field(default_factory=list)
    active_product_type: str  = "קרנות השתלמות"

    # Snapshot layer
    current_snapshot:    Optional[Dict] = None
    current_total:       float = 0.0
    proposed_snapshot:   Optional[Dict] = None

    # Optimization layer
    selected_alt:        Optional[str]  = None
    selected_row:        Optional[Dict] = None
    optimizer_targets:   Dict = field(default_factory=dict)
    planned_changes:     List[Dict] = field(default_factory=list)

    # Before/After package
    before_snapshot:     Optional[Dict] = None
    after_snapshot:      Optional[Dict] = None
    delta_allocations:   Dict = field(default_factory=dict)
    selected_actions:    List[Dict] = field(default_factory=list)
    assumptions:         List[str]  = field(default_factory=list)
    missing_data_notes:  List[str]  = field(default_factory=list)

    # AI layer
    ai_review:           Optional[AIReview] = None

    # Export
    export_payload:      Optional[Dict] = None

    # Validation
    validation:          ValidationFlags = field(default_factory=ValidationFlags)

    @property
    def all_holdings(self) -> List[Dict]:
        if self.holdings_normalized:
            return self.holdings_normalized
        return self.holdings_imported + self.holdings_manual

    def mark_step_done(self, step: int) -> None:
        self.step_done[step] = True
        if step == self.current_step and step < STEP_EXPORT:
            self.current_step = step + 1

    def next_incomplete_step(self) -> Optional[int]:
        for s in range(1,6):
            if not self.step_done.get(s,False): return s
        return None

    def completion_pct(self) -> int:
        return int(sum(1 for v in self.step_done.values() if v) / 5 * 100)

    def is_ready_for_export(self) -> bool:
        return bool(self.all_holdings and
                    (self.current_snapshot or self.before_snapshot) and
                    (self.selected_alt or self.planned_changes))

    def has_before_after(self) -> bool:
        return bool(self.before_snapshot and self.after_snapshot)
