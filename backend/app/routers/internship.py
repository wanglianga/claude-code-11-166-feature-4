"""Internship intake & risk-intervention routes.

Visibility is enforced at the service layer and re-checked here:
  - students file structured reports + college-private notes and only see their
    own cases;
  - company contacts only ever read company-visible task facts for their own
    company and can never see a private note or confirm on a student's behalf;
  - counselors act only on cases they own or were granted per-case access to;
  - college admins run the predefined serious-risk desk, contact replacement,
    qualification changes and the separate credit-hint review.
"""
from __future__ import annotations

import functools

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import current_user, require_roles
from ..database import get_db
from ..models import (
    Company,
    CompanyContact,
    CounselorQualification,
    CreditReviewHint,
    Escalation,
    Handover,
    InternshipApproval,
    User,
    WeeklyReport,
)
from ..schemas_internship import (
    ClockAdvanceIn,
    CollaboratorIn,
    CompanyFactIn,
    ConfirmRequestIn,
    ConfirmRespondIn,
    ContactIn,
    ContactReplaceIn,
    CloseIn,
    CreditReviewIn,
    EscalateIn,
    EscalationAcceptIn,
    HandoverIn,
    HandoverRespondIn,
    MeasureIn,
    MergeIn,
    ModeIn,
    QualificationIn,
    ReassignIn,
    ReportIn,
    ReviewIn,
    VerifyIn,
    WithdrawIn,
)
from ..services import clock as clk
from ..services import intervention as iv

router = APIRouter(prefix="/api/internship", tags=["internship"])

COUNSELOR_UP = ("counselor", "college_admin")


def guarded(fn):
    """Map domain errors onto HTTP status codes instead of leaking 500s."""

    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except iv.ConflictError as exc:
            raise HTTPException(409, str(exc))
        except PermissionError as exc:
            raise HTTPException(403, str(exc))
        except ValueError as exc:
            raise HTTPException(400, str(exc))

    return wrapper


# --------------------------------------------------------------------------- #
# Clock / mode / metrics
# --------------------------------------------------------------------------- #
@router.get("/clock")
def get_clock(db: Session = Depends(get_db), _: User = Depends(current_user)):
    return {
        "minute": clk.now_minute(db),
        "mode": clk.responsibility_mode(db),
        "sla_minutes": clk.sla_minutes(db),
        "read_minutes": clk.read_minutes(db),
        "handle_minutes": clk.handle_minutes(db),
    }


@router.post("/clock/advance")
@guarded
def advance_clock(body: ClockAdvanceIn, db: Session = Depends(get_db),
                  _: User = Depends(require_roles("college_admin"))):
    minute = clk.advance(db, body.minutes)
    db.commit()
    return {"minute": minute}


@router.post("/mode")
@guarded
def set_mode(body: ModeIn, db: Session = Depends(get_db),
             _: User = Depends(require_roles("college_admin"))):
    clk.set_responsibility_mode(db, body.mode)
    db.commit()
    return {"mode": body.mode}


@router.get("/metrics")
def metrics(db: Session = Depends(get_db),
            _: User = Depends(require_roles("counselor", "college_admin"))):
    return iv.case_metrics(db)


# --------------------------------------------------------------------------- #
# Directory
# --------------------------------------------------------------------------- #
@router.get("/approvals")
def list_approvals(db: Session = Depends(get_db), actor: User = Depends(current_user)):
    stmt = select(InternshipApproval).order_by(InternshipApproval.id)
    if actor.role == "student":
        stmt = stmt.where(InternshipApproval.student_id == actor.id)
    elif actor.role == "company":
        contact = db.get(CompanyContact, actor.contact_id) if actor.contact_id else None
        if contact is None:
            return []
        stmt = stmt.where(InternshipApproval.company_id == contact.company_id)
    rows = db.scalars(stmt).all()
    out = []
    for a in rows:
        company = db.get(Company, a.company_id)
        contact = db.get(CompanyContact, a.contact_id)
        fixed = db.get(User, a.fixed_counselor_id)
        out.append({
            "id": a.id, "student_id": a.student_id, "company_id": a.company_id,
            "company_name": company.name if company else "",
            "contact_name": contact.name if contact else "",
            "contact_phone": contact.phone if contact else "",
            "fixed_counselor_id": a.fixed_counselor_id,
            "fixed_counselor_name": fixed.display_name if fixed else "",
            "position_title": a.position_title, "mentor_name": a.mentor_name,
            "mentor_contact": a.mentor_contact, "start_day": a.start_day,
            "end_day": a.end_day, "allowed_tasks": a.allowed_tasks, "status": a.status,
        })
    return out


