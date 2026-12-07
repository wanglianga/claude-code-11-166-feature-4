"""Idempotent demo seed: fictional departments, local accounts, one program
with a controlled requirement tree, and grade facts covering every scenario
the task asks to be demonstrable."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from .database import Base, engine
from .models import (
    ClassificationCandidate,
    Company,
    CompanyContact,
    CounselorQualification,
    Course,
    Department,
    GradeFact,
    InternshipApproval,
    Program,
    RequirementNode,
    Setting,
    Substitution,
    User,
)


def init_db() -> None:
    Base.metadata.create_all(engine)
    from .database import SessionLocal
    db = SessionLocal()
    try:
        if db.scalars(select(User)).first() is not None:
            return
        _seed(db)
        db.commit()
    finally:
        db.close()


def _add_grade(db, student_id, code, status, half, attempt, term, day, note=None):
    db.add(GradeFact(
        student_id=student_id, course_code=code, status=status,
        half_credits=half, attempt=attempt, term=term,
        recorded_day=day, note=note,
    ))


def _seed(db: Session) -> None:
    # --------------------------------------------------------------- departments
    d1 = Department(code="FICT", name="虚构智能科学与技术学院")
    d2 = Department(code="FHUM", name="虚构人文与通识学院")
    db.add_all([d1, d2])
    db.flush()

    # --------------------------------------------------------------- courses
    courses = [
        Course(code="X101", name="跨学科方法论", half_credits=6, department_id=d1.id),
        Course(code="Y102", name="数理基础", half_credits=6, department_id=d1.id),
        Course(code="Z103", name="前沿专题研讨", half_credits=6, department_id=d1.id),
        Course(code="H050", name="人文工坊（半学分）", half_credits=1, department_id=d2.id),
        Course(code="H051", name="科技伦理研讨（半学分）", half_credits=1, department_id=d2.id),
        Course(code="H052", name="学术写作（半学分）", half_credits=1, department_id=d2.id),
        Course(code="R201", name="程序设计实践", half_credits=6, department_id=d1.id),
        # 同名不同课号：两门“独立研究”互不等价
        Course(code="N301", name="独立研究", half_credits=4, department_id=d1.id),
        Course(code="N302", name="独立研究", half_credits=4, department_id=d2.id),
        Course(code="S401", name="校外实践学分课", half_credits=4, department_id=d1.id),
    ]
    db.add_all(courses)

    # --------------------------------------------------------------- program tree
    prog = Program(name="智能科技与人文交叉培养方案", version="2024版",
                   department_id=d1.id, active=True)
    db.add(prog)
    db.flush()

    def node(**kw):
        n = RequirementNode(program_id=prog.id, **kw)
        db.add(n)
        db.flush()
        return n

    root = node(code="ROOT", title="毕业要求总纲", node_type="all", sort_order=0)
    foundation = node(code="FOUNDATION", title="基础必修（至少3学分）",
                      node_type="credits", min_half_credits=6,
                      parent_id=root.id, sort_order=1)
    f_leaf = node(code="FOUNDATION_LEAF", title="基础课认可叶子（允许 X101、Y102）",
                  node_type="leaf", allowed_course_codes="X101,Y102",
                  parent_id=foundation.id, sort_order=0)
    elective = node(code="ELECTIVE", title="选修（至少3学分）",
                    node_type="credits", min_half_credits=6,
                    parent_id=root.id, sort_order=2)
    e_leaf = node(code="ELECTIVE_LEAF", title="选修课认可叶子（允许 X101、Z103）",
                  node_type="leaf", allowed_course_codes="X101,Z103",
                  parent_id=elective.id, sort_order=0)
    atleast = node(code="AT_LEAST", title="至少完成1个子组（叶子直接挂在该节点下）",
                   node_type="at_least", min_groups=1,
                   parent_id=root.id, sort_order=3)
    ga_leaf = node(code="GROUP_A_LEAF", title="子组A叶子（允许 H050、H052 半学分课）",
                   node_type="leaf", allowed_course_codes="H050,H052",
                   parent_id=atleast.id, sort_order=0)
    gb_leaf = node(code="GROUP_B_LEAF", title="子组B叶子（允许 H051、N301）",
                   node_type="leaf", allowed_course_codes="H051,N301",
                   parent_id=atleast.id, sort_order=1)

    # --------------------------------------------------------------- users
    linxiao = User(username="linxiao", password="123456", display_name="林晓（学生）",
                   role="student", department_id=d1.id, program_id=prog.id)
    wangmian = User(username="wangmian", password="123456", display_name="王勉（学生·边界案例）",
                    role="student", department_id=d1.id, program_id=prog.id)
    sudao = User(username="sudao", password="123456", display_name="苏辅导员",
                 role="counselor", department_id=d1.id)
    chen = User(username="chenadmin", password="123456", display_name="陈老师（学院管理员）",
                role="college_admin", department_id=d1.id)
    zhou = User(username="zhoufj", password="123456", display_name="周老师（基础审核员）",
                role="requirement_reviewer", department_id=d1.id,
                reviewer_node_id=foundation.id)
    wu = User(username="wuxx", password="123456", display_name="吴老师（选修审核员）",
              role="requirement_reviewer", department_id=d1.id,
              reviewer_node_id=elective.id)
    zheng = User(username="zhengjw", password="123456", display_name="郑老师（教务处）",
                 role="registrar", department_id=d1.id)
    sun = User(username="sunqt", password="123456", display_name="孙老师（子组审核员）",
               role="requirement_reviewer", department_id=d1.id,
               reviewer_node_id=atleast.id)
    db.add_all([linxiao, wangmian, sudao, chen, zhou, wu, zheng, sun])
    db.flush()

    # --------------------------------------------------------------- grade facts
    # Main scenario (the task's X/Y/Z example): X & Y passed on day 0, Z in progress.
    _add_grade(db, linxiao.id, "X101", "passed", 6, 1, "2025-2", 0)
    _add_grade(db, linxiao.id, "Y102", "passed", 6, 1, "2025-2", 0)
    _add_grade(db, linxiao.id, "Z103", "in_progress", 6, 1, "2026-1", 0)
    # unknown-status fact to show the fourth grade state
    _add_grade(db, linxiao.id, "H050", "unknown", 1, 1, "2025-1", 0,
               note="成绩尚未录入，状态未知")
    # one passed half-credit course so the at_least group can be satisfied
    _add_grade(db, linxiao.id, "H051", "passed", 1, 1, "2025-1", 0)

    # Edge-case student: half credits, repeat (one effective pass), same-name
    # different codes, failed/unknown states.
    _add_grade(db, wangmian.id, "H050", "passed", 1, 1, "2025-1", 0)
    _add_grade(db, wangmian.id, "H052", "passed", 1, 1, "2025-1", 0)
    _add_grade(db, wangmian.id, "H051", "passed", 1, 1, "2025-1", 0)
    _add_grade(db, wangmian.id, "Z103", "passed", 6, 1, "2025-2", 1)
    _add_grade(db, wangmian.id, "R201", "failed", 6, 1, "2025-1", 0,
               note="第一次重修前未通过")
    _add_grade(db, wangmian.id, "R201", "passed", 6, 2, "2025-2", 1,
               note="重修后有效通过，按方案只计一次")
    _add_grade(db, wangmian.id, "N301", "passed", 4, 1, "2025-2", 1)
    _add_grade(db, wangmian.id, "N302", "passed", 4, 1, "2025-2", 1,
               note="与 N301 同名但课号不同，不能按名字近似放行")
    _add_grade(db, wangmian.id, "S401", "passed", 4, 1, "2025-2", 1)
    _add_grade(db, wangmian.id, "X101", "in_progress", 6, 1, "2026-1", 2,
               note="在修不计为已得")

    # Per-student approved substitutions for the edge-case student. S401 alone
    # is only 2 credits, so R201 (the repeated-then-passed course) is also
    # approved to reach the 3-credit foundation threshold.
    db.add_all([
        Substitution(
            student_id=wangmian.id, program_id=prog.id,
            target_node_code="FOUNDATION_LEAF", source_course_code="S401",
            status="approved", created_day=1,
            reason="校外实践经学院批准替代基础课叶子（仅对本生、本方案有效）",
        ),
        Substitution(
            student_id=wangmian.id, program_id=prog.id,
            target_node_code="FOUNDATION_LEAF", source_course_code="R201",
            status="approved", created_day=1,
            reason="重修有效通过的实践课经批准计入基础课叶子",
        ),
    ])

    _seed_internship(db, d1, prog, linxiao, wangmian)


def _seed_internship(db: Session, d1: Department, prog: Program,
                     linxiao: User, wangmian: User) -> None:
    # --------------------------------------------------------------- settings
    db.add_all([
        Setting(key="sim_clock_minute", value="0"),
        Setting(key="responsibility_mode", value="fixed"),
        Setting(key="first_response_sla_minutes", value="90"),
        Setting(key="pool_read_minutes", value="5"),
        Setting(key="handle_minutes", value="10"),
    ])

    # --------------------------------------------------------------- counselors A / B
    counselor_a = User(username="counselor_a", password="123456",
                       display_name="安岚（辅导员A·固定导师）", role="counselor",
                       department_id=d1.id, is_active=True)
    counselor_b = User(username="counselor_b", password="123456",
                       display_name="柏舟（辅导员B·值班合格）", role="counselor",
                       department_id=d1.id, is_active=True)
    db.add_all([counselor_a, counselor_b])
    db.flush()
    db.add_all([
        CounselorQualification(counselor_id=counselor_a.id, is_qualified=True,
                               qualified_from_minute=0, note="合格，可接实习干预案件"),
        CounselorQualification(counselor_id=counselor_b.id, is_qualified=True,
                               qualified_from_minute=0, note="合格，可接实习干预案件"),
    ])

    # --------------------------------------------------------------- extra intern students
    extra = [
        ("hanmei", "韩梅（实习学生3）"),
        ("luoyan", "罗岩（实习学生4）"),
        ("shenbo", "沈博（实习学生5）"),
        ("tangyue", "唐月（实习学生6）"),
    ]
    students: list[User] = [linxiao, wangmian]
    for username, display in extra:
        u = User(username=username, password="123456", display_name=display,
                 role="student", department_id=d1.id, program_id=prog.id, is_active=True)
        db.add(u)
        students.append(u)
    db.flush()

    # --------------------------------------------------------------- companies & contacts
    comp1 = Company(code="FCOMP1", name="虚构数智科技有限公司", is_active=True)
    comp2 = Company(code="FCOMP2", name="虚构人文创意实践基地", is_active=True)
    db.add_all([comp1, comp2])
    db.flush()

    contact1 = CompanyContact(company_id=comp1.id, name="祁经理", phone="101-0001",
                              is_active=True, created_day=0, note="企业在岗联系人")
    contact2 = CompanyContact(company_id=comp2.id, name="童主管", phone="102-0002",
                              is_active=True, created_day=0, note="企业在岗联系人")
    db.add_all([contact1, contact2])
    db.flush()

    # Company-role logins, scoped to exactly one contact each.
    db.add_all([
        User(username="qicontact", password="123456", display_name="祁经理（企业联系人）",
             role="company", department_id=d1.id, is_active=True, contact_id=contact1.id),
        User(username="tongcontact", password="123456", display_name="童主管（企业联系人）",
             role="company", department_id=d1.id, is_active=True, contact_id=contact2.id),
    ])

    # --------------------------------------------------------------- approved internships
    positions = [
        (comp1, contact1, "数据分析助理", "在岗导师·魏工", "103-1001",
         "按批准清单做数据清洗与报表\n参加每周组会"),
        (comp1, contact1, "前端开发助理", "在岗导师·魏工", "103-1001",
         "在导师指导下维护内部页面\n编写接口联调用例"),
        (comp2, contact2, "人文活动策划助理", "在岗导师·何老师", "104-2002",
         "协助策划社区阅读活动\n整理活动归档材料"),
        (comp1, contact1, "测试工程助理", "在岗导师·魏工", "103-1001",
         "执行回归测试并记录缺陷\n不得独立变更生产配置"),
        (comp2, contact2, "新媒体运营助理", "在岗导师·何老师", "104-2002",
         "按批准选题撰写推文\n校对发布内容"),
        (comp1, contact1, "算法工程助理", "在岗导师·邵工", "103-1003",
         "在导师监督下做模型评测\n原始数据不得外发"),
    ]
    for idx, student in enumerate(students):
        comp, contact, title, mentor, mentor_phone, tasks = positions[idx]
        db.add(InternshipApproval(
            student_id=student.id, company_id=comp.id, contact_id=contact.id,
            fixed_counselor_id=counselor_a.id, position_title=title,
            mentor_name=mentor, mentor_contact=mentor_phone,
            start_day=0, end_day=60, allowed_tasks=tasks,
            status="approved", created_day=0,
            note="学院批准的实习条件：岗位、联系人、在岗导师、期间与允许任务",
        ))
