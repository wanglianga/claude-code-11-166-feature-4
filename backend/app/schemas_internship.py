"""Pydantic request models for the internship intake & intervention module."""
from __future__ import annotations

from pydantic import BaseModel, Field


class AttachmentIn(BaseModel):
    visibility: str  # college_private / company_visible
    title: str = ""
    content: str = ""


class ReportIn(BaseModel):
    week_no: int = Field(default=1, ge=1)
    summary: str = ""
    task_change: bool = False
    no_mentor: bool = False
    stopwork: bool = False
    need_coordination: bool = False
    reported_task_text: str | None = None
    severity: str = "normal"            # normal / serious
    escalation_reason: str | None = None
    event_id: int | None = None         # attach to an existing open event
    merge_with_report_id: int | None = None
    credit_item_code: str | None = None
    attachments: list[AttachmentIn] = Field(default_factory=list)


class WithdrawIn(BaseModel):
    reason: str


class CollaboratorIn(BaseModel):
    user_id: int


class ContactIn(BaseModel):
    detail: str


class VerifyIn(BaseModel):
    approved_fact: str
    actual_change: str
    conclusion: str


class MeasureIn(BaseModel):
    measure: str
    responsible_person: str
    next_review_point: str


class ReviewIn(BaseModel):
    finding: str


class HandoverIn(BaseModel):
    event_id: int
    to_counselor_id: int
    reason: str
    measures_done: str
    unverified_facts: str
    next_review_point: str


class HandoverRespondIn(BaseModel):
    accept: bool
    note: str = ""


class EscalateIn(BaseModel):
    reason: str


class EscalationAcceptIn(BaseModel):
    note: str


class MergeIn(BaseModel):
    target_event_id: int
    source_event_id: int


class ConfirmRequestIn(BaseModel):
    measure_summary: str


class ConfirmRespondIn(BaseModel):
    accept: bool
    note: str = ""


class CloseIn(BaseModel):
    note: str


class CompanyFactIn(BaseModel):
    task_fact: str
    claim: str


class ContactReplaceIn(BaseModel):
    company_id: int
    name: str
    phone: str
    note: str = ""


class QualificationIn(BaseModel):
    counselor_id: int
    qualified: bool
    note: str = ""


class ReassignIn(BaseModel):
    event_id: int
    to_counselor_id: int
    reason: str
    measures_done: str = ""
    unverified_facts: str = ""
    next_review_point: str = ""


class CreditReviewIn(BaseModel):
    note: str


class ClockAdvanceIn(BaseModel):
    minutes: int = Field(ge=0)


class ModeIn(BaseModel):
    mode: str  # fixed / pool
