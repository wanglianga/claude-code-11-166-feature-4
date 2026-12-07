"""End-to-end smoke for the internship intake & risk-intervention module
against a running server (real HTTP).

Walks:
  1. student files a report with a college-private note + a company-visible fact;
  2. the company contact sees only the public fact and can never read the private
     note; a company "已解决" claim does not confirm on the student's behalf;
  3. the fixed counselor runs contact -> verify -> measure -> review, requests
     student confirmation; closing before confirmation is refused;
  4. the student confirms and the case closes;
  5. duty-pool duplicate claim is rejected (409) and serious-risk escalation
     shows an explicit "received, not resolved" acceptance state.

Usage: python scripts/smoke_internship.py [base_url]
"""
from __future__ import annotations

import sys

import httpx

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"
PW = "123456"


def login(c: httpx.Client, username: str) -> dict:
    r = c.post("/api/auth/login", json={"username": username, "password": PW})
    r.raise_for_status()
    return {"Authorization": f"Bearer {r.json()['token']}"}


def main() -> None:
    with httpx.Client(base_url=BASE, timeout=10) as c:
        student = login(c, "tangyue")
        counselor_a = login(c, "counselor_a")
        counselor_b = login(c, "counselor_b")
        qi = login(c, "qicontact")
        admin = login(c, "chenadmin")

        existing = c.get("/api/internship/events", headers=counselor_a).json()
        if existing:
            print("检测到既有实习事件，实习冒烟需要干净数据库（删除 SQLite 后重启）。")
            sys.exit(2)

        # 1. structured report with both visibility scopes.
        r = c.post("/api/internship/reports", headers=student, json={
            "week_no": 1, "summary": "本周正常", "stopwork": True,
            "reported_task_text": "岗位临时无导师值守且停工",
            "attachments": [
                {"visibility": "college_private", "title": "私密说明", "content": "担心被报复"},
                {"visibility": "company_visible", "title": "停工天数", "content": "已停工3天"},
            ],
        })
        r.raise_for_status()
        event_id = r.json()["event_id"]
        print(f"[接报] 形成事件 #{event_id}，含学院私密与企业可见附件")

        # 2. company visibility boundary.
        view = c.get(f"/api/internship/events/{event_id}", headers=qi).json()
        assert view["private_note_visible"] is False
        assert len(view["company_visible_attachments"]) == 1
        assert all(a["title"] != "私密说明" for a in view["company_visible_attachments"])
        print("[可见性] 企业只看到公开事实，私密说明不可见")

        c.post(f"/api/internship/company/events/{event_id}/facts", headers=qi, json={
            "task_fact": "生产线复产", "claim": "企业称问题已解决",
        }).raise_for_status()
        detail = c.get(f"/api/internship/events/{event_id}", headers=counselor_a).json()
        assert detail["event"]["status"] != "closed"
        print("[边界] 企业称已解决不会代学生确认，事件仍在办")

        # 3. fixed counselor accountable loop.
        c.post(f"/api/internship/events/{event_id}/contact", headers=counselor_a,
               json={"detail": "联系在岗导师与学生"}).raise_for_status()
        c.post(f"/api/internship/events/{event_id}/verify", headers=counselor_a, json={
            "approved_fact": "算法工程助理，邵工带教",
            "actual_change": "无导师值守、停工",
            "conclusion": "企业说法与学生报告相反，以现场核实为准，条件未恢复",
        }).raise_for_status()
        c.post("/api/internship/clock/advance", headers=admin, json={"minutes": 10}).raise_for_status()
        c.post(f"/api/internship/events/{event_id}/measure", headers=counselor_a, json={
            "measure": "48小时内恢复邵工带教并补发任务",
            "responsible_person": "祁经理", "next_review_point": "第20分钟复查",
        }).raise_for_status()
        c.post("/api/internship/clock/advance", headers=admin, json={"minutes": 10}).raise_for_status()
        c.post(f"/api/internship/events/{event_id}/review", headers=counselor_a,
               json={"finding": "导师到岗、任务恢复，与批准条件一致"}).raise_for_status()
        print("[办理] 联系→核实→措施→复查全链路留痕")

        req = c.post(f"/api/internship/events/{event_id}/request-confirmation",
                     headers=counselor_a,
                     json={"measure_summary": "恢复邵工带教并补发批准范围内任务"}).json()
        blocked = c.post(f"/api/internship/events/{event_id}/close",
                         headers=counselor_a, json={"note": "x"})
        assert blocked.status_code == 403
        print("[结案] 学生未确认前结案被拒绝（保持待确认）")

        # 4. student confirms, then close.
        c.post(f"/api/internship/confirmations/{req['confirmation_id']}/respond",
               headers=student, json={"accept": True, "note": "确认恢复带教"}).raise_for_status()
        closed = c.post(f"/api/internship/events/{event_id}/close",
                        headers=counselor_a, json={"note": "措施可核且学生确认，结案"}).json()
        assert closed["status"] == "closed"
        print("[结案] 学生确认后结案成功")

        # 5. duty-pool duplicate claim conflict.
        c.post("/api/internship/mode", headers=admin, json={"mode": "pool"}).raise_for_status()
        r = c.post("/api/internship/reports", headers=student, json={
            "week_no": 2, "summary": "无人指导", "no_mentor": True,
        })
        pool_event = r.json()["event_id"]
        assert c.post(f"/api/internship/events/{pool_event}/claim",
                      headers=counselor_a).status_code == 200
        conflict = c.post(f"/api/internship/events/{pool_event}/claim",
                          headers=counselor_b)
        assert conflict.status_code == 409
        print("[认领] 两人同时认领，仅一人取得责任（409 互斥）")

        # 6. serious-risk escalation acceptance state.
        r = c.post("/api/internship/reports", headers=student, json={
            "week_no": 3, "summary": "严重风险", "severity": "serious", "stopwork": True,
            "escalation_reason": "疑似劳动安全严重风险",
        })
        serious_event = r.json()["event_id"]
        esc = c.get("/api/internship/escalations", headers=admin).json()
        pending = next(e for e in esc if e["event_id"] == serious_event)
        assert pending["status"] == "received"
        c.post(f"/api/internship/escalations/{pending['id']}/accept",
               headers=admin, json={"note": "专班正式受理"}).raise_for_status()
        print("[转交] 严重风险先为自动收件，专班受理后状态变为已受理")

        metrics = c.get("/api/internship/metrics", headers=counselor_a).json()
        print(f"[指标] 总人工 {metrics['total_labor_minutes']} 分钟，SLA 内 {metrics['within_sla']} 件")
        c.post("/api/internship/mode", headers=admin, json={"mode": "fixed"}).raise_for_status()

    print("\nINTERNSHIP SMOKE E2E OK")


if __name__ == "__main__":
    main()
