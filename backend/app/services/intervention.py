"""Internship intake & risk-intervention workflow.

Responsible, reconstructable case handling on a simulated clock:

  intake (structured weekly report + private note)
    -> ownership (fixed counselor, or duty-pool claim with mutual exclusion)
    -> contact / verify against the approved conditions
    -> negotiate measures (owner + next review date)
    -> review / re-check
    -> serious-risk escalation with an explicit acceptance state
    -> student confirmation of the verifiable measures
    -> close (no reply stays pending; rejection keeps coordination alive)

Visibility is enforced here, not just in the router: company contacts only ever
see company-visible task facts and never a student's private notes; per-case
grants expose only the materials of that one case, never a whole student file.
Nothing is prefilled — every minute is stamped when the action really happens.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import clock as clk
from ..models import (
    CaseAccessGrant,
    Company,
    CompanyContact,
    CompanyFactVerification,
    CounselorQualification,
    CreditReviewHint,
    Escalation,
    Handover,
    InternshipApproval,
    InterventionEvent,
    InterventionRecord,
    ReportAttachment,
    StudentConfirmation,
    User,
    WeeklyReport,
    WorkSession,
)

COLLEGE_ROLES = ("counselor", "college_admin", "registrar")
ESCALATION_DESK = "学院学生风险处置专班（预置流程·虚构）"


# --------------------------------------------------------------------------- #
# Small helpers
# --------------------------------------------------------------------------- #
def _rec(db: Session, event_id: int, kind: str, detail: str,
         actor_id: int | None = None, owner_id: int | None = None,
         minute: int | None = None) -> InterventionRecord:
    row = InterventionRecord(
        event_id=event_id, kind=kind, detail=detail, actor_id=actor_id,
        owner_id=owner_id, minute=clk.now_minute(db) if minute is None else minute,
    )
    db.add(row)
    return row


def qualified_counselor_ids(db: Session) -> list[int]:
    rows = db.scalars(
        select(CounselorQualification).where(CounselorQualification.is_qualified.is_(True))
    ).all()
    ids = []
    for q in rows:
        u = db.get(User, q.counselor_id)
        if u is not None and u.is_active and u.role == "counselor":
            ids.append(u.id)
    return sorted(ids)


def _grant(db: Session, event_id: int, user_id: int, granted_by: int | None) -> None:
    exists = db.scalars(
        select(CaseAccessGrant).where(
            CaseAccessGrant.event_id == event_id,
            CaseAccessGrant.user_id == user_id,
        )
    ).first()
    if exists is not None:
        if not exists.active:
            exists.active = True
            exists.revoked_minute = None
        return
    db.add(CaseAccessGrant(
        event_id=event_id, user_id=user_id, active=True,
        granted_minute=clk.now_minute(db), granted_by=granted_by,
    ))


def _revoke_grant(db: Session, event_id: int, user_id: int) -> None:
    g = db.scalars(
        select(CaseAccessGrant).where(
            CaseAccessGrant.event_id == event_id,
            CaseAccessGrant.user_id == user_id,
        )
    ).first()
    if g is not None:
        g.active = False
        g.revoked_minute = clk.now_minute(db)


def _has_private_access(db: Session, user: User, event: InterventionEvent) -> bool:
    if user.role == "student":
        return event.student_id == user.id
    if user.role in ("college_admin", "registrar"):
        return True
    if user.role == "counselor":
        if event.current_owner_id == user.id:
            return True
        g = db.scalars(
            select(CaseAccessGrant).where(
                CaseAccessGrant.event_id == event.id,
                CaseAccessGrant.user_id == user.id,
                CaseAccessGrant.active.is_(True),
            )
        ).first()
        return g is not None
    return False


def require_private_access(db: Session, user: User, event: InterventionEvent) -> None:
    if not _has_private_access(db, user, event):
        raise PermissionError("无权查看该事件的学院内部/私密资料")


def _category(flags: dict) -> str:
    if flags.get("stopwork"):
        return "stopwork"
    if flags.get("no_mentor"):
        return "no_mentor"
    if flags.get("task_change"):
        return "task_change"
    if flags.get("need_coordination"):
        return "coordination"
    return "other"


# --------------------------------------------------------------------------- #
# Student intake
# --------------------------------------------------------------------------- #
def file_report(db: Session, student: User, data: dict) -> tuple[InterventionEvent, WeeklyReport]:
    minute = clk.now_minute(db)
    approval = db.scalars(
        select(InternshipApproval)
        .where(InternshipApproval.student_id == student.id,
               InternshipApproval.status == "approved")
        .order_by(InternshipApproval.id.desc())
    ).first()
    if approval is None:
        raise ValueError("该学生尚无学院批准的实习，无法接报")
    company = db.get(Company, approval.company_id)

    flags = {
        "task_change": bool(data.get("task_change")),
        "no_mentor": bool(data.get("no_mentor")),
        "stopwork": bool(data.get("stopwork")),
        "need_coordination": bool(data.get("need_coordination")),
    }
    category = _category(flags)
    severity = data.get("severity", "normal")
    if severity not in ("normal", "serious"):
        severity = "normal"

    target = _resolve_target_event(db, student, data, minute)
    event, created = target

    report = WeeklyReport(
        student_id=student.id, event_id=event.id,
        week_no=int(data.get("week_no", 1)), filed_minute=minute,
        summary=data.get("summary", ""), reported_task_text=data.get("reported_task_text"),
        status="submitted", **flags,
    )
    db.add(report)
    db.flush()

    for att in data.get("attachments", []):
        visibility = att.get("visibility")
        if visibility not in ("college_private", "company_visible"):
            raise ValueError("附件可见性必须是 college_private 或 company_visible")
        db.add(ReportAttachment(
            report_id=report.id, author_id=student.id, visibility=visibility,
            title=att.get("title", ""), content=att.get("content", ""),
            filed_minute=minute,
        ))

    has_private = any(
        a.get("visibility") == "college_private"
        for a in data.get("attachments", [])
    )
    _rec(db, event.id, "report",
         f"学生第{report.week_no}周周报：{report.summary}；类别 {category}；"
         f"{'含学院私密附件' if has_private else '无私密附件'}",
         actor_id=student.id, owner_id=event.current_owner_id, minute=minute)

    # A substantive task change only raises a concrete review hint — it never
    # deducts credit and never overrules a historical formal pre-review.
    if flags["task_change"] and data.get("credit_item_code"):
        hint = CreditReviewHint(
            event_id=event.id, student_id=student.id,
            item_code=data["credit_item_code"], created_minute=minute,
            reason=f"实习任务实质变化（{report.reported_task_text or category}），"
                   f"提示学院另审 {data['credit_item_code']} 的真实成果，不自动扣学分",
        )
        db.add(hint)
        _rec(db, event.id, "credit_hint",
             f"生成待核提示：{hint.item_code}（仅提示，不自动扣分、不改正式预审）",
             actor_id=student.id, owner_id=event.current_owner_id, minute=minute)

    if created and severity == "serious":
        _open_escalation(db, event, data.get("escalation_reason", "学生报告严重风险"), minute)

    db.flush()
    return event, report


def _resolve_target_event(db: Session, student: User, data: dict,
                          minute: int) -> tuple[InterventionEvent, bool]:
    """Return (event, created_now). Handles attach-to-open, follow-up after
    close, and explicit merge of two reports about the same stopwork."""
    mode = clk.responsibility_mode(db)
    approval = db.scalars(
        select(InternshipApproval)
        .where(InternshipApproval.student_id == student.id,
               InternshipApproval.status == "approved")
        .order_by(InternshipApproval.id.desc())
    ).first()

    merge_report_id = data.get("merge_with_report_id")
    if merge_report_id:
        sibling = db.get(WeeklyReport, merge_report_id)
        if sibling is None or sibling.student_id != student.id:
            raise ValueError("要合并的原周报不存在或不属于本人")
        target_event = db.get(InterventionEvent, sibling.event_id)
        if target_event is None or target_event.student_id != student.id:
            raise ValueError("合并目标事件无效")
        if target_event.merged_into_id is not None:
            raise ValueError("目标事件已被并入其他事件")
        return target_event, False

    attach_event_id = data.get("event_id")
    if attach_event_id:
        existing = db.get(InterventionEvent, attach_event_id)
        if existing is None or existing.student_id != student.id:
            raise ValueError("关联事件不存在或不属于本人")
        if existing.merged_into_id is not None:
            existing = db.get(InterventionEvent, existing.merged_into_id)
        if existing.status == "closed":
            return _new_followup_event(db, student, approval, existing, mode, minute), True
        return existing, False

    return _new_event(db, student, approval, mode, minute, data), True


def _new_event(db: Session, student: User, approval: InternshipApproval,
               mode: str, minute: int, data: dict) -> InterventionEvent:
    event = InterventionEvent(
        student_id=student.id, company_id=approval.company_id, approval_id=approval.id,
        title=data.get("title") or _default_title(data),
        severity=data.get("severity", "normal"), risk_category=_category(data),
        status="open", responsibility_mode=mode, created_minute=minute,
    )
    db.add(event)
    db.flush()
    _assign_initial_ownership(db, event, approval, mode, minute)
    return event


def _new_followup_event(db: Session, student: User, approval: InternshipApproval,
                        closed: InterventionEvent, mode: str, minute: int) -> InterventionEvent:
    event = InterventionEvent(
        student_id=student.id, company_id=approval.company_id, approval_id=approval.id,
        title=f"结案后再发生：{closed.title}", severity=closed.severity,
        risk_category=closed.risk_category, status="reopened",
        responsibility_mode=mode, created_minute=minute, reopened_from_id=closed.id,
    )
    db.add(event)
    db.flush()
    _assign_initial_ownership(db, event, approval, mode, minute)
    _rec(db, closed.id, "reopen",
         f"同一问题结案后再发生，新建后续事件 #{event.id}，原事件记录保留",
         actor_id=student.id, minute=minute)
    _rec(db, event.id, "reopen", f"由已结案事件 #{closed.id} 再发生而立案",
         actor_id=student.id, minute=minute)
    return event


def _default_title(data: dict) -> str:
    if data.get("stopwork"):
        return "实习停工接报"
    if data.get("no_mentor"):
        return "无人指导接报"
    if data.get("task_change"):
        return "实习任务变化接报"
    if data.get("need_coordination"):
        return "需学院协调事项接报"
    return "实习常规接报"


def _assign_initial_ownership(db: Session, event: InterventionEvent,
                              approval: InternshipApproval, mode: str, minute: int) -> None:
    # Both organisations grant every qualified counselor the necessary materials
    # of THIS case only (per-case access, never the whole student record).
    # Ownership, however, is assigned very differently.
    qualified = qualified_counselor_ids(db)
    for cid in qualified:
        _grant(db, event.id, cid, granted_by=None)
    if mode == "fixed":
        owner = db.get(User, approval.fixed_counselor_id)
        if owner is None or not owner.is_active or owner.id not in qualified:
            # Fixed counselor unavailable: the case still must have a receiver.
            if not qualified:
                raise ValueError("无合格在岗辅导员可承接")
            owner = db.get(User, qualified[0])
        event.current_owner_id = owner.id
        _rec(db, event.id, "claim", f"固定责任组织：分派给固定辅导员 {owner.display_name}",
             actor_id=owner.id, owner_id=owner.id, minute=minute)
    else:
        # Duty pool: nobody owns it yet; a claim wins exclusive responsibility.
        _rec(db, event.id, "claim", "值班池组织：事件进入待认领池，合格辅导员可逐案认领",
             owner_id=None, minute=minute)


def withdraw_report(db: Session, student: User, report_id: int, reason: str) -> WeeklyReport:
    report = db.get(WeeklyReport, report_id)
    if report is None or report.student_id != student.id:
        raise ValueError("周报不存在或不属于本人")
    if report.status == "withdrawn":
        raise ValueError("该周报已撤回")
    minute = clk.now_minute(db)
    report.status = "withdrawn"
    report.withdrawn_minute = minute
    report.withdraw_reason = reason
    if report.event_id:
        _rec(db, report.event_id, "withdraw",
             f"学生撤回周报 #{report.id}（原因：{reason}）；已采取措施与其他待处置事实不抹除",
             actor_id=student.id, minute=minute)
    db.flush()
    return report


# --------------------------------------------------------------------------- #
# Duty-pool claim (mutual exclusion) + collaboration
# --------------------------------------------------------------------------- #
def claim_event(db: Session, counselor: User, event_id: int) -> InterventionEvent:
    event = db.get(InterventionEvent, event_id)
    if event is None:
        raise ValueError("事件不存在")
    if event.merged_into_id is not None:
        raise ValueError("该事件已并入其他事件，请在存续事件上办理")
    _assert_qualified(db, counselor)
    if event.responsibility_mode != "pool":
        raise ValueError("固定责任组织下事件已有固定辅导员，无需认领")
    # Re-read inside the session to make the winning claim deterministic.
    if event.current_owner_id is not None:
        if event.current_owner_id == counselor.id:
            return event
        owner = db.get(User, event.current_owner_id)
        raise ConflictError(f"该事件已被 {owner.display_name} 认领，仅一人取得责任；"
                            "如需协作须由责任人明确授权")
    minute = clk.now_minute(db)
    event.current_owner_id = counselor.id
    if event.status == "open":
        event.status = "verifying"
    _grant(db, event.id, counselor.id, granted_by=counselor.id)
    _rec(db, event.id, "claim",
         f"{counselor.display_name} 认领取得责任（值班池每件办理前另读背景 {clk.read_minutes(db)} 分钟）",
         actor_id=counselor.id, owner_id=counselor.id, minute=minute)
    db.flush()
    return event


def grant_collaborator(db: Session, owner: User, event_id: int, user_id: int) -> None:
    event = _require_owner(db, owner, event_id)
    collaborator = db.get(User, user_id)
    if collaborator is None or collaborator.role != "counselor":
        raise ValueError("协作人必须是辅导员账号")
    _grant(db, event.id, user_id, granted_by=owner.id)
    _rec(db, event.id, "handover",
         f"责任人 {owner.display_name} 明确授权 {collaborator.display_name} 协作本案（责任仍在责任人）",
         actor_id=owner.id, owner_id=owner.id)


def _assert_qualified(db: Session, counselor: User) -> None:
    if not counselor.is_active or counselor.role != "counselor":
        raise PermissionError("该账号已停用或不是辅导员")
    q = db.scalars(
        select(CounselorQualification)
        .where(CounselorQualification.counselor_id == counselor.id)
    ).first()
    if q is None or not q.is_qualified:
        raise PermissionError("该辅导员已失去接案资格，须先交接名下案件")


def _require_owner(db: Session, counselor: User, event_id: int) -> InterventionEvent:
    event = db.get(InterventionEvent, event_id)
    if event is None:
        raise ValueError("事件不存在")
    if event.merged_into_id is not None:
        raise ValueError("该事件已并入其他事件")
    if event.current_owner_id != counselor.id:
        raise PermissionError("只有当前责任人可以办理本动作")
    return event


# --------------------------------------------------------------------------- #
# Handling: contact -> verify -> negotiate/measure -> review
# --------------------------------------------------------------------------- #
def _ensure_handle_labor(db: Session, event: InterventionEvent, counselor: User) -> None:
    """Record the first handling labour on a case and stamp first response.

    Fixed mode: 10 handling minutes only.
    Pool mode: a 5-minute background-read session is incurred right before the
    10-minute handling of EACH case (the reader did not know the case before
    claiming). Metrics come from these rows, never from assumptions.
    """
    existing = db.scalars(
        select(WorkSession).where(
            WorkSession.event_id == event.id, WorkSession.kind == "handle"
        )
    ).first()
    if existing is not None:
        return
    now = clk.now_minute(db)
    cursor = now
    if event.responsibility_mode == "pool":
        read_minutes = clk.read_minutes(db)
        db.add(WorkSession(
            event_id=event.id, counselor_id=counselor.id, kind="read_background",
            start_minute=cursor, end_minute=cursor + read_minutes,
            minutes=read_minutes, note="值班池办理前读入该案背景",
        ))
        cursor += read_minutes
    handle_minutes = clk.handle_minutes(db)
    db.add(WorkSession(
        event_id=event.id, counselor_id=counselor.id, kind="handle",
        start_minute=cursor, end_minute=cursor + handle_minutes,
        minutes=handle_minutes, note="联系核实与首次办理",
    ))
    if event.first_response_minute is None:
        event.first_response_minute = cursor + handle_minutes


def record_contact(db: Session, counselor: User, event_id: int, detail: str) -> InterventionEvent:
    event = _require_owner(db, counselor, event_id)
    _ensure_handle_labor(db, event, counselor)
    if event.status in ("open", "reopened"):
        event.status = "verifying"
    _rec(db, event.id, "contact", f"联系相关方：{detail}",
         actor_id=counselor.id, owner_id=counselor.id)
    db.flush()
    return event


def record_verification(db: Session, counselor: User, event_id: int,
                        approved_fact: str, actual_change: str, conclusion: str) -> InterventionEvent:
    event = _require_owner(db, counselor, event_id)
    _ensure_handle_labor(db, event, counselor)
    event.status = "negotiating"
    _rec(db, event.id, "verify",
         f"对照原批准条件核实。批准口径：{approved_fact}；实际变化：{actual_change}；结论：{conclusion}",
         actor_id=counselor.id, owner_id=counselor.id)
    db.flush()
    return event


def record_measure(db: Session, counselor: User, event_id: int,
                   measure: str, responsible_person: str, next_review_point: str) -> InterventionEvent:
    event = _require_owner(db, counselor, event_id)
    event.status = "monitoring"
    event.latest_review_minute = clk.now_minute(db)
    _rec(db, event.id, "measure",
         f"协商措施：{measure}；负责人：{responsible_person}；下一复查点：{next_review_point}",
         actor_id=counselor.id, owner_id=counselor.id)
    db.flush()
    return event


def record_review(db: Session, counselor: User, event_id: int, finding: str) -> InterventionEvent:
    event = _require_owner(db, counselor, event_id)
    event.latest_review_minute = clk.now_minute(db)
    _rec(db, event.id, "review", f"复查：{finding}",
         actor_id=counselor.id, owner_id=counselor.id)
    db.flush()
    return event


def add_internal_note(db: Session, counselor: User, event_id: int, kind: str, detail: str) -> None:
    event = _require_owner(db, counselor, event_id)
    _rec(db, event.id, kind if kind in ("negotiate", "measure", "review") else "negotiate",
         detail, actor_id=counselor.id, owner_id=counselor.id)


# --------------------------------------------------------------------------- #
# Handover (leave / disqualification): old owner accountable until accepted
# --------------------------------------------------------------------------- #
def create_handover(db: Session, counselor: User, event_id: int, to_counselor_id: int,
                    reason: str, measures_done: str, unverified_facts: str,
                    next_review_point: str) -> Handover:
    event = _require_owner(db, counselor, event_id)
    to = db.get(User, to_counselor_id)
    if to is None or to.role != "counselor":
        raise ValueError("接收人必须是辅导员")
    _assert_qualified(db, to)
    pending = db.scalars(
        select(Handover).where(
            Handover.event_id == event.id, Handover.status == "pending"
        )
    ).first()
    if pending is not None:
        raise ValueError("该案已有待确认交接，请等待接收人处理")
    h = Handover(
        event_id=event.id, from_counselor_id=counselor.id, to_counselor_id=to.id,
        status="pending", created_minute=clk.now_minute(db), reason=reason,
        measures_done=measures_done, unverified_facts=unverified_facts,
        next_review_point=next_review_point,
    )
    db.add(h)
    _grant(db, event.id, to.id, granted_by=counselor.id)
    _rec(db, event.id, "handover",
         f"发起交接给 {to.display_name}（{reason}）。已办：{measures_done}；"
         f"未核：{unverified_facts}；下一复查点：{next_review_point}。接收确认前旧责任人仍可追责",
         actor_id=counselor.id, owner_id=counselor.id)
    db.flush()
    return h


def respond_handover(db: Session, counselor: User, handover_id: int, accept: bool, note: str) -> Handover:
    h = db.get(Handover, handover_id)
    if h is None:
        raise ValueError("交接不存在")
    if h.to_counselor_id != counselor.id:
        raise PermissionError("只有交接接收人可以确认")
    if h.status != "pending":
        raise ValueError("该交接已处理")
    minute = clk.now_minute(db)
    event = db.get(InterventionEvent, h.event_id)
    if accept:
        _assert_qualified(db, counselor)
        h.status = "accepted"
        h.accepted_minute = minute
        event.current_owner_id = counselor.id
        _grant(db, event.id, counselor.id, granted_by=counselor.id)
        _rec(db, event.id, "handover_accept",
             f"{counselor.display_name} 确认接收交接，责任正式转移：{note}",
             actor_id=counselor.id, owner_id=counselor.id, minute=minute)
    else:
        h.status = "rejected"
        _rec(db, event.id, "handover_reject",
             f"{counselor.display_name} 拒收交接：{note}；旧责任人继续负责，案件未被扔回无人列表",
             actor_id=counselor.id, owner_id=event.current_owner_id, minute=minute)
    db.flush()
    return h


def cancel_handover(db: Session, counselor: User, handover_id: int) -> Handover:
    h = db.get(Handover, handover_id)
    if h is None or h.from_counselor_id != counselor.id:
        raise PermissionError("只有交接发起人可以撤销")
    if h.status != "pending":
        raise ValueError("交接已处理，无法撤销")
    h.status = "cancelled"
    _rec(db, h.event_id, "handover", "发起人撤销交接", actor_id=counselor.id,
         owner_id=counselor.id)
    db.flush()
    return h


def admin_reassign(db: Session, admin: User, event_id: int, to_counselor_id: int,
                   reason: str, measures_done: str, unverified_facts: str,
                   next_review_point: str) -> Handover:
    """College-forced reassignment when the owner cannot act (leave without a
    self-service handover, or disqualification -> account deactivated). The case
    is never auto-completed; a handover row with full context is recorded and a
    qualified receiver takes explicit ownership."""
    event = db.get(InterventionEvent, event_id)
    if event is None or event.merged_into_id is not None:
        raise ValueError("事件不存在或已被合并")
    if event.status == "closed":
        raise ValueError("已结案事件无需改派")
    to = db.get(User, to_counselor_id)
    if to is None or to.role != "counselor":
        raise ValueError("接收人必须是辅导员")
    _assert_qualified(db, to)
    if event.current_owner_id == to.id:
        raise ValueError("该辅导员已是责任人")
    minute = clk.now_minute(db)
    from_id = event.current_owner_id
    h = Handover(
        event_id=event.id,
        from_counselor_id=from_id if from_id is not None else to.id,
        to_counselor_id=to.id, status="accepted", created_minute=minute,
        accepted_minute=minute, reason=f"学院改派：{reason}",
        measures_done=measures_done, unverified_facts=unverified_facts,
        next_review_point=next_review_point,
    )
    db.add(h)
    event.current_owner_id = to.id
    if event.status == "escalated":
        event.status = "verifying"
    _grant(db, event.id, to.id, granted_by=admin.id)
    old_name = db.get(User, from_id).display_name if from_id else "（无责任人）"
    _rec(db, event.id, "handover",
         f"学院因“{reason}”将责任由 {old_name} 改派给 {to.display_name}；"
         f"已办：{measures_done}；未核：{unverified_facts}；复查点：{next_review_point}",
         actor_id=admin.id, owner_id=to.id, minute=minute)
    _rec(db, event.id, "handover_accept",
         f"{to.display_name} 经学院改派接收（旧责任记录保留可追，案件未被标完成）",
         actor_id=admin.id, owner_id=to.id, minute=minute)
    db.flush()
    return h


# --------------------------------------------------------------------------- #
# Serious-risk escalation with explicit acceptance state
# --------------------------------------------------------------------------- #
def _open_escalation(db: Session, event: InterventionEvent, reason: str, minute: int) -> Escalation:
    event.escalated = True
    event.transfer_status = "pending"
    event.status = "escalated"
    esc = Escalation(
        event_id=event.id, created_minute=minute, reason=reason,
        target_desk=ESCALATION_DESK, status="received",
    )
    db.add(esc)
    _rec(db, event.id, "escalate",
         f"按预置学院处置流程转交 {ESCALATION_DESK}；当前受理状态：已收件（自动回执不等于问题已解决）：{reason}",
         owner_id=event.current_owner_id, minute=minute)
    db.flush()
    return esc


def escalate(db: Session, actor: User, event_id: int, reason: str) -> Escalation:
    event = db.get(InterventionEvent, event_id)
    if event is None:
        raise ValueError("事件不存在")
    existing = db.scalars(
        select(Escalation).where(Escalation.event_id == event.id)
        .order_by(Escalation.id.desc())
    ).first()
    if existing is not None and existing.status != "resolved":
        raise ValueError("该事件已有进行中的转交")
    return _open_escalation(db, event, reason, clk.now_minute(db))


def accept_escalation(db: Session, admin: User, escalation_id: int, note: str) -> Escalation:
    esc = db.get(Escalation, escalation_id)
    if esc is None:
        raise ValueError("转交记录不存在")
    minute = clk.now_minute(db)
    esc.status = "processing"
    esc.accepted_minute = minute
    esc.handler_note = note
    event = db.get(InterventionEvent, esc.event_id)
    event.transfer_status = "accepted"
    if event.status == "escalated":
        event.status = "verifying" if event.current_owner_id else "open"
    _rec(db, event.id, "transfer_accept",
         f"{ESCALATION_DESK} 正式受理：{note}；受理状态更新为已受理，办理责任继续跟踪",
         actor_id=admin.id, owner_id=event.current_owner_id, minute=minute)
    db.flush()
    return esc


# --------------------------------------------------------------------------- #
# Merge two reports about the SAME stopwork (same student only)
# --------------------------------------------------------------------------- #
def merge_events(db: Session, counselor: User, target_id: int, source_id: int) -> InterventionEvent:
    target = db.get(InterventionEvent, target_id)
    source = db.get(InterventionEvent, source_id)
    if target is None or source is None:
        raise ValueError("事件不存在")
    if target.student_id != source.student_id:
        raise ValueError("不能按相同关键词合并不同学生的事件")
    if source.id == target.id or source.merged_into_id is not None:
        raise ValueError("来源事件无效或已被合并")
    if target.merged_into_id is not None:
        raise ValueError("目标事件已被并入其他事件")
    if counselor.role == "counselor" and target.current_owner_id != counselor.id:
        raise PermissionError("只有目标事件责任人可以合并")
    minute = clk.now_minute(db)
    # Re-point the source's reports to the target; the reports themselves,
    # their private scope and separately raised items are all preserved.
    reports = db.scalars(
        select(WeeklyReport).where(WeeklyReport.event_id == source.id)
    ).all()
    for r in reports:
        r.event_id = target.id
    source.merged_into_id = target.id
    source.status = "closed"
    source.close_note = f"并入事件 #{target.id}（同一停工），原报告与私密范围保留"
    source.closed_minute = minute
    _rec(db, source.id, "merge", f"本事件并入 #{target.id}；原报告、私密附件与各自事项保留",
         actor_id=counselor.id, owner_id=source.current_owner_id, minute=minute)
    _rec(db, target.id, "merge",
         f"并入同源事件 #{source.id}（同一学生同一次停工）；保留各自周报与私密范围，不误并不同学生",
         actor_id=counselor.id, owner_id=target.current_owner_id, minute=minute)
    db.flush()
    return target


# --------------------------------------------------------------------------- #
# Student confirmation & close
# --------------------------------------------------------------------------- #
def request_confirmation(db: Session, counselor: User, event_id: int,
                         measure_summary: str) -> StudentConfirmation:
    event = _require_owner(db, counselor, event_id)
    if event.status in ("closed",):
        raise ValueError("事件已结案")
    minute = clk.now_minute(db)
    conf = StudentConfirmation(
        event_id=event.id, student_id=event.student_id, requested_minute=minute,
        status="pending", measure_summary=measure_summary,
    )
    db.add(conf)
    event.status = "awaiting_confirmation"
    _rec(db, event.id, "confirm_request",
         f"请学生确认可核措施：{measure_summary}；学生不回复将保持待确认",
         actor_id=counselor.id, owner_id=counselor.id, minute=minute)
    db.flush()
    return conf


def respond_confirmation(db: Session, student: User, confirmation_id: int,
                         accept: bool, note: str) -> StudentConfirmation:
    conf = db.get(StudentConfirmation, confirmation_id)
    if conf is None or conf.student_id != student.id:
        raise ValueError("确认请求不存在或不属于本人")
    if conf.status != "pending":
        raise ValueError("该确认已答复")
    minute = clk.now_minute(db)
    conf.response_minute = minute
    conf.student_note = note
    event = db.get(InterventionEvent, conf.event_id)
    if accept:
        conf.status = "confirmed"
        _rec(db, event.id, "student_confirm", f"学生确认措施已落实：{note}",
             actor_id=student.id, owner_id=event.current_owner_id, minute=minute)
    else:
        conf.status = "rejected"
        event.status = "negotiating"
        _rec(db, event.id, "student_reject",
             f"学生不接受解决方案，记录分歧并继续协调：{note}",
             actor_id=student.id, owner_id=event.current_owner_id, minute=minute)
    db.flush()
    return conf


def close_event(db: Session, counselor: User, event_id: int, note: str) -> InterventionEvent:
    event = _require_owner(db, counselor, event_id)
    if event.status == "closed":
        raise ValueError("事件已结案")
    if event.transfer_status == "pending":
        raise PermissionError("严重风险转交尚未被受理，不能结案")
    confirmed = db.scalars(
        select(StudentConfirmation).where(
            StudentConfirmation.event_id == event.id,
            StudentConfirmation.status == "confirmed",
        )
    ).first()
    pending = db.scalars(
        select(StudentConfirmation).where(
            StudentConfirmation.event_id == event.id,
            StudentConfirmation.status == "pending",
        )
    ).first()
    if pending is not None:
        raise PermissionError("仍在等待学生确认，学生不回复保持待确认，不能结案")
    if confirmed is None:
        raise PermissionError("结案须有可核措施并取得学生确认")
    minute = clk.now_minute(db)
    event.status = "closed"
    event.closed_minute = minute
    event.close_note = note
    _rec(db, event.id, "close", f"结案：{note}",
         actor_id=counselor.id, owner_id=counselor.id, minute=minute)
    db.flush()
    return event


# --------------------------------------------------------------------------- #
# Company side: contact-scoped task facts only, never private material
# --------------------------------------------------------------------------- #
def add_company_fact(db: Session, contact_user: User, event_id: int,
                     task_fact: str, claim: str) -> CompanyFactVerification:
    if contact_user.contact_id is None:
        raise PermissionError("当前账号不是企业联系人")
    contact = db.get(CompanyContact, contact_user.contact_id)
    if contact is None or not contact.is_active or not contact_user.is_active:
        raise PermissionError("企业联系人已被更换/停用，无权继续提交")
    event = db.get(InterventionEvent, event_id)
    if event is None or event.company_id != contact.company_id:
        raise PermissionError("只能核本企业获准看到的任务事实")
    minute = clk.now_minute(db)
    fact = CompanyFactVerification(
        event_id=event.id, contact_id=contact.id, company_id=contact.company_id,
        minute=minute, task_fact=task_fact, claim=claim,
    )
    db.add(fact)
    _rec(db, event.id, "company_fact",
         f"企业联系人 {contact.name} 核实任务事实：{task_fact}；说法：{claim}"
         "（企业说法不能代学生确认条件已恢复）",
         actor_id=contact_user.id, owner_id=event.current_owner_id, minute=minute)
    db.flush()
    return fact


def company_view(db: Session, contact_user: User, event: InterventionEvent) -> dict:
    """Restricted projection: company-visible facts only."""
    if contact_user.contact_id is None:
        raise PermissionError("非企业联系人")
    contact = db.get(CompanyContact, contact_user.contact_id)
    if contact is None or not contact.is_active or event.company_id != contact.company_id:
        raise PermissionError("无权查看该事件")
    reports = db.scalars(
        select(WeeklyReport).where(
            WeeklyReport.event_id == event.id,
            WeeklyReport.status == "submitted",
        )
    ).all()
    report_ids = [r.id for r in reports]
    visible_atts = []
    if report_ids:
        visible_atts = db.scalars(
            select(ReportAttachment).where(
                ReportAttachment.report_id.in_(report_ids),
                ReportAttachment.visibility == "company_visible",
            )
        ).all()
    facts = db.scalars(
        select(CompanyFactVerification)
        .where(CompanyFactVerification.event_id == event.id)
        .order_by(CompanyFactVerification.id)
    ).all()
    approval = db.get(InternshipApproval, event.approval_id)
    return {
        "event_id": event.id,
        "company_id": event.company_id,
        "allowed_tasks": approval.allowed_tasks if approval else "",
        "position_title": approval.position_title if approval else "",
        "public_reports": [
            {"id": r.id, "week_no": r.week_no, "summary": r.summary,
             "task_change": r.task_change, "no_mentor": r.no_mentor,
             "stopwork": r.stopwork, "reported_task_text": r.reported_task_text}
            for r in reports
        ],
        "company_visible_attachments": [
            {"id": a.id, "title": a.title, "content": a.content} for a in visible_atts
        ],
        "company_facts": [
            {"id": f.id, "task_fact": f.task_fact, "claim": f.claim, "minute": f.minute}
            for f in facts
        ],
        "private_note_visible": False,
    }


# --------------------------------------------------------------------------- #
# Admin: contact replacement, qualification, credit-hint review
# --------------------------------------------------------------------------- #
def replace_company_contact(db: Session, admin: User, company_id: int,
                            name: str, phone: str, note: str) -> CompanyContact:
    company = db.get(Company, company_id)
    if company is None:
        raise ValueError("企业不存在")
    minute = clk.now_minute(db)
    old_contacts = db.scalars(
        select(CompanyContact).where(
            CompanyContact.company_id == company_id,
            CompanyContact.is_active.is_(True),
        )
    ).all()
    for oc in old_contacts:
        oc.is_active = False
        oc.replaced_day = minute
        # Deactivate the login bound to the replaced contact; it keeps no rights.
        old_user = db.scalars(
            select(User).where(User.contact_id == oc.id)
        ).first()
        if old_user is not None:
            old_user.is_active = False
    contact = CompanyContact(
        company_id=company_id, name=name, phone=phone, is_active=True,
        created_day=minute, note=note,
    )
    db.add(contact)
    db.flush()
    return contact


def set_counselor_qualification(db: Session, admin: User, counselor_id: int,
                                qualified: bool, note: str) -> CounselorQualification:
    counselor = db.get(User, counselor_id)
    if counselor is None or counselor.role != "counselor":
        raise ValueError("目标账号不是辅导员")
    minute = clk.now_minute(db)
    q = db.scalars(
        select(CounselorQualification)
        .where(CounselorQualification.counselor_id == counselor_id)
    ).first()
    if q is None:
        q = CounselorQualification(counselor_id=counselor_id)
        db.add(q)
    q.is_qualified = qualified
    q.note = note
    if qualified:
        q.qualified_from_minute = minute
        q.disqualified_minute = None
        counselor.is_active = True
    else:
        q.disqualified_minute = minute
        counselor.is_active = False
    db.flush()
    return q


def review_credit_hint(db: Session, admin: User, hint_id: int, note: str) -> CreditReviewHint:
    hint = db.get(CreditReviewHint, hint_id)
    if hint is None:
        raise ValueError("待核提示不存在")
    hint.status = "college_reviewed"
    hint.review_note = note
    _rec(db, hint.event_id, "credit_review",
         f"学院另审 {hint.item_code} 真实成果：{note}（不自动扣学分、投诉者不被判未通过、正式预审保留）",
         actor_id=admin.id)
    db.flush()
    return hint


# --------------------------------------------------------------------------- #
# Full case projection & metrics
# --------------------------------------------------------------------------- #
def event_detail(db: Session, viewer: User, event: InterventionEvent) -> dict:
    is_company = viewer.role == "company"
    if is_company:
        return company_view(db, viewer, event)
    require_private_access(db, viewer, event)

    reports = db.scalars(
        select(WeeklyReport).where(WeeklyReport.event_id == event.id)
        .order_by(WeeklyReport.id)
    ).all()
    report_ids = [r.id for r in reports]
    atts = []
    if report_ids:
        atts = db.scalars(
            select(ReportAttachment).where(ReportAttachment.report_id.in_(report_ids))
            .order_by(ReportAttachment.id)
        ).all()
    records = db.scalars(
        select(InterventionRecord).where(InterventionRecord.event_id == event.id)
        .order_by(InterventionRecord.id)
    ).all()
    sessions = db.scalars(
        select(WorkSession).where(WorkSession.event_id == event.id)
        .order_by(WorkSession.id)
    ).all()
    handovers = db.scalars(
        select(Handover).where(Handover.event_id == event.id).order_by(Handover.id)
    ).all()
    confs = db.scalars(
        select(StudentConfirmation).where(StudentConfirmation.event_id == event.id)
        .order_by(StudentConfirmation.id)
    ).all()
    hints = db.scalars(
        select(CreditReviewHint).where(CreditReviewHint.event_id == event.id)
    ).all()
    facts = db.scalars(
        select(CompanyFactVerification).where(CompanyFactVerification.event_id == event.id)
    ).all()
    escs = db.scalars(
        select(Escalation).where(Escalation.event_id == event.id).order_by(Escalation.id)
    ).all()
    owner = db.get(User, event.current_owner_id) if event.current_owner_id else None
    student = db.get(User, event.student_id)
    approval = db.get(InternshipApproval, event.approval_id)
    company = db.get(Company, event.company_id)

    return {
        "event": _event_dict(event, owner, student, company, approval),
        "reports": [_report_dict(r) for r in reports],
        "attachments": [
            {"id": a.id, "report_id": a.report_id, "visibility": a.visibility,
             "title": a.title, "content": a.content, "filed_minute": a.filed_minute}
            for a in atts
        ],
        "records": [
            {"id": r.id, "kind": r.kind, "detail": r.detail, "minute": r.minute,
             "actor_id": r.actor_id, "owner_id": r.owner_id}
            for r in records
        ],
        "work_sessions": [
            {"id": s.id, "counselor_id": s.counselor_id, "kind": s.kind,
             "start_minute": s.start_minute, "end_minute": s.end_minute, "minutes": s.minutes}
            for s in sessions
        ],
        "handovers": [
            {"id": h.id, "from_counselor_id": h.from_counselor_id,
             "to_counselor_id": h.to_counselor_id, "status": h.status,
             "reason": h.reason, "measures_done": h.measures_done,
             "unverified_facts": h.unverified_facts, "next_review_point": h.next_review_point,
             "created_minute": h.created_minute, "accepted_minute": h.accepted_minute}
            for h in handovers
        ],
        "confirmations": [
            {"id": c.id, "status": c.status, "measure_summary": c.measure_summary,
             "requested_minute": c.requested_minute, "response_minute": c.response_minute,
             "student_note": c.student_note}
            for c in confs
        ],
        "credit_hints": [
            {"id": h.id, "item_code": h.item_code, "reason": h.reason,
             "status": h.status, "review_note": h.review_note}
            for h in hints
        ],
        "company_facts": [
            {"id": f.id, "task_fact": f.task_fact, "claim": f.claim, "minute": f.minute}
            for f in facts
        ],
        "escalations": [
            {"id": e.id, "status": e.status, "target_desk": e.target_desk,
             "reason": e.reason, "accepted_minute": e.accepted_minute, "handler_note": e.handler_note}
            for e in escs
        ],
    }


def _report_dict(r: WeeklyReport) -> dict:
    return {
        "id": r.id, "event_id": r.event_id, "week_no": r.week_no,
        "filed_minute": r.filed_minute, "summary": r.summary,
        "task_change": r.task_change, "no_mentor": r.no_mentor,
        "stopwork": r.stopwork, "need_coordination": r.need_coordination,
        "reported_task_text": r.reported_task_text, "status": r.status,
        "withdrawn_minute": r.withdrawn_minute, "withdraw_reason": r.withdraw_reason,
    }


def _event_dict(event: InterventionEvent, owner: User | None, student: User,
                company: Company, approval: InternshipApproval) -> dict:
    return {
        "id": event.id, "student_id": event.student_id,
        "student_name": student.display_name if student else str(event.student_id),
        "company_id": event.company_id, "company_name": company.name if company else "",
        "approval_id": event.approval_id, "title": event.title,
        "severity": event.severity, "risk_category": event.risk_category,
        "status": event.status, "responsibility_mode": event.responsibility_mode,
        "current_owner_id": event.current_owner_id,
        "current_owner_name": owner.display_name if owner else None,
        "created_minute": event.created_minute,
        "first_response_minute": event.first_response_minute,
        "closed_minute": event.closed_minute, "close_note": event.close_note,
        "merged_into_id": event.merged_into_id, "reopened_from_id": event.reopened_from_id,
        "escalated": event.escalated, "transfer_status": event.transfer_status,
        "latest_review_minute": event.latest_review_minute,
        "position_title": approval.position_title if approval else "",
        "mentor_name": approval.mentor_name if approval else "",
        "allowed_tasks": approval.allowed_tasks if approval else "",
        "period": [approval.start_day, approval.end_day] if approval else None,
    }


def list_events(db: Session, viewer: User) -> list[dict]:
    stmt = select(InterventionEvent).where(
        InterventionEvent.merged_into_id.is_(None)
    ).order_by(InterventionEvent.id)
    if viewer.role == "student":
        stmt = stmt.where(InterventionEvent.student_id == viewer.id)
    elif viewer.role == "company":
        if viewer.contact_id is None:
            return []
        contact = db.get(CompanyContact, viewer.contact_id)
        if contact is None or not contact.is_active:
            return []
        stmt = stmt.where(InterventionEvent.company_id == contact.company_id)
    rows = db.scalars(stmt).all()
    out = []
    for e in rows:
        if viewer.role == "counselor" and not _has_private_access(db, viewer, e):
            continue
        owner = db.get(User, e.current_owner_id) if e.current_owner_id else None
        student = db.get(User, e.student_id)
        company = db.get(Company, e.company_id)
        approval = db.get(InternshipApproval, e.approval_id)
        out.append(_event_dict(e, owner, student, company, approval))
    return out


def case_metrics(db: Session) -> dict:
    events = db.scalars(select(InterventionEvent)).all()
    rows = []
    total_labor = 0
    within = 0
    handled = 0
    sla = clk.sla_minutes(db)
    for e in events:
        if e.merged_into_id is not None:
            continue
        sessions = db.scalars(
            select(WorkSession).where(WorkSession.event_id == e.id)
        ).all()
        labor = sum(s.minutes for s in sessions)
        total_labor += labor
        wait = (e.first_response_minute - e.created_minute
                if e.first_response_minute is not None else None)
        if wait is not None:
            handled += 1
            if wait <= sla:
                within += 1
        rows.append({
            "event_id": e.id, "mode": e.responsibility_mode,
            "owner_id": e.current_owner_id,
            "created_minute": e.created_minute,
            "first_response_minute": e.first_response_minute,
            "wait_minutes": wait, "labor_minutes": labor,
            "sla_minutes": sla, "within_sla": (wait <= sla) if wait is not None else False,
            "status": e.status,
        })
    return {
        "sla_minutes": sla,
        "handled": handled,
        "within_sla": within,
        "total_labor_minutes": total_labor,
        "cases": rows,
    }


class ConflictError(Exception):
    """Raised when two counselors race to claim the same case."""
