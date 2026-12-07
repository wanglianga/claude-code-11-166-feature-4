"""ORM models for the degree audit application.

Domain rules encoded here:
- Courses have a stable code; same name with different code is a different course.
- Credits are integer *half-credits* (half_credits column); 1 credit = 2 half credits.
- Grade facts are one of passed / failed / in_progress / unknown.
- The chosen cross-requirement recognition protocol is the *candidate route*:
  requirement reviewers grant CONDITIONAL approvals on explicit course sets;
  the registrar formalises one whole allocation at a time, at which point every
  course receives an exclusive formal usage for exactly one requirement.
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base

def utcnow() -> datetime:
    return datetime.now(timezone.utc)


# --------------------------------------------------------------------------- #
# Identity / org
# --------------------------------------------------------------------------- #
class Department(Base):
    __tablename__ = "departments"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    code: Mapped[str] = mapped_column(String(20), unique=True)


class User(Base):
    """Local account. Roles: student / counselor / college_admin /
    requirement_reviewer / registrar."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(60), unique=True, index=True)
    password: Mapped[str] = mapped_column(String(120))  # local demo accounts, plaintext by design
    display_name: Mapped[str] = mapped_column(String(120))
    role: Mapped[str] = mapped_column(String(40))
    # Local accounts can be deactivated (counselor loses qualification, company
    # contact replaced). A deactivated account can never close a pending case.
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    department_id: Mapped[int | None] = mapped_column(ForeignKey("departments.id"))
    # For reviewers: which requirement tree node they own
    reviewer_node_id: Mapped[int | None] = mapped_column(ForeignKey("requirement_nodes.id"))
    # For students: which program version applies
    program_id: Mapped[int | None] = mapped_column(ForeignKey("programs.id"))
    # For company-role accounts: which company contact this login belongs to.
    contact_id: Mapped[int | None] = mapped_column(
        ForeignKey("intern_company_contacts.id")
    )

    department: Mapped[Department | None] = relationship()


# --------------------------------------------------------------------------- #
# Catalog / programs / requirement tree
# --------------------------------------------------------------------------- #
class Course(Base):
    __tablename__ = "courses"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(30), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(160))
    half_credits: Mapped[int] = mapped_column(Integer)  # integer half-credits
    department_id: Mapped[int | None] = mapped_column(ForeignKey("departments.id"))


class Program(Base):
    """A training program version maintained by the college."""

    __tablename__ = "programs"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(160))
    version: Mapped[str] = mapped_column(String(40))
    department_id: Mapped[int] = mapped_column(ForeignKey("departments.id"))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    nodes: Mapped[list["RequirementNode"]] = relationship(
        back_populates="program", cascade="all, delete-orphan"
    )

    __table_args__ = (UniqueConstraint("name", "version", name="uq_program_version"),)


class RequirementNode(Base):
    """Controlled requirement tree.

    node_type:
      - all:      every child must be satisfied
      - at_least: at least ``min_groups`` child sub-groups satisfied
      - credits:  accepted courses must total >= min_half_credits half credits
      - leaf:     acceptance is driven by allowed course codes / substitutions
    """

    __tablename__ = "requirement_nodes"

    id: Mapped[int] = mapped_column(primary_key=True)
    program_id: Mapped[int] = mapped_column(ForeignKey("programs.id"))
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("requirement_nodes.id"))
    code: Mapped[str] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(String(160))
    node_type: Mapped[str] = mapped_column(String(20))
    min_groups: Mapped[int | None] = mapped_column(Integer)
    min_half_credits: Mapped[int | None] = mapped_column(Integer)
    # leaf-only: comma separated allowed stable course codes
    allowed_course_codes: Mapped[str | None] = mapped_column(Text)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)

    program: Mapped[Program] = relationship(back_populates="nodes")
    children: Mapped[list["RequirementNode"]] = relationship(
        back_populates="parent",
        cascade="all, delete-orphan",
        order_by="RequirementNode.sort_order",
    )
    parent: Mapped["RequirementNode | None"] = relationship(
        back_populates="children", remote_side="RequirementNode.id"
    )

    __table_args__ = (
        UniqueConstraint("program_id", "code", name="uq_node_program_code"),
        CheckConstraint(
            "node_type in ('all','at_least','credits','leaf')", name="ck_node_type"
        ),
    )


