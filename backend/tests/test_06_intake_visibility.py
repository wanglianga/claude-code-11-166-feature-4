"""Intake & visibility: structured weekly reports, college-private vs
company-visible attachments, and hard visibility boundaries.

A weekly report saying "本周正常" does not cancel a separately reported
no-mentor/stopwork fact. A company only sees the task facts it is authorised to
see and can never read a student's private note to the college.
"""
from __future__ import annotations

from conftest import file_report


def _event_for(client, headers, student_event_id):
    return client.get(f"/api/internship/events/{student_event_id}", headers=headers)


def test_report_with_private_and_public_attachments(client, auth):
    r = file_report(client, auth["linxiao"], {
        "week_no": 3, "summary": "本周正常",
        "no_mentor": True,  # normal summary does not erase this structured flag
        "reported_task_text": "岗位临时改为无导师值守",
        "attachments": [
            {"visibility": "college_private", "title": "给辅导员的私密说明",
             "content": "我不想让企业看到：担心被穿小鞋"},
            {"visibility": "company_visible", "title": "排班事实",
             "content": "本周三个工作日无在岗导师签到"},
        ],
    })
    assert r.status_code == 200, r.text
    event_id = r.json()["event_id"]

    detail = _event_for(client, auth["counselor_a"], event_id).json()
    vis = {a["visibility"] for a in detail["attachments"]}
    assert vis == {"college_private", "company_visible"}
    report = detail["reports"][0]
    assert report["summary"] == "本周正常" and report["no_mentor"] is True

    # Company of the same company sees only the public attachment.
    company_view = _event_for(client, auth["qi"], event_id)
    assert company_view.status_code == 200
    body = company_view.json()
    assert body["private_note_visible"] is False
    assert len(body["company_visible_attachments"]) == 1
    assert all("私密" not in a["title"] for a in body["company_visible_attachments"])
    assert "attachments" not in body  # no private projection is even sent


def test_company_of_other_company_and_other_student_denied(client, auth):
    # shenbo is placed at company 2 (the base reached by contact tong).
    r = file_report(client, auth["shenbo"], {
        "week_no": 1, "summary": "停工", "stopwork": True,
        "attachments": [{"visibility": "college_private", "title": "私密", "content": "x"}],
    })
    event_id = r.json()["event_id"]

    # qi belongs to company 1 -> cannot read a company-2 case.
    assert _event_for(client, auth["qi"], event_id).status_code == 403
    # A different student cannot read someone else's case.
    assert _event_for(client, auth["linxiao"], event_id).status_code == 403
    # The owning company contact can read the public projection.
    ok = _event_for(client, auth["tong"], event_id)
    assert ok.status_code == 200
    assert ok.json()["private_note_visible"] is False


def test_company_cannot_use_counselor_actions_or_confirm(client, auth):
    r = file_report(client, auth["linxiao"], {
        "week_no": 4, "summary": "任务变化", "task_change": True,
    })
    event_id = r.json()["event_id"]
    # Company cannot record a contact/verification (college-only action).
    denied = client.post(f"/api/internship/events/{event_id}/contact",
                         headers=auth["qi"], json={"detail": "试图代办"})
    assert denied.status_code == 403


def test_company_fact_does_not_confirm_on_student_behalf(client, auth):
    r = file_report(client, auth["linxiao"], {
        "week_no": 5, "summary": "停工待协调", "stopwork": True,
    })
    event_id = r.json()["event_id"]
    fact = client.post(f"/api/internship/company/events/{event_id}/facts",
                       headers=auth["qi"],
                       json={"task_fact": "生产线已复产", "claim": "企业称问题已解决"})
    assert fact.status_code == 200
    detail = _event_for(client, auth["counselor_a"], event_id).json()
    kinds = [rec["kind"] for rec in detail["records"]]
    assert "company_fact" in kinds
    # The case is still open; a company claim never closes or confirms it.
    assert detail["event"]["status"] != "closed"
    assert detail["confirmations"] == []


def test_student_sees_only_own_events(client, auth, intern_ids):
    # Hanmei opens her own case first.
    r = file_report(client, auth["hanmei"], {"week_no": 1, "summary": "需协调",
                                             "need_coordination": True})
    assert r.status_code == 200
    mine = client.get("/api/internship/events", headers=auth["hanmei"]).json()
    assert mine, "该学生应有自己的事件"
    assert all(e["student_id"] == intern_ids["hanmei"] for e in mine)
    assert all(e["student_id"] != intern_ids["linxiao"] for e in mine)
