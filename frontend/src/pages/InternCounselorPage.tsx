import { useCallback, useEffect, useState } from 'react'
import { api } from '../api'
import { useAuth } from '../auth'
import { ErrorCallout, InfoCallout } from '../components'
import InternEventTimeline from '../InternEventTimeline'
import { eventStatusBadge, severityBadge } from '../internHelpers'
import type { CaseMetrics, ClockInfo, CounselorInfo, EventDetail, InterventionEvent, TodoInfo } from '../types'

export default function InternCounselorPage() {
  const { user } = useAuth()
  const [clock, setClock] = useState<ClockInfo | null>(null)
  const [events, setEvents] = useState<InterventionEvent[]>([])
  const [todos, setTodos] = useState<TodoInfo | null>(null)
  const [counselors, setCounselors] = useState<CounselorInfo[]>([])
  const [metrics, setMetrics] = useState<CaseMetrics | null>(null)
  const [detail, setDetail] = useState<EventDetail | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [msg, setMsg] = useState<string | null>(null)

  const [contact, setContact] = useState('')
  const [verify, setVerify] = useState({ approved_fact: '', actual_change: '', conclusion: '' })
  const [measure, setMeasure] = useState({ measure: '', responsible_person: '', next_review_point: '' })
  const [review, setReview] = useState('')
  const [confirmText, setConfirmText] = useState('')
  const [closeText, setCloseText] = useState('')
  const [escalateReason, setEscalateReason] = useState('')
  const [handover, setHandover] = useState({
    to_counselor_id: 0, reason: '请假', measures_done: '', unverified_facts: '', next_review_point: '',
  })
  const [mergeSource, setMergeSource] = useState(0)

  const refresh = useCallback(async () => {
    const [c, ev, td, cs, mt] = await Promise.all([
      api.get<ClockInfo>('/api/internship/clock'),
      api.get<InterventionEvent[]>('/api/internship/events'),
      api.get<TodoInfo>('/api/internship/todos'),
      api.get<CounselorInfo[]>('/api/internship/counselors'),
      api.get<CaseMetrics>('/api/internship/metrics'),
    ])
    setClock(c); setEvents(ev); setTodos(td); setCounselors(cs); setMetrics(mt)
  }, [])

  useEffect(() => { refresh().catch((e) => setError(e.message)) }, [refresh])

  const flash = (m: string) => { setMsg(m); setError(null); setTimeout(() => setMsg(null), 5000) }
  const fail = (e: unknown) => setError((e as Error).message)

  const openEvent = useCallback(async (id: number) => {
    try { setDetail(await api.get<EventDetail>(`/api/internship/events/${id}`)) }
    catch (e) { fail(e) }
  }, [])

  async function advance() {
    try {
      const r = await api.post<{ minute: number }>('/api/internship/clock/advance', { minutes: 10 })
      flash(`模拟时钟推进到第 ${r.minute} 分钟`)
      await refresh()
      if (detail) openEvent(detail.event.id)
    } catch (e) { fail(e) }
  }

  async function call(path: string, body?: unknown, thenRefresh = true) {
    try {
      await api.post(path, body ?? {})
      if (thenRefresh) { await refresh(); if (detail) openEvent(detail.event.id) }
    } catch (e) { fail(e); throw e }
  }

  const selected = detail?.event
  const isOwner = selected?.current_owner_id === user?.id
  const incoming = todos?.incoming_handovers ?? []
  const others = counselors.filter((c) => c.id !== user?.id && c.is_qualified)

  return (
    <div>
      <h1 className="page-title">学院责任待办与风险干预</h1>
      <p className="page-desc">
        接报 → 联系核实 → 协商措施（负责人/复查点）→ 复查 → 严重转交/学生确认 → 结案，一环不少。
        值班池一经认领即负责到办结或正式交接；固定模式请假也须有接收人交接，账号停用绝不把待办标完成。
      </p>
      <ErrorCallout message={error} />
      {msg && <div className="callout success">✓ {msg}</div>}

      <div className="card">
        <div className="flex">
          <strong>模拟时钟：</strong> 第 {clock?.minute ?? 0} 分钟
          <button className="btn small" onClick={advance}>推进 10 分钟</button>
          <span className="muted">模式：{clock?.mode === 'pool' ? '值班池逐案认领' : '固定导师'} ·
            每件办理 {clock?.handle_minutes} 分钟 · 值班池另读背景 {clock?.read_minutes} 分钟 · SLA {clock?.sla_minutes} 分钟</span>
        </div>
      </div>

      <div className="grid3">
        <div className="stat"><div className="num">{todos?.owned_event_ids.length ?? 0}</div><div className="lbl">我负责的在办事件</div></div>
        <div className="stat"><div className="num">{todos?.claimable_event_ids.length ?? 0}</div><div className="lbl">值班池可认领（池模式）</div></div>
        <div className="stat"><div className="num">{incoming.length}</div><div className="lbl">待我接收的交接</div></div>
      </div>

      {incoming.length > 0 && (
        <div className="card">
          <h2>待我接收的交接（接收确认前旧责任人仍可追）</h2>
          {incoming.map((h) => (
            <div className="flex" key={h.handover_id} style={{ marginBottom: 8 }}>
              <span>事件 #{h.event_id}（{h.reason}）</span>
              <button className="btn small" onClick={async () => {
                await call(`/api/internship/handovers/${h.handover_id}/respond`, { accept: true, note: '我接收' })
                flash('已接收，责任正式转移到我')
              }}>确认接收</button>
              <button className="btn small danger" onClick={() => call(`/api/internship/handovers/${h.handover_id}/respond`, { accept: false, note: '暂不接收' })}>拒收</button>
              <button className="btn small secondary" onClick={() => openEvent(h.event_id)}>先看材料</button>
            </div>
          ))}
        </div>
      )}

      <div className="card">
        <h2>事件清单（按当前责任组织）</h2>
        <table>
          <thead><tr><th>#</th><th>学生/事件</th><th>类别</th><th>严重度</th><th>状态</th><th>责任人</th><th>等待/首处</th><th>操作</th></tr></thead>
          <tbody>
            {events.map((e) => {
              const claimable = todos?.claimable_event_ids.includes(e.id)
              const mine = todos?.owned_event_ids.includes(e.id)
              return (
                <tr key={e.id}>
                  <td>{e.id}</td>
                  <td>{e.student_name}<div className="muted">{e.title}</div></td>
                  <td className="muted">{e.risk_category}</td>
                  <td>{severityBadge(e.severity)}</td>
                  <td>{eventStatusBadge(e.status)}</td>
                  <td>{e.current_owner_name ?? (e.responsibility_mode === 'pool' ? '待认领' : '—')}</td>
                  <td className="muted">立第{e.created_minute}分 / {e.first_response_minute !== null ? `第${e.first_response_minute}分` : '未处理'}</td>
                  <td className="pill-row">
                    <button className="btn small secondary" onClick={() => openEvent(e.id)}>查看</button>
                    {claimable && <button className="btn small" onClick={async () => {
                      try { await call(`/api/internship/events/${e.id}/claim`); flash('认领成功，责任到我，办理前先读背景') }
                      catch { /* error shown */ }
                    }}>认领</button>}
                    {mine && <Badge>Mine</Badge>}
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>

      {selected && (
        <div className="card">
          <InternEventTimeline detail={detail!} />
          <InfoCallout>
            你{isOwner ? '是本案当前责任人，可执行下列办理动作。' : '不是当前责任人；仅在被授权协作或经正式交接后才能办理。'}
          </InfoCallout>

          {isOwner && (
            <>
              <div className="grid2" style={{ marginTop: 12 }}>
                <div className="card">
                  <h2>① 联系</h2>
                  <div className="field"><label>联系了谁、沟通要点</label>
                    <input value={contact} onChange={(e) => setContact(e.target.value)} /></div>
                  <button className="btn small" onClick={() => call(`/api/internship/events/${selected.id}/contact`, { detail: contact })}>记录联系</button>
                </div>
                <div className="card">
                  <h2>② 对照原批准核实</h2>
                  <div className="field"><label>原批准条件</label><input value={verify.approved_fact} onChange={(e) => setVerify({ ...verify, approved_fact: e.target.value })} /></div>
                  <div className="field"><label>实际变化</label><input value={verify.actual_change} onChange={(e) => setVerify({ ...verify, actual_change: e.target.value })} /></div>
                  <div className="field"><label>核实结论（企业说法相反时以核实为准）</label><input value={verify.conclusion} onChange={(e) => setVerify({ ...verify, conclusion: e.target.value })} /></div>
                  <button className="btn small" onClick={() => call(`/api/internship/events/${selected.id}/verify`, verify)}>记录核实</button>
                </div>
                <div className="card">
                  <h2>③ 协商措施（负责人 + 复查点）</h2>
                  <div className="field"><label>措施</label><input value={measure.measure} onChange={(e) => setMeasure({ ...measure, measure: e.target.value })} /></div>
                  <div className="field"><label>负责人</label><input value={measure.responsible_person} onChange={(e) => setMeasure({ ...measure, responsible_person: e.target.value })} /></div>
                  <div className="field"><label>下一复查点</label><input value={measure.next_review_point} onChange={(e) => setMeasure({ ...measure, next_review_point: e.target.value })} /></div>
                  <button className="btn small" onClick={() => call(`/api/internship/events/${selected.id}/measure`, measure)}>记录措施</button>
                </div>
                <div className="card">
                  <h2>④ 复查</h2>
                  <div className="field"><label>复查发现</label><input value={review} onChange={(e) => setReview(e.target.value)} /></div>
                  <button className="btn small" onClick={() => call(`/api/internship/events/${selected.id}/review`, { finding: review })}>记录复查</button>
                </div>
              </div>

              <div className="grid2">
                <div className="card">
                  <h2>⑤ 请学生确认 → 结案</h2>
                  <div className="field"><label>可核措施摘要</label><input value={confirmText} onChange={(e) => setConfirmText(e.target.value)} /></div>
                  <button className="btn small" onClick={() => call(`/api/internship/events/${selected.id}/request-confirmation`, { measure_summary: confirmText })}>发起学生确认</button>
                  <div className="field" style={{ marginTop: 10 }}><label>结案说明（须学生已确认且无待确认项）</label><input value={closeText} onChange={(e) => setCloseText(e.target.value)} /></div>
                  <button className="btn small" onClick={async () => {
                    try { await call(`/api/internship/events/${selected.id}/close`, { note: closeText }); flash('已结案') } catch { /* shown */ }
                  }}>结案</button>
                </div>
                <div className="card">
                  <h2>严重风险转交 / 合并</h2>
                  <div className="field"><label>严重风险原因（自动回执≠解决，须专班受理）</label>
                    <input value={escalateReason} onChange={(e) => setEscalateReason(e.target.value)} /></div>
                  <button className="btn small danger" onClick={() => call(`/api/internship/events/${selected.id}/escalate`, { reason: escalateReason })}>按预置流程转交</button>
                  <div className="field" style={{ marginTop: 10 }}><label>合并来源事件（仅同一学生同一次停工）</label>
                    <select value={mergeSource} onChange={(e) => setMergeSource(Number(e.target.value))}>
                      <option value={0}>请选择…</option>
                      {events.filter((e) => e.id !== selected.id && e.student_id === selected.student_id && e.merged_into_id === null)
                        .map((e) => <option key={e.id} value={e.id}>#{e.id} {e.title}</option>)}
                    </select></div>
                  <button className="btn small secondary" onClick={async () => {
                    if (!mergeSource) return
                    try { await call('/api/internship/merge', { target_event_id: selected.id, source_event_id: mergeSource }); flash('已合并，原报告与私密范围保留') } catch { /* shown */ }
                  }}>并入本事件</button>
                </div>
              </div>

              <div className="card">
                <h2>责任交接（请假/失格；列明已办、未核与复查点）</h2>
                <div className="grid2">
                  <div className="field"><label>接收人（合格辅导员）</label>
                    <select value={handover.to_counselor_id} onChange={(e) => setHandover({ ...handover, to_counselor_id: Number(e.target.value) })}>
                      <option value={0}>请选择…</option>
                      {others.map((c) => <option key={c.id} value={c.id}>{c.display_name}{c.is_qualified ? '' : '（已失格）'}</option>)}
                    </select></div>
                  <div className="field"><label>交接原因</label><input value={handover.reason} onChange={(e) => setHandover({ ...handover, reason: e.target.value })} /></div>
                  <div className="field"><label>已办措施</label><input value={handover.measures_done} onChange={(e) => setHandover({ ...handover, measures_done: e.target.value })} /></div>
                  <div className="field"><label>未核事实</label><input value={handover.unverified_facts} onChange={(e) => setHandover({ ...handover, unverified_facts: e.target.value })} /></div>
                  <div className="field"><label>下一复查点</label><input value={handover.next_review_point} onChange={(e) => setHandover({ ...handover, next_review_point: e.target.value })} /></div>
                </div>
                <button className="btn small" onClick={async () => {
                  if (!handover.to_counselor_id) { setError('请选择接收人'); return }
                  try { await call('/api/internship/handovers', { event_id: selected.id, ...handover }); flash('交接已发起，接收确认前你仍可追责') } catch { /* shown */ }
                }}>发起交接</button>
              </div>
            </>
          )}
        </div>
      )}

      <div className="card">
        <h2>模拟时钟指标（等待 / 首次处理 / 人工占用，实测不预填）</h2>
        <table>
          <thead><tr><th>事件</th><th>模式</th><th>立案</th><th>首次处理</th><th>等待分钟</th><th>人工分钟</th><th>是否达标({metrics?.sla_minutes}分)</th></tr></thead>
          <tbody>
            {metrics?.cases.map((c) => (
              <tr key={c.event_id}>
                <td>#{c.event_id}</td><td>{c.mode === 'pool' ? '值班池' : '固定'}</td>
                <td>第{c.created_minute}分</td>
                <td>{c.first_response_minute !== null ? `第${c.first_response_minute}分` : '—'}</td>
                <td>{c.wait_minutes ?? '—'}</td><td>{c.labor_minutes}</td>
                <td>{c.wait_minutes === null ? '未处理' : c.within_sla ? '达标' : '超时'}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <div className="muted" style={{ marginTop: 8 }}>
          总人工 {metrics?.total_labor_minutes ?? 0} 分钟 · 已处理 {metrics?.handled ?? 0} 件 · SLA 内 {metrics?.within_sla ?? 0} 件
        </div>
      </div>
    </div>
  )
}

function Badge({ children }: { children: React.ReactNode }) {
  return <span className="badge blue">{children}</span>
}
