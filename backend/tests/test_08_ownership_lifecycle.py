"""Ownership continuity and the full intervention lifecycle (service level,
isolated databases so each scenario is deterministic and independent).

Covers: mutual-exclusion claims, handover accountability before acceptance,
counselor disqualification, confirmation-gated closing, reopening after close,
same-stopwork merge vs cross-student rejection, withdrawal preserving measures,
credit hints that never deduct credit, serious-risk transfer acceptance, and
company-contact replacement revoking the old login's visibility.
"""
from __future__ import annotations

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.models import (
    Company,
    CompanyContact,
    InterventionRecord,
    Setting,
    User,
    WeeklyReport,
)
from app.services import clock as clk
from app.services import intervention as iv


def _world(db_path, n_students=3):
    db_path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(f"sqlite:///{db_path}",
                           connect_args={"check_same_thread": False}, future=True)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, autoflush=False, future=True)
    db = Session()
    for k, v in clk.DEFAULTS.items():
        db.add(Setting(key=k, value=v))
    company = Company(code="C1", name="虚构公司")
    db.add(company)
    db.flush()
    contact = CompanyContact(company_id=company.id, name="联系人甲", phone="1")
    db.add(contact)
    db.flush()
    a = User(username="a", password="x", display_name="辅导员A", role="counselor", is_active=True)
    b = User(username="b", password="x", display_name="辅导员B", role="counselor", is_active=True)
    admin = User(username="adm", password="x", display_name="学院管理员",
                 role="college_admin", is_active=True)
    company_user = User(username="comp", password="x", display_name="联系人甲账号",
                        role="company", is_active=True, contact_id=contact.id)
    db.add_all([a, b, admin, company_user])
    db.flush()
    from app.models import CounselorQualification, InternshipApproval
    db.add_all([
        CounselorQualification(counselor_id=a.id, is_qualified=True),
        CounselorQualification(counselor_id=b.id, is_qualified=True),
    ])
    students = []
    for i in range(n_students):
        s = User(username=f"s{i}", password="x", display_name=f"学生{i}",
                 role="student", is_active=True)
        db.add(s)
        students.append(s)
    db.flush()
    for s in students:
        db.add(InternshipApproval(
            student_id=s.id, company_id=company.id, contact_id=contact.id,
            fixed_counselor_id=a.id, position_title="助理", mentor_name="导师",
            mentor_contact="1", start_day=0, end_day=60, allowed_tasks="任务",
            status="approved",
        ))
    db.commit()
    return db, dict(a=a, b=b, admin=admin, company_user=company_user,
                    contact=contact, company=company, students=students)


def _report(student, **over):
    payload = {"week_no": 1, "summary": "接报", "need_coordination": True}
    payload.update(over)
    return payload


# --------------------------------------------------------------------------- #
# Duty-pool claim mutual exclusion
# --------------------------------------------------------------------------- #
def test_duplicate_claim_only_one_wins(tmp_path):
    db, w = _world(tmp_path / "claim.db")
    clk.set_responsibility_mode(db, "pool")
    db.commit()
    event, _ = iv.file_report(db, w["students"][0], _report(w["students"][0]))
    db.commit()
    assert event.current_owner_id is None
    iv.claim_event(db, w["a"], event.id)
    db.commit()
    # Second counselor racing for the same case loses; responsibility is singular.
    with pytest.raises(iv.ConflictError):
        iv.claim_event(db, w["b"], event.id)
    # The loser may still collaborate when explicitly authorised by the owner.
    iv.grant_collaborator(db, w["a"], event.id, w["b"].id)
    db.commit()
    assert iv._has_private_access(db, w["b"], event) is True


def test_pool_requires_claim_while_fixed_is_preassigned(tmp_path):
    db, w = _world(tmp_path / "modes.db")
    # Fixed mode: already owned, claiming is meaningless.
    clk.set_responsibility_mode(db, "fixed")
    db.commit()
    ev_fixed, _ = iv.file_report(db, w["students"][0], _report(w["students"][0]))
    db.commit()
    assert ev_fixed.current_owner_id == w["a"].id
    with pytest.raises(ValueError):
        iv.claim_event(db, w["b"], ev_fixed.id)


