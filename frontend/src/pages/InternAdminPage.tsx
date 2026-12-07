import { useCallback, useEffect, useState } from 'react'
import { api } from '../api'
import { ErrorCallout, InfoCallout } from '../components'
import InternEventTimeline from '../InternEventTimeline'
import type { CaseMetrics, ClockInfo, Company, CounselorInfo, CreditHintView, EscalationView, EventDetail, InterventionEvent } from '../types'

export default function InternAdminPage() {
  const [clock, setClock] = useState<ClockInfo | null>(null)
  const [companies, setCompanies] = useState<Company[]>([])
  const [counselors, setCounselors] = useState<CounselorInfo[]>([])
  const [escalations, setEscalations] = useState<EscalationView[]>([])
  const [hints, setHints] = useState<CreditHintView[]>([])
  const [events, setEvents] = useState<InterventionEvent[]>([])
  const [metrics, setMetrics] = useState<CaseMetrics | null>(null)
  const [detail, setDetail] = useState<EventDetail | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [msg, setMsg] = useState<string | null>(null)

  const [advanceMin, setAdvanceMin] = useState(10)
  const [contactForm, setContactForm] = useState({ company_id: 0, name: '', phone: '', note: '' })
  const [reassignForm, setReassignForm] = useState({
    event_id: 0, to_counselor_id: 0, reason: '责任人失格/缺席',
    measures_done: '', unverified_facts: '', next_review_point: '',
  })

  const refresh = useCallback(async () => {
    const [c, comp, cs, esc, hn, ev, mt] = await Promise.all([
      api.get<ClockInfo>('/api/internship/clock'),
      api.get<Company[]>('/api/internship/companies'),
      api.get<CounselorInfo[]>('/api/internship/counselors'),
      api.get<EscalationView[]>('/api/internship/escalations'),
      api.get<CreditHintView[]>('/api/internship/credit-hints'),
      api.get<InterventionEvent[]>('/api/internship/events'),
      api.get<CaseMetrics>('/api/internship/metrics'),
    ])
    setClock(c); setCompanies(comp); setCounselors(cs); setEscalations(esc)
    setHints(hn); setEvents(ev); setMetrics(mt)
  }, [])

  useEffect(() => { refresh().catch((e) => setError(e.message)) }, [refresh])
  const flash = (m: string) => { setMsg(m); setError(null); setTimeout(() => setMsg(null), 5000) }
  const fail = (e: unknown) => setError((e as Error).message)
  const openEvent = useCallback(async (id: number) => {
    try { setDetail(await api.get<EventDetail>(`/api/internship/events/${id}`)) } catch (e) { fail(e) }
  }, [])

  async function switchMode(mode: 'fixed' | 'pool') {
    try { await api.post('/api/internship/mode', { mode }); flash(`责任组织已切换为：${mode === 'pool' ? '值班池逐案认领' : '固定导师'}`); refresh() }
    catch (e) { fail(e) }
  }
  async function advance() {
    try { await api.post('/api/internship/clock/advance', { minutes: advanceMin }); flash('时钟已推进'); refresh() }
    catch (e) { fail(e) }
  }

  return (
    <div>
      <h1 className="page-title">学院处置台：时钟、转交、资格与联系人管理</h1>
      <p className="page-desc">
        严重风险按预置流程转交，自动回执只代表“已收件”，须专班明确受理；更换企业联系人立即收回旧账号权限；
        导师失格后其在办案件不会被标完成，只能经有接收人的交接转移。
      </p>
      <ErrorCallout message={error} />
      {msg && <div className="callout success">✓ {msg}</div>}

      <div className="card">
        <h2>模拟时钟与责任组织</h2>
        <div className="flex">
          <strong>当前：</strong> 第 {clock?.minute ?? 0} 分钟 · {clock?.mode === 'pool' ? '值班池' : '固定导师'} · SLA {clock?.sla_minutes} 分钟
          <input type="number" style={{ width: 100 }} value={advanceMin} onChange={(e) => setAdvanceMin(Number(e.target.value))} />
          <button className="btn small" onClick={advance}>推进时钟</button>
          <button className="btn small secondary" onClick={() => switchMode('fixed')}>切到固定导师</button>
          <button className="btn small secondary" onClick={() => switchMode('pool')}>切到值班池</button>
        </div>
        <InfoCallout>切换组织只影响此后新事件的初始责任；既有事件的责任与已记录人工不变。</InfoCallout>
      </div>

      <div className="card">
        <h2>严重风险转交受理（自动回执 ≠ 问题解决）</h2>
        <table>
          <thead><tr><th>#</th><th>事件</th><th>受理台</th><th>原因</th><th>状态</th><th></th></tr></thead>
          <tbody>
            {escalations.map((e) => (
              <tr key={e.id}>
                <td>{e.id}</td><td>#{e.event_id}</td><td>{e.target_desk}</td>
                <td className="muted">{e.reason}</td>
                <td>{e.status === 'processing' ? '已正式受理' : e.status === 'resolved' ? '已解决' : '仅自动收件'}</td>
                <td>{e.status === 'received' && (
                  <button className="btn small" onClick={async () => {
                    const note = window.prompt('专班受理意见')
                    if (!note) return
                    await api.post(`/api/internship/escalations/${e.id}/accept`, { note })
                    flash('已正式受理，受理状态更新'); refresh()
                  }}>正式受理</button>
                )}</td>
              </tr>
            ))}
            {escalations.length === 0 && <tr><td colSpan={6} className="muted">暂无转交</td></tr>}
          </tbody>
        </table>
      </div>

      <div className="card">
        <h2>学分/实践项待核提示（学院另审，不自动扣分、不改正式预审）</h2>
        <table>
          <thead><tr><th>#</th><th>事件</th><th>项目</th><th>原因</th><th>状态</th><th></th></tr></thead>
          <tbody>
            {hints.map((h) => (
              <tr key={h.id}>
                <td>{h.id}</td><td>#{h.event_id}</td><td className="mono">{h.item_code}</td>
                <td className="muted">{h.reason}</td><td>{h.status === 'college_reviewed' ? '已另审' : '待另审'}</td>
                <td>{h.status === 'pending' && (
                  <button className="btn small" onClick={async () => {
                    const note = window.prompt('学院另审真实成果的意见（不自动扣学分）')
                    if (!note) return
                    await api.post(`/api/internship/credit-hints/${h.id}/review`, { note })
                    flash('已记录学院另审意见'); refresh()
                  }}>学院另审</button>
                )}</td>
              </tr>
            ))}
            {hints.length === 0 && <tr><td colSpan={6} className="muted">暂无待核提示</td></tr>}
          </tbody>
        </table>
      </div>

      <div className="grid2">
        <div className="card">
          <h2>企业联系人更换（旧联系人立即失权）</h2>
          <div className="field"><label>企业</label>
            <select value={contactForm.company_id} onChange={(e) => setContactForm({ ...contactForm, company_id: Number(e.target.value) })}>
              <option value={0}>请选择…</option>
              {companies.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
            </select></div>
          <div className="field"><label>新联系人姓名</label><input value={contactForm.name} onChange={(e) => setContactForm({ ...contactForm, name: e.target.value })} /></div>
          <div className="field"><label>本地联系电话（虚构）</label><input value={contactForm.phone} onChange={(e) => setContactForm({ ...contactForm, phone: e.target.value })} /></div>
          <div className="field"><label>备注</label><input value={contactForm.note} onChange={(e) => setContactForm({ ...contactForm, note: e.target.value })} /></div>
          <button className="btn small danger" onClick={async () => {
            if (!contactForm.company_id || !contactForm.name) { setError('请选择企业并填写新联系人'); return }
            await api.post('/api/internship/admin/contacts/replace', contactForm)
            flash('旧联系人账号已停用，新联系人需另行建立账号'); setContactForm({ company_id: 0, name: '', phone: '', note: '' }); refresh()
          }}>更换联系人</button>
        </div>

        <div className="card">
          <h2>辅导员资格管理（失格不自动结案）</h2>
          <table>
            <thead><tr><th>辅导员</th><th>在岗</th><th>资格</th><th></th></tr></thead>
            <tbody>
              {counselors.map((c) => (
                <tr key={c.id}>
                  <td>{c.display_name}</td><td>{c.is_active ? '是' : '已停用'}</td>
                  <td>{c.is_qualified ? '合格' : '已失格'}</td>
                  <td className="pill-row">
                    {c.is_qualified
                      ? <button className="btn small danger" onClick={async () => {
                        const note = window.prompt('失格原因（其在办案件须交接，不会被标完成）') || '考核不合格'
                        await api.post('/api/internship/admin/qualification', { counselor_id: c.id, qualified: false, note })
                        flash('已设为失格并停用账号，在办案件待交接'); refresh()
                      }}>取消资格</button>
                      : <button className="btn small" onClick={async () => {
                        await api.post('/api/internship/admin/qualification', { counselor_id: c.id, qualified: true, note: '恢复资格' })
                        flash('已恢复资格并启用账号'); refresh()
                      }}>恢复资格</button>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <div className="card">
        <h2>责任人失格/缺席的强制改派（不自动结案，留痕可追）</h2>
        <div className="grid2">
          <div className="field"><label>在办事件</label>
            <select value={reassignForm.event_id} onChange={(e) => setReassignForm({ ...reassignForm, event_id: Number(e.target.value) })}>
              <option value={0}>请选择…</option>
              {events.filter((e) => e.status !== 'closed').map((e) =>
                <option key={e.id} value={e.id}>#{e.id} {e.title}（现责任：{e.current_owner_name ?? '待认领'}）</option>)}
            </select></div>
          <div className="field"><label>改派给合格辅导员</label>
            <select value={reassignForm.to_counselor_id} onChange={(e) => setReassignForm({ ...reassignForm, to_counselor_id: Number(e.target.value) })}>
              <option value={0}>请选择…</option>
              {counselors.filter((c) => c.is_qualified).map((c) =>
                <option key={c.id} value={c.id}>{c.display_name}</option>)}
            </select></div>
          <div className="field"><label>原因</label><input value={reassignForm.reason} onChange={(e) => setReassignForm({ ...reassignForm, reason: e.target.value })} /></div>
          <div className="field"><label>下一复查点</label><input value={reassignForm.next_review_point} onChange={(e) => setReassignForm({ ...reassignForm, next_review_point: e.target.value })} /></div>
          <div className="field"><label>已办措施</label><input value={reassignForm.measures_done} onChange={(e) => setReassignForm({ ...reassignForm, measures_done: e.target.value })} /></div>
          <div className="field"><label>未核事实</label><input value={reassignForm.unverified_facts} onChange={(e) => setReassignForm({ ...reassignForm, unverified_facts: e.target.value })} /></div>
        </div>
        <button className="btn small danger" onClick={async () => {
          if (!reassignForm.event_id || !reassignForm.to_counselor_id) { setError('请选择事件与接收人'); return }
          await api.post('/api/internship/admin/reassign', reassignForm)
          flash('已强制改派，交接记录留痕，案件继续在办'); refresh()
        }}>强制改派</button>
      </div>

      <div className="card">
        <h2>全部干预事件（学院可见私密范围，用于还原“谁可见什么、做了什么”）</h2>
        <table>
          <thead><tr><th>#</th><th>学生</th><th>事件</th><th>模式</th><th>责任人</th><th>状态</th><th></th></tr></thead>
          <tbody>
            {events.map((e) => (
              <tr key={e.id}>
                <td>{e.id}</td><td>{e.student_name}</td><td>{e.title}</td>
                <td>{e.responsibility_mode === 'pool' ? '值班池' : '固定'}</td>
                <td>{e.current_owner_name ?? '待认领'}</td><td>{e.status}</td>
                <td><button className="btn small" onClick={() => openEvent(e.id)}>查看完整记录</button></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {detail && (
        <div className="card">
          <InternEventTimeline detail={detail} />
        </div>
      )}

      <div className="card">
        <h2>全局人工与 SLA 指标</h2>
        <div className="muted">总人工 {metrics?.total_labor_minutes ?? 0} 分钟 · 已处理 {metrics?.handled ?? 0} 件 · SLA 内 {metrics?.within_sla ?? 0} 件（目标 {metrics?.sla_minutes ?? 90} 分钟）</div>
      </div>
    </div>
  )
}
