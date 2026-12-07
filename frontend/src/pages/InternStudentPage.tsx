import { useCallback, useEffect, useState } from 'react'
import { api } from '../api'
import { useAuth } from '../auth'
import { ErrorCallout, InfoCallout } from '../components'
import InternEventTimeline from '../InternEventTimeline'
import type { ClockInfo, EventDetail, InterventionEvent, InternshipApproval, WeeklyReportView } from '../types'

interface AttachmentDraft { visibility: 'college_private' | 'company_visible'; title: string; content: string }

export default function InternStudentPage() {
  const { user } = useAuth()
  const [clock, setClock] = useState<ClockInfo | null>(null)
  const [approvals, setApprovals] = useState<InternshipApproval[]>([])
  const [events, setEvents] = useState<InterventionEvent[]>([])
  const [detail, setDetail] = useState<EventDetail | null>(null)
  const [myReports, setMyReports] = useState<WeeklyReportView[]>([])
  const [error, setError] = useState<string | null>(null)
  const [msg, setMsg] = useState<string | null>(null)

  const [form, setForm] = useState({
    week_no: 1, summary: '本周正常', task_change: false, no_mentor: false,
    stopwork: false, need_coordination: false, reported_task_text: '',
    severity: 'normal', credit_item_code: '', event_id: '' as string | number,
  })
  const [attachments, setAttachments] = useState<AttachmentDraft[]>([])

  const refresh = useCallback(async () => {
    const [c, ap, ev, rep] = await Promise.all([
      api.get<ClockInfo>('/api/internship/clock'),
      api.get<InternshipApproval[]>('/api/internship/approvals'),
      api.get<InterventionEvent[]>('/api/internship/events'),
      api.get<WeeklyReportView[]>('/api/internship/my-reports'),
    ])
    setClock(c); setApprovals(ap); setEvents(ev); setMyReports(rep)
  }, [])

  useEffect(() => { refresh().catch((e) => setError(e.message)) }, [refresh])

  const openEvent = useCallback(async (id: number) => {
    setError(null)
    try {
      const d = await api.get<EventDetail>(`/api/internship/events/${id}`)
      setDetail(d)
    } catch (e) { setError((e as Error).message) }
  }, [])

  const flash = (m: string) => { setMsg(m); setError(null); setTimeout(() => setMsg(null), 5000) }

  async function submit() {
    setError(null); setMsg(null)
    const payload = {
      ...form,
      event_id: form.event_id ? Number(form.event_id) : null,
      credit_item_code: form.task_change && form.credit_item_code ? form.credit_item_code : null,
      attachments: attachments.filter((a) => a.title.trim() || a.content.trim()),
    }
    try {
      const r = await api.post<{ event_id: number }>('/api/internship/reports', payload)
      flash(`已接报并形成/关联事件 #${r.event_id}；私密说明仅学院可见`)
      setAttachments([])
      setForm((f) => ({ ...f, reported_task_text: '', event_id: '', credit_item_code: '' }))
      await refresh()
      openEvent(r.event_id)
    } catch (e) { setError((e as Error).message) }
  }

  async function withdraw(reportId: number) {
    const reason = window.prompt('撤回原因（已采取措施与其他待处置事实不会被抹除）')
    if (!reason) return
    try {
      await api.post(`/api/internship/reports/${reportId}/withdraw`, { reason })
      flash('周报已撤回，事件与已采取措施保留')
      await refresh()
      if (detail) openEvent(detail.event.id)
    } catch (e) { setError((e as Error).message) }
  }

  async function respondConfirmation(confId: number, accept: boolean) {
    const note = window.prompt(accept ? '确认措施已落实的说明' : '请说明不接受的分歧点')
    if (note === null) return
    try {
      await api.post(`/api/internship/confirmations/${confId}/respond`, { accept, note })
      flash(accept ? '已确认，学院可据此结案' : '已记录分歧，学院将继续协调')
      if (detail) openEvent(detail.event.id)
      await refresh()
    } catch (e) { setError((e as Error).message) }
  }

  const pendingConf = detail?.confirmations.find((c) => c.status === 'pending')

  return (
    <div>
      <h1 className="page-title">学生周报与私密接报</h1>
      <p className="page-desc">
        “本周正常”不会取消你同时标记的无人指导/停工等结构化事实。对学院的私密说明企业永远看不到；
        企业称“已解决”也不能替你确认实践条件已恢复，须由你本人确认。
      </p>
      <ErrorCallout message={error} />
      {msg && <div className="callout success">✓ {msg}</div>}

      <div className="card">
        <div className="flex">
          <strong>模拟时钟：</strong> 第 {clock?.minute ?? 0} 分钟 ·
          责任组织：{clock?.mode === 'pool' ? '值班池逐案认领' : '固定导师'} ·
          首次处理目标 {clock?.sla_minutes ?? 90} 分钟
        </div>
      </div>

      {approvals.map((a) => (
        <div className="card" key={a.id}>
          <h2>学院批准的实习条件（对照基准）</h2>
          <table>
            <tbody>
              <tr><th>企业 / 岗位</th><td>{a.company_name} · {a.position_title}</td></tr>
              <tr><th>企业联系人</th><td>{a.contact_name}（{a.contact_phone}）</td></tr>
              <tr><th>在岗导师</th><td>{a.mentor_name}（{a.mentor_contact}）</td></tr>
              <tr><th>期间</th><td>第 {a.start_day} – {a.end_day} 日</td></tr>
              <tr><th>允许任务</th><td style={{ whiteSpace: 'pre-line' }}>{a.allowed_tasks}</td></tr>
              <tr><th>固定导师</th><td>{a.fixed_counselor_name}</td></tr>
            </tbody>
          </table>
        </div>
      ))}

      <div className="card">
        <h2>提交结构化周报 / 接报</h2>
        <div className="grid2">
          <div className="field"><label>第几周</label>
            <input type="number" value={form.week_no}
              onChange={(e) => setForm({ ...form, week_no: Number(e.target.value) })} /></div>
          <div className="field"><label>本周概述</label>
            <input value={form.summary} onChange={(e) => setForm({ ...form, summary: e.target.value })} /></div>
        </div>
        <div className="pill-row" style={{ marginBottom: 10 }}>
          {([
            ['task_change', '任务变化'], ['no_mentor', '无人指导'],
            ['stopwork', '停工'], ['need_coordination', '需学院协调'],
          ] as const).map(([key, label]) => (
            <button key={key} type="button"
              className={`btn small ${form[key] ? '' : 'secondary'}`}
              onClick={() => setForm({ ...form, [key]: !form[key] })}>
              {form[key] ? '✓ ' : ''}{label}
            </button>
          ))}
        </div>
        <div className="field"><label>任务变化/实际情况说明（结构化事实）</label>
          <textarea rows={2} value={form.reported_task_text}
            onChange={(e) => setForm({ ...form, reported_task_text: e.target.value })}
            placeholder="例如：岗位临时改成无导师值守、被安排做批准清单外的任务" /></div>
        <div className="grid2">
          <div className="field"><label>风险程度（严重风险将按预置流程转交处置专班）</label>
            <select value={form.severity} onChange={(e) => setForm({ ...form, severity: e.target.value })}>
              <option value="normal">普通事项</option>
              <option value="serious">严重风险（自动转交，回执≠解决）</option>
            </select></div>
          <div className="field"><label>关联到既有事件（可选；结案后再发生会自动立后续事件）</label>
            <select value={form.event_id} onChange={(e) => setForm({ ...form, event_id: e.target.value })}>
              <option value="">（新建事件）</option>
              {events.map((e) => <option key={e.id} value={e.id}>#{e.id} {e.title}</option>)}
            </select></div>
        </div>
        {form.task_change && (
          <div className="field"><label>可能影响的课程/实践项编号（只生成待核提示，不自动扣分）</label>
            <input value={form.credit_item_code}
              onChange={(e) => setForm({ ...form, credit_item_code: e.target.value })}
              placeholder="例如 S401" /></div>
        )}

        <h2 style={{ fontSize: 14 }}>附件（区分可见范围）</h2>
        {attachments.map((att, i) => (
          <div className="grid2" key={i} style={{ marginBottom: 8 }}>
            <div className="field">
              <label>可见范围</label>
              <select value={att.visibility}
                onChange={(e) => setAttachments(attachments.map((x, j) =>
                  j === i ? { ...x, visibility: e.target.value as AttachmentDraft['visibility'] } : x))}>
                <option value="college_private">学院私密（企业不可见）</option>
                <option value="company_visible">企业可见事实</option>
              </select>
            </div>
            <div className="field"><label>标题</label>
              <input value={att.title}
                onChange={(e) => setAttachments(attachments.map((x, j) => j === i ? { ...x, title: e.target.value } : x))} /></div>
            <div className="field" style={{ gridColumn: '1 / -1' }}><label>内容</label>
              <textarea rows={2} value={att.content}
                onChange={(e) => setAttachments(attachments.map((x, j) => j === i ? { ...x, content: e.target.value } : x))} />
              <button className="btn small danger" style={{ marginTop: 6 }}
                onClick={() => setAttachments(attachments.filter((_, j) => j !== i))}>删除该附件</button>
            </div>
          </div>
        ))}
        <div className="pill-row">
          <button className="btn small secondary"
            onClick={() => setAttachments([...attachments, { visibility: 'college_private', title: '', content: '' }])}>
            + 学院私密附件
          </button>
          <button className="btn small secondary"
            onClick={() => setAttachments([...attachments, { visibility: 'company_visible', title: '', content: '' }])}>
            + 企业可见事实
          </button>
        </div>
        <div style={{ marginTop: 12 }}><button className="btn" onClick={submit}>提交周报 / 接报</button></div>
      </div>

      <div className="card">
        <h2>我的接报事件</h2>
        <table>
          <thead><tr><th>#</th><th>标题</th><th>状态</th><th>责任人</th><th></th></tr></thead>
          <tbody>
            {events.map((e) => (
              <tr key={e.id}>
                <td>{e.id}</td><td>{e.title}</td>
                <td>{e.status}</td><td>{e.current_owner_name ?? '待认领'}</td>
                <td><button className="btn small" onClick={() => openEvent(e.id)}>查看</button></td>
              </tr>
            ))}
            {events.length === 0 && <tr><td colSpan={5} className="muted">暂无事件</td></tr>}
          </tbody>
        </table>
      </div>

      {detail && (
        <div className="card">
          <InternEventTimeline detail={detail} />
          {pendingConf && (
            <div className="callout warn" style={{ marginTop: 14 }}>
              学院请你确认措施（{pendingConf.measure_summary}）。请如实确认；不接受可说明分歧，学院会继续协调。
              <div className="pill-row" style={{ marginTop: 8 }}>
                <button className="btn small" onClick={() => respondConfirmation(pendingConf.id, true)}>确认已落实</button>
                <button className="btn small danger" onClick={() => respondConfirmation(pendingConf.id, false)}>不接受</button>
              </div>
            </div>
          )}
        </div>
      )}

      <div className="card">
        <h2>我的周报（撤回不抹除已采取措施）</h2>
        <table>
          <thead><tr><th>#</th><th>周</th><th>概述</th><th>标记</th><th>状态</th><th></th></tr></thead>
          <tbody>
            {myReports.map((r) => (
              <tr key={r.id}>
                <td>{r.id}</td><td>第{r.week_no}周</td><td>{r.summary}</td>
                <td className="muted">
                  {[r.task_change && '任务变化', r.no_mentor && '无人指导', r.stopwork && '停工', r.need_coordination && '需协调'].filter(Boolean).join('、') || '—'}
                </td>
                <td>{r.status === 'withdrawn' ? `已撤回：${r.withdraw_reason ?? ''}` : '在档'}</td>
                <td>{r.status === 'submitted' && <button className="btn small danger" onClick={() => withdraw(r.id)}>撤回</button>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}