# --------------------------------------------------------------------------- #
# Student grade facts
# --------------------------------------------------------------------------- #
class GradeFact(Base):
    """A grade fact for one student + one course code.

    Repeats are separate rows; the program rule says exactly one effective
    passing attempt counts. ``voided`` marks a fact whose basis was corrected
    (grade correction) after it had been relied upon.
    """

    __tablename__ = "grade_facts"

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    course_code: Mapped[str] = mapped_column(String(30), index=True)
    status: Mapped[str] = mapped_column(String(20))  # passed / failed / in_progress / unknown
    half_credits: Mapped[int] = mapped_column(Integer)
    attempt: Mapped[int] = mapped_column(Integer, default=1)
    term: Mapped[str] = mapped_column(String(20))
    recorded_day: Mapped[int] = mapped_column(Integer, default=0)  # demo day index
    voided: Mapped[bool] = mapped_column(Boolean, default=False)
    note: Mapped[str | None] = mapped_column(String(200))

    __table_args__ = (
        # Only one *live* fact per (student, course, attempt); voided rows are
        # retained as history and may share the attempt number.
        Index(
            "uq_grade_attempt_live",
            "student_id", "course_code", "attempt",
            unique=True,
            sqlite_where=text("voided = 0"),
        ),
        CheckConstraint(
            "status in ('passed','failed','in_progress','unknown')", name="ck_grade_status"
        ),
    )


# --------------------------------------------------------------------------- #
# Substitutions / exemptions (per-student, per-program, per-target requirement)
# --------------------------------------------------------------------------- #
class Substitution(Base):
    """Approved substitution: this student may use ``source_course_code`` for
    ``target_node_code`` under ``program_id``. Name similarity is never enough.
    """

    __tablename__ = "substitutions"

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    program_id: Mapped[int] = mapped_column(ForeignKey("programs.id"))
    target_node_code: Mapped[str] = mapped_column(String(40))
    source_course_code: Mapped[str] = mapped_column(String(30))
    status: Mapped[str] = mapped_column(String(20), default="approved")  # approved / revoked
    created_day: Mapped[int] = mapped_column(Integer, default=0)
    revoked_day: Mapped[int | None] = mapped_column(Integer)
    reason: Mapped[str | None] = mapped_column(String(200))


class Exemption(Base):
    """Approved exemption of a *required item* (a leaf). It removes the
    requirement to satisfy that item but grants NO credits."""

    __tablename__ = "exemptions"

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    program_id: Mapped[int] = mapped_column(ForeignKey("programs.id"))
    node_code: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(20), default="approved")
    created_day: Mapped[int] = mapped_column(Integer, default=0)
    revoked_day: Mapped[int | None] = mapped_column(Integer)
    reason: Mapped[str | None] = mapped_column(String(200))


# --------------------------------------------------------------------------- #
# Classification candidates & conditional approvals (candidate route)
# --------------------------------------------------------------------------- #
class ClassificationCandidate(Base):
    """A concrete proposal by student or counselor: use a specific course for
    a specific requirement leaf."""

    __tablename__ = "classification_candidates"

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    program_id: Mapped[int] = mapped_column(ForeignKey("programs.id"))
    node_code: Mapped[str] = mapped_column(String(40), index=True)
    course_code: Mapped[str] = mapped_column(String(30), index=True)
    status: Mapped[str] = mapped_column(String(30), default="proposed")
    # proposed / conditionally_approved / rejected / superseded / formalized
    submitted_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    submitted_day: Mapped[int] = mapped_column(Integer, default=0)
    decided_day: Mapped[int | None] = mapped_column(Integer)
    decided_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    decision_note: Mapped[str | None] = mapped_column(String(300))
    # Set when formalised inside a registrar review
    formal_review_id: Mapped[int | None] = mapped_column(ForeignKey("formal_reviews.id"))

    __table_args__ = (
        UniqueConstraint(
            "student_id", "program_id", "node_code", "course_code",
            name="uq_candidate_triple",
        ),
    )