@router.get("/companies")
def list_companies(db: Session = Depends(get_db),
                   _: User = Depends(require_roles("counselor", "college_admin", "student"))):
    rows = db.scalars(select(Company).order_by(Company.id)).all()
    return [{"id": c.id, "code": c.code, "name": c.name, "is_active": c.is_active} for c in rows]


@router.get("/counselors")
def list_counselors(db: Session = Depends(get_db),
                    _: User = Depends(require_roles("counselor", "college_admin"))):
    users = db.scalars(select(User).where(User.role == "counselor")).all()
    out = []
    for u in users:
        q = db.scalars(
            select(CounselorQualification)
            .where(CounselorQualification.counselor_id == u.id)
        ).first()
        out.append({
            "id": u.id, "display_name": u.display_name, "username": u.username,
            "is_active": u.is_active,
            "is_qualified": q.is_qualified if q else False,
            "disqualified_minute": q.disqualified_minute if q else None,
            "note": q.note if q else None,
        })
    return out


# --------------------------------------------------------------------------- #
# Student: report / withdraw / confirm
# --------------------------------------------------------------------------- #
@router.post("/reports")
@guarded
def file_report(body: ReportIn, db: Session = Depends(get_db),
                actor: User = Depends(require_roles("student"))):
    event, report = iv.file_report(db, actor, body.model_dump())
    db.commit()
    return {"event_id": event.id, "report_id": report.id, "event_status": event.status}


@router.get("/my-reports")
def my_reports(db: Session = Depends(get_db), actor: User = Depends(require_roles("student"))):
    rows = db.scalars(
        select(WeeklyReport).where(WeeklyReport.student_id == actor.id)
        .order_by(WeeklyReport.id.desc())
    ).all()
    return [
        {"id": r.id, "event_id": r.event_id, "week_no": r.week_no,
         "filed_minute": r.filed_minute, "summary": r.summary,
         "task_change": r.task_change, "no_mentor": r.no_mentor,
         "stopwork": r.stopwork, "need_coordination": r.need_coordination,
         "reported_task_text": r.reported_task_text, "status": r.status,
         "withdraw_reason": r.withdraw_reason}
        for r in rows
    ]


@router.post("/reports/{report_id}/withdraw")
@guarded
def withdraw_report(report_id: int, body: WithdrawIn, db: Session = Depends(get_db),
                    actor: User = Depends(require_roles("student"))):
    report = iv.withdraw_report(db, actor, report_id, body.reason)
    db.commit()
    return {"id": report.id, "status": report.status}


@router.post("/confirmations/{confirmation_id}/respond")
@guarded
def respond_confirmation(confirmation_id: int, body: ConfirmRespondIn,
                         db: Session = Depends(get_db),
                         actor: User = Depends(require_roles("student"))):
    conf = iv.respond_confirmation(db, actor, confirmation_id, body.accept, body.note)
    db.commit()
    return {"id": conf.id, "status": conf.status}


# --------------------------------------------------------------------------- #
# Cases: list / detail / todos
# --------------------------------------------------------------------------- #
@router.get("/events")
def list_events(db: Session = Depends(get_db), actor: User = Depends(current_user)):
    return iv.list_events(db, actor)


@router.get("/events/{event_id}")
@guarded
def event_detail(event_id: int, db: Session = Depends(get_db),
                 actor: User = Depends(current_user)):
    from ..models import InterventionEvent
    event = db.get(InterventionEvent, event_id)
    if event is None:
        raise HTTPException(404, "事件不存在")
    return iv.event_detail(db, actor, event)