# --------------------------------------------------------------------------- #
# Handover: old owner accountable until the receiver accepts
# --------------------------------------------------------------------------- #
def test_handover_acceptance_transfers_ownership(tmp_path):
    db, w = _world(tmp_path / "handover.db")
    event, _ = iv.file_report(db, w["students"][0], _report(w["students"][0]))
    db.commit()
    h = iv.create_handover(
        db, w["a"], event.id, w["b"].id, reason="请假",
        measures_done="已电话联系企业", unverified_facts="停工是否复产未核",
        next_review_point="第30分钟复查",
    )
    db.commit()
    db.refresh(event)
    # Before acceptance the old owner remains accountable.
    assert event.current_owner_id == w["a"].id
    assert h.status == "pending"
    iv.respond_handover(db, w["b"], h.id, True, "我接收")
    db.commit()
    db.refresh(event)
    assert event.current_owner_id == w["b"].id


def test_handover_rejection_keeps_old_owner_accountable(tmp_path):
    db, w = _world(tmp_path / "reject.db")
    event, _ = iv.file_report(db, w["students"][0], _report(w["students"][0]))
    db.commit()
    h = iv.create_handover(
        db, w["a"], event.id, w["b"].id, reason="请假",
        measures_done="x", unverified_facts="y", next_review_point="z",
    )
    db.commit()
    iv.respond_handover(db, w["b"], h.id, False, "手头案件已满")
    db.commit()
    db.refresh(event)
    assert event.current_owner_id == w["a"].id  # never bounced to an unowned list
    assert h.status == "rejected"


# --------------------------------------------------------------------------- #
# Counselor disqualification
# --------------------------------------------------------------------------- #
def test_disqualified_counselor_cannot_claim_and_open_cases_remain(tmp_path):
    db, w = _world(tmp_path / "disq.db")
    clk.set_responsibility_mode(db, "pool")
    db.commit()
    event, _ = iv.file_report(db, w["students"][0], _report(w["students"][0]))
    db.commit()
    iv.set_counselor_qualification(db, w["admin"], w["a"].id, False, "年度考核不合格")
    db.commit()
    db.refresh(w["a"])
    assert w["a"].is_active is False
    with pytest.raises(PermissionError):
        iv.claim_event(db, w["a"], event.id)
    # The case is untouched (not auto-completed) and B can still claim it.
    iv.claim_event(db, w["b"], event.id)
    db.commit()
    db.refresh(event)
    assert event.current_owner_id == w["b"].id


# --------------------------------------------------------------------------- #
# Confirmation-gated closing
# --------------------------------------------------------------------------- #
def test_close_requires_student_confirmation(tmp_path):
    db, w = _world(tmp_path / "close.db")
    student = w["students"][0]
    event, _ = iv.file_report(db, student, _report(student))
    db.commit()
    iv.record_contact(db, w["a"], event.id, "联系企业")
    iv.record_measure(db, w["a"], event.id, "恢复在岗导师", "魏工", "第20分钟复查")
    db.commit()
    # No confirmation yet -> cannot close.
    with pytest.raises(PermissionError):
        iv.close_event(db, w["a"], event.id, "尝试结案")
    conf = iv.request_confirmation(db, w["a"], event.id, "已恢复导师值守并复查")
    db.commit()
    # Pending (no reply) still blocks closing.
    with pytest.raises(PermissionError):
        iv.close_event(db, w["a"], event.id, "学生还没回")
    # Rejection records the disagreement and returns to negotiation.
    iv.respond_confirmation(db, student, conf.id, False, "实际仍无人带教")
    db.commit()
    db.refresh(event)
    assert event.status == "negotiating"
    # Re-request and the student accepts; now close is allowed.
    conf2 = iv.request_confirmation(db, w["a"], event.id, "改派导师并现场确认")
    db.commit()
    iv.respond_confirmation(db, student, conf2.id, True, "确认恢复")
    db.commit()
    closed = iv.close_event(db, w["a"], event.id, "措施落实并经学生确认")
    db.commit()
    assert closed.status == "closed" and closed.closed_minute is not None