class ConditionalApproval(Base):
    """Reviewer decision on an explicit course SET for a requirement node.

    Conditional = the set meets the node's own conditions, but no course is
    formally occupied until the registrar confirms a whole consistent
    allocation. Approvals are scoped to exactly the listed courses; they are
    not open-ended permission to swap in other courses later.
    """

    __tablename__ = "conditional_approvals"

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    program_id: Mapped[int] = mapped_column(ForeignKey("programs.id"))
    node_code: Mapped[str] = mapped_column(String(40), index=True)
    # comma separated course codes explicitly covered by this approval
    course_codes: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="active")  # active / withdrawn
    reviewer_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_day: Mapped[int] = mapped_column(Integer, default=0)
    withdrawn_day: Mapped[int | None] = mapped_column(Integer)
    note: Mapped[str | None] = mapped_column(String(300))


# --------------------------------------------------------------------------- #
# Formal whole reviews (registrar) & formal usages
# --------------------------------------------------------------------------- #
class FormalReview(Base):
    """The registrar's whole-program pre-audit. A review only becomes
    ``confirmed`` when the entire allocation is simultaneously satisfiable."""

    __tablename__ = "formal_reviews"

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    program_id: Mapped[int] = mapped_column(ForeignKey("programs.id"))
    status: Mapped[str] = mapped_column(String(30), default="draft")
    # draft / confirmed / issued_basis_void
    created_day: Mapped[int] = mapped_column(Integer, default=0)
    confirmed_day: Mapped[int | None] = mapped_column(Integer)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    # snapshot of the allocation: list of {node_code, course_code}
    allocation_json: Mapped[str | None] = mapped_column(Text)
    result_note: Mapped[str | None] = mapped_column(String(500))
    # set when a later basis correction voids the basis this review relied on
    basis_voided_day: Mapped[int | None] = mapped_column(Integer)

    usages: Mapped[list["FormalUsage"]] = relationship(
        back_populates="review", cascade="all, delete-orphan"
    )


class FormalUsage(Base):
    """Exclusive formal usage: within one degree's confirmed allocation a
    course code appears at most once."""

    __tablename__ = "formal_usages"

    id: Mapped[int] = mapped_column(primary_key=True)
    review_id: Mapped[int] = mapped_column(ForeignKey("formal_reviews.id"))
    student_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    program_id: Mapped[int] = mapped_column(ForeignKey("programs.id"))
    node_code: Mapped[str] = mapped_column(String(40))
    course_code: Mapped[str] = mapped_column(String(30))
    half_credits: Mapped[int] = mapped_column(Integer)

    review: Mapped[FormalReview] = relationship(back_populates="usages")

    __table_args__ = (
        UniqueConstraint(
            "student_id", "program_id", "course_code", name="uq_formal_one_use_per_course"
        ),
    )


# --------------------------------------------------------------------------- #
# Objections / corrections / audit trail
# --------------------------------------------------------------------------- #
class Objection(Base):
    """Student objection against an audit conclusion."""

    __tablename__ = "objections"

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    review_id: Mapped[int | None] = mapped_column(ForeignKey("formal_reviews.id"))
    content: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="open")  # open / answered
    created_day: Mapped[int] = mapped_column(Integer, default=0)
    answer: Mapped[str | None] = mapped_column(Text)
    answered_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))


class CorrectionTodo(Base):
    """Opened when grade correction / program change / substitution withdrawal
    undermines the basis of an unconfirmed review, or after a confirmed review
    (original allocation is preserved, a correction todo is opened)."""

    __tablename__ = "correction_todos"

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    review_id: Mapped[int | None] = mapped_column(ForeignKey("formal_reviews.id"))
    kind: Mapped[str] = mapped_column(String(40))
    # grade_correction / program_change / substitution_revoked / exemption_revoked
    detail: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="open")  # open / resolved
    created_day: Mapped[int] = mapped_column(Integer, default=0)
    resolved_day: Mapped[int | None] = mapped_column(Integer)
    resolved_note: Mapped[str | None] = mapped_column(String(300))


class AuditLog(Base):
    """Every request / approval / withdrawal / formal confirmation / correction
    is recorded here so the timeline can be compared truthfully."""

    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True)
    actor_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    day: Mapped[int] = mapped_column(Integer, default=0)
    action: Mapped[str] = mapped_column(String(80))
    detail: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