@router.get("/todos")
def my_todos(db: Session = Depends(get_db), actor: User = Depends(require_roles("counselor"))):
    from ..models import InterventionEvent
    events = db.scalars(
        select(InterventionEvent).where(InterventionEvent.merged_into_id.is_(None))
    ).all()
    owned, claimable, incoming_handover = [], [], []
    for e in events:
        if e.status == "closed":
            continue
        if e.current_owner_id == actor.id:
            owned.append(e.id)
        elif e.responsibility_mode == "pool" and e.current_owner_id is None and \
                iv._has_private_access(db, actor, e):
            # Qualified pool counselors hold a per-case grant -> can claim.
            claimable.append(e.id)
    handovers = db.scalars(
        select(Handover).where(
            Handover.to_counselor_id == actor.id, Handover.status == "pending"
        )
    ).all()
    incoming_handover = [
        {"handover_id": h.id, "event_id": h.event_id, "reason": h.reason,
         "from_counselor_id": h.from_counselor_id}
        for h in handovers
    ]
    return {"owned_event_ids": owned, "claimable_event_ids": claimable,
            "incoming_handovers": incoming_handover}


# --------------------------------------------------------------------------- #
# Counselor: claim / collaborate / handle / handover / merge / close
# --------------------------------------------------------------------------- #
@router.post("/events/{event_id}/claim")
@guarded
def claim(event_id: int, db: Session = Depends(get_db),
          actor: User = Depends(require_roles("counselor"))):
    event = iv.claim_event(db, actor, event_id)
    db.commit()
    return {"event_id": event.id, "owner_id": event.current_owner_id, "status": event.status}


@router.post("/events/{event_id}/collaborator")
@guarded
def add_collaborator(event_id: int, body: CollaboratorIn, db: Session = Depends(get_db),
                     actor: User = Depends(require_roles("counselor"))):
    iv.grant_collaborator(db, actor, event_id, body.user_id)
    db.commit()
    return {"ok": True}


@router.post("/events/{event_id}/contact")
@guarded
def add_contact(event_id: int, body: ContactIn, db: Session = Depends(get_db),
                actor: User = Depends(require_roles("counselor"))):
    event = iv.record_contact(db, actor, event_id, body.detail)
    db.commit()
    return {"event_id": event.id, "status": event.status}


@router.post("/events/{event_id}/verify")
@guarded
def verify(event_id: int, body: VerifyIn, db: Session = Depends(get_db),
           actor: User = Depends(require_roles("counselor"))):
    event = iv.record_verification(db, actor, event_id, body.approved_fact,
                                   body.actual_change, body.conclusion)
    db.commit()
    return {"event_id": event.id, "status": event.status}


@router.post("/events/{event_id}/measure")
@guarded
def measure(event_id: int, body: MeasureIn, db: Session = Depends(get_db),
            actor: User = Depends(require_roles("counselor"))):
    event = iv.record_measure(db, actor, event_id, body.measure,
                              body.responsible_person, body.next_review_point)
    db.commit()
    return {"event_id": event.id, "status": event.status}


@router.post("/events/{event_id}/review")
@guarded
def review(event_id: int, body: ReviewIn, db: Session = Depends(get_db),
           actor: User = Depends(require_roles("counselor"))):
    event = iv.record_review(db, actor, event_id, body.finding)
    db.commit()
    return {"event_id": event.id, "status": event.status}


@router.post("/handovers")
@guarded
def create_handover(body: HandoverIn, db: Session = Depends(get_db),
                    actor: User = Depends(require_roles("counselor"))):
    h = iv.create_handover(
        db, actor, body.event_id, body.to_counselor_id,
        body.reason, body.measures_done, body.unverified_facts, body.next_review_point,
    )
    db.commit()
    return {"handover_id": h.id, "status": h.status}


@router.post("/handovers/{handover_id}/respond")
@guarded
def respond_handover(handover_id: int, body: HandoverRespondIn, db: Session = Depends(get_db),
                     actor: User = Depends(require_roles("counselor"))):
    h = iv.respond_handover(db, actor, handover_id, body.accept, body.note)
    db.commit()
    return {"handover_id": h.id, "status": h.status}


@router.post("/merge")
@guarded
def merge(body: MergeIn, db: Session = Depends(get_db),
          actor: User = Depends(require_roles("counselor", "college_admin"))):
    target = iv.merge_events(db, actor, body.target_event_id, body.source_event_id)
    db.commit()
    return {"target_event_id": target.id}


@router.post("/events/{event_id}/escalate")
@guarded
def escalate(event_id: int, body: EscalateIn, db: Session = Depends(get_db),
             actor: User = Depends(require_roles("counselor", "college_admin"))):
    esc = iv.escalate(db, actor, event_id, body.reason)
    db.commit()
    return {"escalation_id": esc.id, "status": esc.status, "transfer_status": "pending"}