def test_reopen_after_close_creates_followup_event(tmp_path):
    db, w = _world(tmp_path / "reopen.db")
    student = w["students"][0]
    event, _ = iv.file_report(db, student, _report(student))
    db.commit()
    iv.record_measure(db, w["a"], event.id, "m", "r", "p")
    conf = iv.request_confirmation(db, w["a"], event.id, "措施")
    db.commit()
    iv.respond_confirmation(db, student, conf.id, True, "ok")
    db.commit()
    iv.close_event(db, w["a"], event.id, "结案")
    db.commit()
    # Same problem happens again -> a follow-up event linked to the closed one.
    follow, report = iv.file_report(
        db, student, _report(student, event_id=event.id, stopwork=True, summary="再次停工")
    )
    db.commit()
    assert follow.id != event.id
    assert follow.reopened_from_id == event.id
    assert follow.status == "reopened"


# --------------------------------------------------------------------------- #
# Merge: same student / same stopwork only
# --------------------------------------------------------------------------- #
def test_merge_same_stopwork_and_reject_cross_student(tmp_path):
    db, w = _world(tmp_path / "merge.db", n_students=2)
    s0, s1 = w["students"]
    e1, r1 = iv.file_report(db, s0, _report(s0, stopwork=True, summary="停工报告一"))
    e2, r2 = iv.file_report(db, s0, _report(s0, stopwork=True, summary="停工报告二"))
    other, _ = iv.file_report(db, s1, _report(s1, stopwork=True, summary="另一学生停工"))
    db.commit()
    # Keyword similarity across different students must never auto/merge.
    with pytest.raises(ValueError):
        iv.merge_events(db, w["admin"], e1.id, other.id)
    target = iv.merge_events(db, w["a"], e1.id, e2.id)
    db.commit()
    db.refresh(e2)
    assert target.id == e1.id and e2.merged_into_id == e1.id
    # Both original reports survive and now hang off the surviving event.
    reports = db.query(WeeklyReport).filter(WeeklyReport.event_id == e1.id).all()
    assert {r.id for r in reports} == {r1.id, r2.id}


# --------------------------------------------------------------------------- #
# Withdrawal never erases measures already taken
# --------------------------------------------------------------------------- #
def test_withdraw_keeps_measures_and_other_facts(tmp_path):
    db, w = _world(tmp_path / "withdraw.db")
    student = w["students"][0]
    event, report = iv.file_report(db, student, _report(student))
    db.commit()
    iv.record_measure(db, w["a"], event.id, "已介入协商", "安岚", "第15分钟复查")
    db.commit()
    iv.withdraw_report(db, student, report.id, "信息填错，撤回这份周报")
    db.commit()
    db.refresh(report)
    assert report.status == "withdrawn"
    kinds = [r.kind for r in db.query(InterventionRecord)
             .filter(InterventionRecord.event_id == event.id).all()]
    assert "measure" in kinds and "withdraw" in kinds
    db.refresh(event)
    assert event.status != "closed"


# --------------------------------------------------------------------------- #
# Credit hint: no automatic deduction, separate college review
# --------------------------------------------------------------------------- #
def test_task_change_only_raises_credit_hint(tmp_path):
    db, w = _world(tmp_path / "credit.db")
    student = w["students"][0]
    event, _ = iv.file_report(db, student, _report(
        student, task_change=True, summary="任务变了",
        reported_task_text="被安排做与批准清单无关的搬运", credit_item_code="S401"))
    db.commit()
    detail = iv.event_detail(db, w["a"], event)
    assert len(detail["credit_hints"]) == 1
    hint = detail["credit_hints"][0]
    assert hint["item_code"] == "S401" and hint["status"] == "pending"
    iv.review_credit_hint(db, w["admin"], hint["id"], "学院另审真实成果，维持原正式预审，不扣分")
    db.commit()
    detail = iv.event_detail(db, w["a"], event)
    assert detail["credit_hints"][0]["status"] == "college_reviewed"