# =========================================================================== #
# Internship intake & risk intervention
#
# The college keeps the *approved* practice conditions (student, post, company
# contact, on-site mentor, period, allowed tasks). Students file structured
# weekly reports plus notes that are PRIVATE to the college. Companies only
# verify the task facts they are authorised to see and can never read a
# student's private notes. Counselors run an accountable intake -> verify ->
# negotiate -> review -> handover/escalation -> close loop driven by a simulated
# clock, so waiting / first-response / labour minutes are measured, never
# prefilled.
# ===========================================================================
class Company(Base):
    """A fictional company offering practice posts."""

    __tablename__ = "intern_companies"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(30), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(160))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class CompanyContact(Base):
    """A company-side contact. Replacing a contact deactivates the old one; the
    old contact never keeps visibility into student private attachments."""

    __tablename__ = "intern_company_contacts"

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("intern_companies.id"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    phone: Mapped[str] = mapped_column(String(40))  # fictional local number
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_day: Mapped[int] = mapped_column(Integer, default=0)
    replaced_day: Mapped[int | None] = mapped_column(Integer)
    note: Mapped[str | None] = mapped_column(String(200))


class InternshipApproval(Base):
    """The college-approved practice conditions for one student. This is the
    baseline the counselor compares the reported reality against."""

    __tablename__ = "intern_approvals"

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("intern_companies.id"))
    contact_id: Mapped[int] = mapped_column(ForeignKey("intern_company_contacts.id"))
    # Fixed (default) counselor for this student under the fixed-responsibility
    # organisation. Duty-pool mode ignores assignment and uses claims instead.
    fixed_counselor_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    position_title: Mapped[str] = mapped_column(String(160))
    mentor_name: Mapped[str] = mapped_column(String(80))   # on-site mentor
    mentor_contact: Mapped[str] = mapped_column(String(40))
    start_day: Mapped[int] = mapped_column(Integer)
    end_day: Mapped[int] = mapped_column(Integer)
    allowed_tasks: Mapped[str] = mapped_column(Text)       # one task per line
    status: Mapped[str] = mapped_column(String(20), default="approved")  # approved / withdrawn
    created_day: Mapped[int] = mapped_column(Integer, default=0)
    note: Mapped[str | None] = mapped_column(String(300))


class CounselorQualification(Base):
    """Whether a counselor is qualified to take intervention cases. A
    disqualified counselor cannot own new cases and must hand over open ones;
    deactivation never auto-closes their pending work."""

    __tablename__ = "intern_counselor_qualifications"

    id: Mapped[int] = mapped_column(primary_key=True)
    counselor_id: Mapped[int] = mapped_column(ForeignKey("users.id"), unique=True, index=True)
    is_qualified: Mapped[bool] = mapped_column(Boolean, default=True)
    qualified_from_minute: Mapped[int] = mapped_column(Integer, default=0)
    disqualified_minute: Mapped[int | None] = mapped_column(Integer)
    note: Mapped[str | None] = mapped_column(String(300))


