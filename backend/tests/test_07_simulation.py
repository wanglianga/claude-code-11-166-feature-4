"""Deterministic simulation of the headline six-case intake (service level).

Six students, all fixed to counselor A, file six independent ordinary items at
the same minute (minute 0). A and B are both qualified, hold the necessary
per-case materials, and can work from minute 0.

Fixed organisation (A handles all six serially, 10 min each, no background
read): last first-response at 60, total labour 60.

Duty pool (A and B take three each; each case costs 5 background-reading + 10
handling): last first-response at 45, total labour 90, first response 15.

Both meet the 90-minute first-response target; what changes is backlog
responsiveness versus the background-handover cost. Metrics are derived from
the recorded work sessions, never assumed.
"""
from __future__ import annotations

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.models import (
    Company,
    CompanyContact,
    CounselorQualification,
    InternshipApproval,
    Setting,
    User,
)
from app.services import clock as clk
from app.services import intervention as iv


def _isolated_db(db_path):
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
    contact = CompanyContact(company_id=company.id, name="联系人", phone="1")
    db.add(contact)
    db.flush()
    a = User(username="a", password="x", display_name="A", role="counselor", is_active=True)
    b = User(username="b", password="x", display_name="B", role="counselor", is_active=True)
    db.add_all([a, b])
    db.flush()
    db.add_all([
        CounselorQualification(counselor_id=a.id, is_qualified=True),
        CounselorQualification(counselor_id=b.id, is_qualified=True),
    ])
    students = []
    for i in range(6):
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
    return db, a, b, students


def _file_six(db, students):
    events = []
    for s in students:
        event, _ = iv.file_report(db, s, {
            "week_no": 1, "summary": "普通事项", "need_coordination": True,
        })
        events.append(event)
    db.commit()
    return events


@pytest.mark.parametrize("mode", ["fixed", "pool"])
def test_six_case_simulation_meets_sla(tmp_path, mode):
    db, a, b, students = _isolated_db(tmp_path / f"{mode}.db")
    clk.set_responsibility_mode(db, mode)
    db.commit()
    events = _file_six(db, students)
    assert clk.now_minute(db) == 0

    if mode == "fixed":
        # A owns all six from intake and handles them serially, 10 min each.
        assert all(e.current_owner_id == a.id for e in events)
        for e in events:
            iv.record_contact(db, a, e.id, "联系学生")
            db.commit()
            clk.advance(db, 10)
            db.commit()
        metrics = iv.case_metrics(db)
        assert metrics["total_labor_minutes"] == 60
        first_responses = sorted(c["first_response_minute"] - c["created_minute"]
                                 for c in metrics["cases"])
        assert first_responses == [10, 20, 30, 40, 50, 60]
        assert max(first_responses) == 60
        assert metrics["within_sla"] == 6
    else:
        # Unowned pool cases; A and B each claim three, then work in parallel
        # rounds: at each clock value both handle one case, then the clock
        # advances by the per-case 15-minute cost.
        assert all(e.current_owner_id is None for e in events)
        a_events, b_events = events[:3], events[3:]
        for e in a_events:
            iv.claim_event(db, a, e.id)
        for e in b_events:
            iv.claim_event(db, b, e.id)
        db.commit()
        for round_idx in range(3):
            iv.record_contact(db, a, a_events[round_idx].id, "读背景后联系学生")
            iv.record_contact(db, b, b_events[round_idx].id, "读背景后联系学生")
            db.commit()
            clk.advance(db, 15)  # read 5 + handle 10, both finish together
            db.commit()
        metrics = iv.case_metrics(db)
        assert metrics["total_labor_minutes"] == 90  # 6 * (5 + 10)
        first_responses = sorted(c["first_response_minute"] - c["created_minute"]
                                 for c in metrics["cases"])
        assert first_responses == [15, 15, 30, 30, 45, 45]
        assert max(first_responses) == 45
        assert min(first_responses) == 15  # pool first response = read 5 + handle 10
        assert metrics["within_sla"] == 6


def test_fixed_first_response_is_10_pool_is_15(tmp_path):
    # The "首件分别 10 与 15" comparison across the two organisations.
    for mode, expected_first in (("fixed", 10), ("pool", 15)):
        db, a, b, students = _isolated_db(tmp_path / f"single-{mode}.db")
        clk.set_responsibility_mode(db, mode)
        db.commit()
        events = _file_six(db, students)
        if mode == "pool":
            iv.claim_event(db, a, events[0].id)
            db.commit()
        iv.record_contact(db, a, events[0].id, "x")
        db.commit()
        db.refresh(events[0])
        assert events[0].first_response_minute == expected_first