# --------------------------------------------------------------------------- #
# Serious risk: explicit acceptance state, auto-receipt != resolved
# --------------------------------------------------------------------------- #
def test_serious_escalation_must_be_accepted_before_close(tmp_path):
    db, w = _world(tmp_path / "esc.db")
    student = w["students"][0]
    event, _ = iv.file_report(db, student, _report(
        student, severity="serious", stopwork=True,
        escalation_reason="疑似劳动安全严重风险"))
    db.commit()
    assert event.transfer_status == "pending" and event.escalated is True
    detail = iv.event_detail(db, w["a"], event)
    esc = detail["escalations"][0]
    assert esc["status"] == "received"  # automatic receipt only
    iv.record_measure(db, w["a"], event.id, "现场处置", "专班", "立即复查")
    conf = iv.request_confirmation(db, w["a"], event.id, "风险解除措施")
    db.commit()
    iv.respond_confirmation(db, student, conf.id, True, "确认安全")
    db.commit()
    # Even with confirmation, an un-accepted serious transfer cannot close.
    with pytest.raises(PermissionError):
        iv.close_event(db, w["a"], event.id, "试图结案")
    iv.accept_escalation(db, w["admin"], esc["id"], "专班正式受理并接管")
    db.commit()
    db.refresh(event)
    assert event.transfer_status == "accepted"
    iv.close_event(db, w["a"], event.id, "专班受理且措施落实后结案")
    db.commit()
    db.refresh(event)
    assert event.status == "closed"


# --------------------------------------------------------------------------- #
# Admin forced reassignment when the owner cannot act (disqualified / absent)
# --------------------------------------------------------------------------- #
def test_admin_reassign_keeps_case_open_and_records_handover(tmp_path):
    db, w = _world(tmp_path / "reassign.db")
    student = w["students"][0]
    event, _ = iv.file_report(db, student, _report(student))
    db.commit()
    assert event.current_owner_id == w["a"].id
    # Counselor A loses qualification (and their login is deactivated).
    iv.set_counselor_qualification(db, w["admin"], w["a"].id, False, "失格")
    db.commit()
    # The college reassigns to a qualified receiver; the case is not closed.
    h = iv.admin_reassign(
        db, w["admin"], event.id, w["b"].id, reason="责任人失格",
        measures_done="已联系企业", unverified_facts="复产未核", next_review_point="第20分钟复查",
    )
    db.commit()
    db.refresh(event)
    assert h.status == "accepted"
    assert event.current_owner_id == w["b"].id and event.status != "closed"
    kinds = [r.kind for r in db.query(InterventionRecord)
             .filter(InterventionRecord.event_id == event.id).all()]
    assert "handover" in kinds and "handover_accept" in kinds


# --------------------------------------------------------------------------- #
# Company contact replacement removes the old contact's access
# --------------------------------------------------------------------------- #
def test_contact_replacement_revokes_old_visibility(tmp_path):
    db, w = _world(tmp_path / "contact.db")
    student = w["students"][0]
    event, _ = iv.file_report(db, student, _report(
        student, attachments=[{"visibility": "college_private", "title": "私密", "content": "x"},
                              {"visibility": "company_visible", "title": "事实", "content": "y"}]))
    db.commit()
    # Old contact can read the public projection before replacement.
    view = iv.company_view(db, w["company_user"], event)
    assert view["private_note_visible"] is False
    iv.replace_company_contact(db, w["admin"], w["company"].id, "联系人乙", "2", "企业更换联系人")
    db.commit()
    db.refresh(w["company_user"])
    db.refresh(w["contact"])
    assert w["company_user"].is_active is False and w["contact"].is_active is False
    with pytest.raises(PermissionError):
        iv.add_company_fact(db, w["company_user"], event.id, "事实", "旧联系人试图提交")
    with pytest.raises(PermissionError):
        iv.company_view(db, w["company_user"], event)