class CaseAccessGrant(Base):
    """Per-case authorisation to read the case's necessary materials. Access is
    granted case by case — the system never opens a whole student record to
    make the duty pool convenient."""

    __tablename__ = "intern_case_access_grants"

    id: Mapped[int] = mapped_column(primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("intern_events.id"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    granted_minute: Mapped[int] = mapped_column(Integer, default=0)
    granted_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    revoked_minute: Mapped[int | None] = mapped_column(Integer)

    __table_args__ = (
        UniqueConstraint("event_id", "user_id", name="uq_case_access"),
    )


class InterventionEvent(Base):
    """One risk-intervention case. Ownership is explicit and continuous:
    fixed mode -> the student's fixed counselor; pool mode -> the counselor
    whose claim wins. A case is never left in an unowned list after touching."""

    __tablename__ = "intern_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("intern_companies.id"))
    approval_id: Mapped[int] = mapped_column(ForeignKey("intern_approvals.id"))
    title: Mapped[str] = mapped_column(String(200))
    # normal / serious
    severity: Mapped[str] = mapped_column(String(20), default="normal")
    # task_change / no_mentor / stopwork / coordination / other
    risk_category: Mapped[str] = mapped_column(String(30), default="other")
    # open / verifying / negotiating / monitoring / escalated /
    # awaiting_confirmation / closed / reopened
    status: Mapped[str] = mapped_column(String(30), default="open", index=True)
    responsibility_mode: Mapped[str] = mapped_column(String(20))  # fixed / pool
    current_owner_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True)
    created_minute: Mapped[int] = mapped_column(Integer, default=0)
    first_response_minute: Mapped[int | None] = mapped_column(Integer)
    closed_minute: Mapped[int | None] = mapped_column(Integer)
    close_note: Mapped[str | None] = mapped_column(Text)
    # Set when merged into another event (the surviving event keeps its own id).
    merged_into_id: Mapped[int | None] = mapped_column(ForeignKey("intern_events.id"))
    # Set on a follow-up event opened after the original was already closed.
    reopened_from_id: Mapped[int | None] = mapped_column(ForeignKey("intern_events.id"))
    escalated: Mapped[bool] = mapped_column(Boolean, default=False)
    # none / pending / accepted — the college desk's current acceptance state.
    transfer_status: Mapped[str] = mapped_column(String(20), default="none")
    latest_review_minute: Mapped[int | None] = mapped_column(Integer)


class WeeklyReport(Base):
    """A structured weekly report. It may open a new event or be attached to an
    existing one. Withdrawal keeps the report row and never erases measures the
    college already took."""

    __tablename__ = "intern_weekly_reports"

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    event_id: Mapped[int | None] = mapped_column(ForeignKey("intern_events.id"), index=True)
    week_no: Mapped[int] = mapped_column(Integer, default=1)
    filed_minute: Mapped[int] = mapped_column(Integer, default=0)
    summary: Mapped[str] = mapped_column(String(300))  # e.g. 本周正常
    task_change: Mapped[bool] = mapped_column(Boolean, default=False)
    no_mentor: Mapped[bool] = mapped_column(Boolean, default=False)
    stopwork: Mapped[bool] = mapped_column(Boolean, default=False)
    need_coordination: Mapped[bool] = mapped_column(Boolean, default=False)
    reported_task_text: Mapped[str | None] = mapped_column(Text)
    # submitted / withdrawn
    status: Mapped[str] = mapped_column(String(20), default="submitted")
    withdrawn_minute: Mapped[int | None] = mapped_column(Integer)
    withdraw_reason: Mapped[str | None] = mapped_column(String(300))


class ReportAttachment(Base):
    """Evidence attached to a weekly report.

    visibility:
      - college_private: only the student + authorised college staff. The
        company can never read it.
      - company_visible: a task fact the company is allowed to verify.
    """

    __tablename__ = "intern_report_attachments"

    id: Mapped[int] = mapped_column(primary_key=True)
    report_id: Mapped[int] = mapped_column(ForeignKey("intern_weekly_reports.id"), index=True)
    author_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    visibility: Mapped[str] = mapped_column(String(20))  # college_private / company_visible
    title: Mapped[str] = mapped_column(String(200))
    content: Mapped[str] = mapped_column(Text)
    filed_minute: Mapped[int] = mapped_column(Integer, default=0)
    # text note in this demo; filename slot kept for completeness
    attachment_type: Mapped[str] = mapped_column(String(20), default="text")

    __table_args__ = (
        CheckConstraint(
            "visibility in ('college_private','company_visible')",
            name="ck_attachment_visibility",
        ),
    )


class InterventionRecord(Base):
    """The truthful business timeline of a case: who did what, at which
    simulated minute, under which ownership. Reconstructable after the fact."""

    __tablename__ = "intern_records"

    id: Mapped[int] = mapped_column(primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("intern_events.id"), index=True)
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    minute: Mapped[int] = mapped_column(Integer, default=0)
    # report / claim / contact / verify / negotiate / measure / review /
    # handover / handover_accept / handover_reject / escalate / transfer_accept /
    # confirm_request / student_confirm / student_reject / close / reopen /
    # merge / withdraw / company_fact / credit_hint / credit_review
    kind: Mapped[str] = mapped_column(String(40))
    detail: Mapped[str] = mapped_column(Text)
    owner_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))