@router.post("/events/{event_id}/request-confirmation")
@guarded
def request_confirmation(event_id: int, body: ConfirmRequestIn, db: Session = Depends(get_db),
                         actor: User = Depends(require_roles("counselor"))):
    conf = iv.request_confirmation(db, actor, event_id, body.measure_summary)
    db.commit()
    return {"confirmation_id": conf.id, "status": conf.status}


@router.post("/events/{event_id}/close")
@guarded
def close(event_id: int, body: CloseIn, db: Session = Depends(get_db),
          actor: User = Depends(require_roles("counselor"))):
    event = iv.close_event(db, actor, event_id, body.note)
    db.commit()
    return {"event_id": event.id, "status": event.status, "closed_minute": event.closed_minute}


# --------------------------------------------------------------------------- #
# Company: restricted facts only
# --------------------------------------------------------------------------- #
@router.post("/company/events/{event_id}/facts")
@guarded
def company_fact(event_id: int, body: CompanyFactIn, db: Session = Depends(get_db),
                 actor: User = Depends(require_roles("company"))):
    fact = iv.add_company_fact(db, actor, event_id, body.task_fact, body.claim)
    db.commit()
    return {"fact_id": fact.id, "acknowledged": fact.acknowledged}


# --------------------------------------------------------------------------- #
# College admin desk
# --------------------------------------------------------------------------- #
@router.get("/escalations")
def list_escalations(db: Session = Depends(get_db),
                     _: User = Depends(require_roles("counselor", "college_admin"))):
    rows = db.scalars(select(Escalation).order_by(Escalation.id.desc())).all()
    return [
        {"id": e.id, "event_id": e.event_id, "status": e.status,
         "target_desk": e.target_desk, "reason": e.reason,
         "created_minute": e.created_minute, "accepted_minute": e.accepted_minute,
         "handler_note": e.handler_note}
        for e in rows
    ]


@router.post("/escalations/{escalation_id}/accept")
@guarded
def accept_escalation(escalation_id: int, body: EscalationAcceptIn,
                      db: Session = Depends(get_db),
                      actor: User = Depends(require_roles("college_admin"))):
    esc = iv.accept_escalation(db, actor, escalation_id, body.note)
    db.commit()
    return {"escalation_id": esc.id, "status": esc.status}


@router.get("/credit-hints")
def list_hints(db: Session = Depends(get_db),
               _: User = Depends(require_roles("counselor", "college_admin"))):
    rows = db.scalars(select(CreditReviewHint).order_by(CreditReviewHint.id.desc())).all()
    return [
        {"id": h.id, "event_id": h.event_id, "student_id": h.student_id,
         "item_code": h.item_code, "reason": h.reason, "status": h.status,
         "review_note": h.review_note}
        for h in rows
    ]


@router.post("/credit-hints/{hint_id}/review")
@guarded
def review_hint(hint_id: int, body: CreditReviewIn, db: Session = Depends(get_db),
                actor: User = Depends(require_roles("college_admin"))):
    hint = iv.review_credit_hint(db, actor, hint_id, body.note)
    db.commit()
    return {"hint_id": hint.id, "status": hint.status}


@router.post("/admin/contacts/replace")
@guarded
def replace_contact(body: ContactReplaceIn, db: Session = Depends(get_db),
                    actor: User = Depends(require_roles("college_admin"))):
    contact = iv.replace_company_contact(db, actor, body.company_id, body.name,
                                         body.phone, body.note)
    db.commit()
    return {"contact_id": contact.id, "name": contact.name, "is_active": contact.is_active}


@router.post("/admin/qualification")
@guarded
def set_qualification(body: QualificationIn, db: Session = Depends(get_db),
                      actor: User = Depends(require_roles("college_admin"))):
    q = iv.set_counselor_qualification(db, actor, body.counselor_id,
                                      body.qualified, body.note)
    db.commit()
    return {"counselor_id": q.counselor_id, "is_qualified": q.is_qualified}


@router.post("/admin/reassign")
@guarded
def reassign(body: ReassignIn, db: Session = Depends(get_db),
             actor: User = Depends(require_roles("college_admin"))):
    h = iv.admin_reassign(
        db, actor, body.event_id, body.to_counselor_id, body.reason,
        body.measures_done, body.unverified_facts, body.next_review_point,
    )
    db.commit()
    return {"handover_id": h.id, "status": h.status, "owner_id": body.to_counselor_id}
