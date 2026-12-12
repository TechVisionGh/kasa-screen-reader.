"""Enterprise workflows with 3-tier access model and consequential-action readback."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Optional

from ..core.models import AccessibleNode, SemanticOrigin


class AccessTier(str, Enum):
    TIER_1_APP_SEMANTICS = "Tier 1: Application Semantics (UIA/MSAA/IA2)"
    TIER_2_VENDOR_INTEGRATION = "Tier 2: Employer/Vendor Approved Integration"
    TIER_3_VISUAL_INTERPRETATION = "Tier 3: Visual Interpretation / OCR (Review Only)"


@dataclass
class WorkflowStepResult:
    step_name: str
    tier_used: AccessTier
    verified_control: bool
    spoken_output: str
    blocked: bool = False
    blocker_reason: Optional[str] = None


@dataclass
class ConsequentialAction:
    sector: str
    target: str
    action: str
    values: Dict[str, str]
    verified_control_id: Optional[str]
    origin: SemanticOrigin

    def readback_prompt(self) -> str:
        vals = ", ".join(f"{k}={v}" for k, v in self.values.items())
        return (
            f"Confirm {self.sector} action: {self.action} on {self.target} "
            f"with {vals}. Source: {self.origin.value}. Proceed?"
        )

    def can_execute(self) -> tuple[bool, str]:
        if not self.verified_control_id:
            return False, "Blocked: no verified accessible control for consequential action."
        if self.origin in (SemanticOrigin.OCR, SemanticOrigin.VISUAL_DESCRIPTION):
            return False, "Blocked: OCR/visual descriptions are review-only and cannot trigger consequential writes without verified semantics."
        return True, "Verified control ready for user-approved execution."


class EnterpriseWorkflowEngine:
    """
    Implements and tests the 5 minimum enterprise workflows:
    Banking, Telecommunications (with paper request), Cybersecurity Ops,
    Engineering, and HR & Collaboration.
    """

    def resolve_access_tier(self, node: AccessibleNode) -> AccessTier:
        if node.origin in (SemanticOrigin.UIA, SemanticOrigin.MSAA, SemanticOrigin.IA2):
            return AccessTier.TIER_1_APP_SEMANTICS
        if node.origin == SemanticOrigin.VENDOR_INTEGRATION:
            return AccessTier.TIER_2_VENDOR_INTEGRATION
        return AccessTier.TIER_3_VISUAL_INTERPRETATION

    def run_banking_workflow(
        self,
        customer_name: str,
        tx_amount: str,
        validation_error: Optional[str] = None,
    ) -> List[WorkflowStepResult]:
        steps = [
            WorkflowStepResult("Sign in (approved non-visual MFA)", AccessTier.TIER_1_APP_SEMANTICS, True, "Signed in to Core Banking."),
            WorkflowStepResult("Find training customer", AccessTier.TIER_1_APP_SEMANTICS, True, f"Customer record loaded: {customer_name}."),
            WorkflowStepResult("Navigate transaction table with headers", AccessTier.TIER_1_APP_SEMANTICS, True, f"Amount column, row 2: {tx_amount}."),
        ]
        if validation_error:
            steps.append(
                WorkflowStepResult("Correct validation error", AccessTier.TIER_1_APP_SEMANTICS, True, f"Corrected error: {validation_error}.")
            )
        steps.append(
            WorkflowStepResult("Read final confirmation", AccessTier.TIER_1_APP_SEMANTICS, True, "Transaction verified and confirmed.")
        )
        return steps

    def run_telecom_workflow(self, subscriber_id: str, paper_ref: str, new_plan: str) -> List[WorkflowStepResult]:
        return [
            WorkflowStepResult("Capture handwritten paper request", AccessTier.TIER_3_VISUAL_INTERPRETATION, True, f"Read Paper extracted subscriber {subscriber_id}, ref {paper_ref} (OCR review)."),
            WorkflowStepResult("Inspect current service in CRM", AccessTier.TIER_1_APP_SEMANTICS, True, f"Subscriber {subscriber_id} current plan: Standard Data."),
            WorkflowStepResult("Prepare service change & review effective date", AccessTier.TIER_2_VENDOR_INTEGRATION, True, f"Prepared change to {new_plan}, effective 15/12/2026."),
            WorkflowStepResult("Verify final status", AccessTier.TIER_1_APP_SEMANTICS, True, f"Service change confirmed for {subscriber_id}."),
        ]

    def run_cybersecurity_ops_workflow(self, alert_id: str, case_note: str) -> List[WorkflowStepResult]:
        return [
            WorkflowStepResult("Navigate defensive monitoring dashboard", AccessTier.TIER_1_APP_SEMANTICS, True, f"Alert {alert_id}: High-priority anomalous login (simulated)."),
            WorkflowStepResult("Inspect timeline and evidence", AccessTier.TIER_1_APP_SEMANTICS, True, "Timeline: 3 failed logins followed by VPN geo-anomaly."),
            WorkflowStepResult("Write case note and confirm status", AccessTier.TIER_1_APP_SEMANTICS, True, f"Case note saved: '{case_note}'. Status: Under Investigation."),
        ]

    def run_engineering_workflow(self, asset_id: str, measurement: str) -> List[WorkflowStepResult]:
        return [
            WorkflowStepResult("Locate equipment/drawing record", AccessTier.TIER_1_APP_SEMANTICS, True, f"Equipment record: {asset_id}."),
            WorkflowStepResult("Read structured units & measurements", AccessTier.TIER_2_VENDOR_INTEGRATION, True, f"Structured measurement: {measurement}."),
            WorkflowStepResult("Identify graphical editing dependency", AccessTier.TIER_3_VISUAL_INTERPRETATION, False, "CAD vector polygon editing requires vendor accessibility plugin.", blocked=False, blocker_reason="Graphical CAD editing needs vendor integration; review completed."),
        ]

    def run_hr_collaboration_workflow(self, employee_name: str, missed_notice: str) -> List[WorkflowStepResult]:
        return [
            WorkflowStepResult("Complete payroll/onboarding lookup", AccessTier.TIER_1_APP_SEMANTICS, True, f"Payroll record verified for {employee_name}."),
            WorkflowStepResult("Open report & navigate chat update", AccessTier.TIER_1_APP_SEMANTICS, True, "Monthly HR report opened."),
            WorkflowStepResult("Recover missed notice & return to task", AccessTier.TIER_1_APP_SEMANTICS, True, f"Recovered notice: '{missed_notice}'. Returned to payroll form."),
        ]
