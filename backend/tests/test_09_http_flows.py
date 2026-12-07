"""End-to-end HTTP flows for the headline demo scenarios:

- a company claim ("已解决") contradicted by the student report — the
  counselor verifies both and the case is not auto-resolved;
- duty-pool duplicate claim returns 409, collaboration needs authorisation;
- a new student reply arriving while a handover is pending stays attached;
- the full fixed-mode loop contact -> verify -> measure -> review ->
  confirmation -> close driven on the simulated clock.
"""
from __future__ import annotations

from conftest import advance, file_report, set_mode


def test_company_claim_contradicted_by_report_full_loop(client, auth):
    student = auth["tangyue"]
    r = file_report(client, student, {
        "week_no": 1, "summary": "本周正常", "stopwork": True,
        "reported_task_text": "企业口头说复产，实际仍无导师、未安排岗位任务",
        "attachments": [
            {"visibility": "college_private", "title": "私密：担心被报复", "content": "p"},
            {"visibility": "company_visible", "title": "停工天数", "content": "已停工3天"},
        ],
    })
    event_id = r.json()["event_id"]

    # Company says it is solved — this cannot confirm on the student's behalf.
    fact = client.post(f"/api/internship/company/events/{event_id}/facts",
                       headers=auth["qi"],
                       json={"task_fact": "生产线复产", "claim": "企业称问题已解决"})
    assert fact.status_code == 200

    # Counselor A is the fixed owner and runs the accountable loop.
    assert client.post(f"/api/internship/events/{event_id}/contact",
                       headers=auth["counselor_a"],
                       json={"detail": "电话联系在岗导师与学生"}).status_code == 200
    verify = client.post(f"/api/internship/events/{event_id}/verify",
                         headers=auth["counselor_a"], json={
                             "approved_fact": "批准为算法工程助理，在岗导师邵工带教",
                             "actual_change": "临时无导师值守且停工",
                             "conclusion": "企业称已解决与学生报告相反，以现场核实为准，条件未恢复",
                         })
    assert verify.status_code == 200
    advance(client, auth["college"], 10)
    assert client.post(f"/api/internship/events/{event_id}/measure",
                       headers=auth["counselor_a"], json={
                           "measure": "要求企业48小时内恢复邵工带教并补发任务",
                           "responsible_person": "祁经理",
                           "next_review_point": "第20分钟复查",
                       }).status_code == 200
    advance(client, auth["college"], 10)
    assert client.post(f"/api/internship/events/{event_id}/review",
                       headers=auth["counselor_a"],
                       json={"finding": "导师已到岗，任务恢复，与批准条件一致"}).status_code == 200

    req = client.post(f"/api/internship/events/{event_id}/request-confirmation",
                      headers=auth["counselor_a"],
                      json={"measure_summary": "恢复邵工带教并补发批准范围内任务"})
    conf_id = req.json()["confirmation_id"]
    # Closing before the student replies is refused.
    blocked = client.post(f"/api/internship/events/{event_id}/close",
                          headers=auth["counselor_a"], json={"note": "x"})
    assert blocked.status_code == 403
    client.post(f"/api/internship/confirmations/{conf_id}/respond",
                headers=student, json={"accept": True, "note": "确认恢复带教"})
    closed = client.post(f"/api/internship/events/{event_id}/close",
                         headers=auth["counselor_a"],
                         json={"note": "措施可核且学生确认，结案"})
    assert closed.status_code == 200 and closed.json()["status"] == "closed"

    detail = client.get(f"/api/internship/events/{event_id}",
                        headers=auth["counselor_a"]).json()
    kinds = [x["kind"] for x in detail["records"]]
    assert {"contact", "verify", "measure", "review", "company_fact",
            "student_confirm", "close"} <= set(kinds)
    verify_detail = next(x["detail"] for x in detail["records"] if x["kind"] == "verify")
    assert "相反" in verify_detail


def test_pool_duplicate_claim_conflict_and_collaboration(client, auth, ids):
    set_mode(client, auth["college"], "pool")
    try:
        r = file_report(client, auth["shenbo"],
                        {"week_no": 1, "summary": "无人指导", "no_mentor": True})
        event_id = r.json()["event_id"]
        first = client.post(f"/api/internship/events/{event_id}/claim",
                            headers=auth["counselor_a"])
        assert first.status_code == 200
        # The second counselor cannot take the same case.
        second = client.post(f"/api/internship/events/{event_id}/claim",
                             headers=auth["counselor_b"])
        assert second.status_code == 409
        # Explicit authorisation lets the loser collaborate.
        collab = client.post(f"/api/internship/events/{event_id}/collaborator",
                             headers=auth["counselor_a"],
                             json={"user_id": ids["counselor_b"]})
        assert collab.status_code == 200
    finally:
        set_mode(client, auth["college"], "fixed")


def test_new_reply_while_handover_pending_is_kept_and_owner_transfers(client, auth, ids):
    r = file_report(client, auth["luoyan"],
                    {"week_no": 1, "summary": "任务变化", "task_change": True})
    event_id = r.json()["event_id"]
    handover = client.post("/api/internship/handovers", headers=auth["counselor_a"], json={
        "event_id": event_id, "to_counselor_id": ids["counselor_b"],
        "reason": "请假", "measures_done": "已联系企业",
        "unverified_facts": "新任务是否在允许清单内未核",
        "next_review_point": "第15分钟复查",
    })
    assert handover.status_code == 200
    # A new report arrives while the handover is still pending.
    reply = file_report(client, auth["luoyan"], {
        "event_id": event_id, "week_no": 2, "summary": "补充：仍在做清单外任务",
        "task_change": True,
    })
    assert reply.status_code == 200 and reply.json()["event_id"] == event_id

    hid = handover.json()["handover_id"]
    accepted = client.post(f"/api/internship/handovers/{hid}/respond",
                           headers=auth["counselor_b"],
                           json={"accept": True, "note": "接收，含新增回复"})
    assert accepted.status_code == 200
    detail = client.get(f"/api/internship/events/{event_id}",
                        headers=auth["counselor_b"]).json()
    assert detail["event"]["current_owner_id"] == ids["counselor_b"]
    assert len(detail["reports"]) == 2  # the mid-transfer reply was preserved