class Handover(Base):
    """A responsibility handover. It lists measures already taken, facts still
    unverified and the next review point. Until the receiver accepts, the old
    owner remains accountable; the case is never bounced to an unowned list."""

    __tablename__ = "intern_handovers"

    id: Mapped[int] = mapped_column(primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("intern_events.id"), index=True)
    from_counselor_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    to_counselor_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    # pending / accepted / rejected / cancelled
    status: Mapped[str] = mapped_column(String(20), default="pending")
    created_minute: Mapped[int] = mapped_column(Integer)
    accepted_minute: Mapped[int | None] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(String(300))  # e.g. 请假 / 失去资格
    measures_done: Mapped[str] = mapped_column(Text)
    unverified_facts: Mapped[str] = mapped_column(Text)
    next_review_point: Mapped[str] = mapped_column(String(300))


class Escalation(Base):
    """Predefined college handling flow for serious risk. An automatic receipt
    only means 'received'; it is never treated as the problem being solved."""

    __tablename__ = "intern_escalations"

    id: Mapped[int] = mapped_column(primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("intern_events.id"), index=True)
    created_minute: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(Text)
    target_desk: Mapped[str] = mapped_column(String(120))
    # received / processing / resolved
    status: Mapped[str] = mapped_column(String(20), default="received")
    accepted_minute: Mapped[int | None] = mapped_column(Integer)
    handler_note: Mapped[str | None] = mapped_column(Text)


class WorkSession(Base):
    """Simulated-clock labour actually spent on a case. Pool mode adds a
    background-reading session before handling; fixed mode does not. Metrics are
    derived from these rows, never assumed."""

    __tablename__ = "intern_work_sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("intern_events.id"), index=True)
    counselor_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    kind: Mapped[str] = mapped_column(String(20))  # read_background / handle
    start_minute: Mapped[int] = mapped_column(Integer)
    end_minute: Mapped[int] = mapped_column(Integer)
    minutes: Mapped[int] = mapped_column(Integer)
    note: Mapped[str | None] = mapped_column(String(200))


class StudentConfirmation(Base):
    """Closing requires the student's confirmation of the verifiable measures.
    No reply stays pending; a rejected solution records the disagreement and the
    case keeps being coordinated."""

    __tablename__ = "intern_student_confirmations"

    id: Mapped[int] = mapped_column(primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("intern_events.id"), index=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    requested_minute: Mapped[int] = mapped_column(Integer)
    # pending / confirmed / rejected
    status: Mapped[str] = mapped_column(String(20), default="pending")
    measure_summary: Mapped[str] = mapped_column(Text)
    response_minute: Mapped[int | None] = mapped_column(Integer)
    student_note: Mapped[str | None] = mapped_column(Text)


class CreditReviewHint(Base):
    """When a substantive task change may affect a main-task pre-review, the
    system only raises a concrete hint for a course/practice item. The college
    separately reviews real outcomes; no credit is deducted automatically and a
    complainant is never marked as failing. Historical formal pre-reviews stand."""

    __tablename__ = "intern_credit_hints"

    id: Mapped[int] = mapped_column(primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("intern_events.id"), index=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    item_code: Mapped[str] = mapped_column(String(40))
    reason: Mapped[str] = mapped_column(String(300))
    created_minute: Mapped[int] = mapped_column(Integer)
    # pending / college_reviewed
    status: Mapped[str] = mapped_column(String(20), default="pending")
    review_note: Mapped[str | None] = mapped_column(String(300))


class CompanyFactVerification(Base):
    """A company-side, contact-scoped statement about an allowed task fact. It
    cannot confirm on the student's behalf that practice conditions are
    restored, and it never references private attachments."""

    __tablename__ = "intern_company_facts"

    id: Mapped[int] = mapped_column(primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("intern_events.id"), index=True)
    contact_id: Mapped[int] = mapped_column(ForeignKey("intern_company_contacts.id"))
    company_id: Mapped[int] = mapped_column(ForeignKey("intern_companies.id"))
    minute: Mapped[int] = mapped_column(Integer)
    task_fact: Mapped[str] = mapped_column(String(300))
    claim: Mapped[str] = mapped_column(String(300))  # e.g. 企业称问题已解决
    acknowledged: Mapped[bool] = mapped_column(Boolean, default=False)


class Setting(Base):
    """Key/value runtime settings (simulated clock, responsibility organisation,
    SLA). Stored so the clock advances persistently across requests."""

    __tablename__ = "intern_settings"

    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    value: Mapped[str] = mapped_column(String(300))
