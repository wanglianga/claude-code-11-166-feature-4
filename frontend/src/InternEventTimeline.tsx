import { Badge } from './components'
import { eventStatusBadge, recordBadge, severityBadge, RISK_LABEL, TRANSFER_LABEL } from './internHelpers'
import type { EventDetail } from './types'

export default function InternEventTimeline({ detail }: { detail: EventDetail }) {
  const e = detail.event
  return (
    <div>
      <div className="flex" style={{ alignItems: 'flex-start' }}>
        <div style={{ flex: 1 }}>
          <strong style={{ fontSize: 15 }}>#{e.id} {e.title}</strong>
          <div className="muted">
            {e.student_name} · {e.company_name} · 岗位：{e.position_title} · 在岗导师：{e.mentor_name}
          </div>
          <div className="muted">类别：{RISK_LABEL[e.risk_category] ?? e.risk_category} · 模式：{e.responsibility_mode === 'fixed' ? '固定导师' : '值班池'}</div>
        </div>
        <div className="pill-row">
          {severityBadge(e.severity)}
          {eventStatusBadge(e.status)}
          {e.escalated && <Badge kind="red">转交：{TRANSFER_LABEL[e.transfer_status] ?? e.transfer_status}</Badge>}
        </div>
      </div>

      <div className="muted" style={{ margin: '8px 0' }}>
        责任人：{e.current_owner_name ?? '（值班池待认领）'} · 立案第{e.created_minute}分钟 ·
        首次处理：{e.first_response_minute !== null ? `第${e.first_response_minute}分钟` : '尚未处理'} ·
        结案：{e.closed_minute !== null ? `第${e.closed_minute}分钟` : '—'}
      </div>

      <Section title="结构化周报与附件">
        <table>
          <thead><tr><th>周</th><th>概述</th><th>标记</th><th>任务事实</th><th>状态</th></tr></thead>
          <tbody>
            {(detail.reports ?? detail.public_reports ?? []).map((r) => (
              <tr key={r.id}>
                <td>第{r.week_no}周</td>
                <td>{r.summary}</td>
                <td>
                  <div className="pill-row">
                    {r.task_change && <Badge kind="amber">任务变化</Badge>}
                    {r.no_mentor && <Badge kind="red">无人指导</Badge>}
                    {r.stopwork && <Badge kind="red">停工</Badge>}
                    {r.need_coordination && <Badge kind="blue">需协调</Badge>}
                  </div>
                </td>
                <td className="muted">{r.reported_task_text ?? '—'}</td>
                <td>{r.status === 'withdrawn'
                  ? <Badge kind="gray">已撤回（措施保留）</Badge>
                  : <Badge kind="green">在档</Badge>}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {detail.attachments && (
          <table style={{ marginTop: 8 }}>
            <thead><tr><th>可见范围</th><th>标题</th><th>内容</th></tr></thead>
            <tbody>
              {detail.attachments.map((a) => (
                <tr key={a.id}>
                  <td>{a.visibility === 'college_private'
                    ? <Badge kind="red">学院私密·企业不可见</Badge>
                    : <Badge kind="blue">企业可见事实</Badge>}</td>
                  <td>{a.title}</td><td className="muted">{a.content}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {detail.company_visible_attachments && (
          <table style={{ marginTop: 8 }}>
            <thead><tr><th>企业可见事实</th><th>内容</th></tr></thead>
            <tbody>
              {detail.company_visible_attachments.map((a) => (
                <tr key={a.id}><td>{a.title}</td><td className="muted">{a.content}</td></tr>
              ))}
            </tbody>
          </table>
        )}
        {detail.private_note_visible === false && (
          <div className="callout info" style={{ marginTop: 8 }}>
            企业视图：仅显示获准查看的任务事实，学生对学院的私密说明不在此呈现。
          </div>
        )}
      </Section>

      <Section title="企业核实的任务事实（不能代学生确认条件恢复）">
        {detail.company_facts.length === 0 ? <div className="muted">暂无</div> : (
          <table>
            <thead><tr><th>分钟</th><th>任务事实</th><th>企业说法</th></tr></thead>
            <tbody>
              {detail.company_facts.map((f) => (
                <tr key={f.id}><td>第{f.minute}分钟</td><td>{f.task_fact}</td><td>{f.claim}</td></tr>
              ))}
            </tbody>
          </table>
        )}
      </Section>

      <Section title="办理时间线（谁在何时做了什么，可还原）">
        <table>
          <thead><tr><th style={{ width: 90 }}>分钟</th><th style={{ width: 150 }}>动作</th><th>详情</th></tr></thead>
          <tbody>
            {detail.records.map((r) => (
              <tr key={r.id}>
                <td>第{r.minute}分钟</td><td>{recordBadge(r.kind)}</td><td className="muted">{r.detail}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Section>

      {detail.work_sessions && detail.work_sessions.length > 0 && (
        <Section title="模拟时钟人工占用">
          <table>
            <thead><tr><th>类型</th><th>开始</th><th>结束</th><th>分钟</th></tr></thead>
            <tbody>
              {detail.work_sessions.map((s) => (
                <tr key={s.id}>
                  <td>{s.kind === 'read_background' ? '读背景（值班池）' : '办理'}</td>
                  <td>第{s.start_minute}分钟</td><td>第{s.end_minute}分钟</td><td>{s.minutes}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Section>
      )}

      {detail.handovers && detail.handovers.length > 0 && (
        <Section title="责任交接">
          <table>
            <thead><tr><th>状态</th><th>原因</th><th>已办措施</th><th>未核事实</th><th>下一复查点</th></tr></thead>
            <tbody>
              {detail.handovers.map((h) => (
                <tr key={h.id}>
                  <td>{h.status === 'pending' ? <Badge kind="amber">待接收（旧责任仍可追）</Badge>
                    : h.status === 'accepted' ? <Badge kind="green">已接收</Badge>
                    : h.status === 'rejected' ? <Badge kind="red">已拒收</Badge>
                    : <Badge kind="gray">已撤销</Badge>}</td>
                  <td>{h.reason}</td><td className="muted">{h.measures_done}</td>
                  <td className="muted">{h.unverified_facts}</td><td className="muted">{h.next_review_point}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Section>
      )}

      {detail.confirmations && detail.confirmations.length > 0 && (
        <Section title="学生确认（不回复保持待确认）">
          <table>
            <thead><tr><th>措施摘要</th><th>状态</th><th>学生回复</th></tr></thead>
            <tbody>
              {detail.confirmations.map((c) => (
                <tr key={c.id}>
                  <td>{c.measure_summary}</td>
                  <td>{c.status === 'confirmed' ? <Badge kind="green">已确认</Badge>
                    : c.status === 'rejected' ? <Badge kind="red">不接受·继续协调</Badge>
                    : <Badge kind="amber">待确认</Badge>}</td>
                  <td className="muted">{c.student_note ?? '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Section>
      )}

      {detail.credit_hints && detail.credit_hints.length > 0 && (
        <Section title="学分/实践项待核提示（不自动扣分、不改正式预审）">
          <table>
            <thead><tr><th>项目</th><th>原因</th><th>状态</th><th>学院另审意见</th></tr></thead>
            <tbody>
              {detail.credit_hints.map((h) => (
                <tr key={h.id}>
                  <td className="mono">{h.item_code}</td><td className="muted">{h.reason}</td>
                  <td>{h.status === 'college_reviewed' ? <Badge kind="green">已另审</Badge> : <Badge kind="amber">待学院另审</Badge>}</td>
                  <td className="muted">{h.review_note ?? '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Section>
      )}

      {detail.escalations && detail.escalations.length > 0 && (
        <Section title="严重风险转交（自动回执≠已解决）">
          <table>
            <thead><tr><th>受理台</th><th>原因</th><th>受理状态</th><th>受理意见</th></tr></thead>
            <tbody>
              {detail.escalations.map((x) => (
                <tr key={x.id}>
                  <td>{x.target_desk}</td><td className="muted">{x.reason}</td>
                  <td>{x.status === 'resolved' ? <Badge kind="green">已解决</Badge>
                    : x.status === 'processing' ? <Badge kind="blue">已正式受理·办理中</Badge>
                    : <Badge kind="red">仅自动收件</Badge>}</td>
                  <td className="muted">{x.handler_note ?? '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Section>
      )}
    </div>
  )
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div style={{ marginTop: 14 }}>
      <h2 style={{ fontSize: 14, margin: '0 0 8px' }}>{title}</h2>
      {children}
    </div>
  )
}
