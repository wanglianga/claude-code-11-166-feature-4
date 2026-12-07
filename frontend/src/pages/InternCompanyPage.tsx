import { useCallback, useEffect, useState } from 'react'
import { api } from '../api'
import { ErrorCallout, InfoCallout } from '../components'
import InternEventTimeline from '../InternEventTimeline'
import type { EventDetail, InterventionEvent } from '../types'

export default function InternCompanyPage() {
  const [events, setEvents] = useState<InterventionEvent[]>([])
  const [detail, setDetail] = useState<EventDetail | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [msg, setMsg] = useState<string | null>(null)
  const [fact, setFact] = useState({ task_fact: '', claim: '' })

  const refresh = useCallback(async () => {
    setEvents(await api.get<InterventionEvent[]>('/api/internship/events'))
  }, [])

  useEffect(() => { refresh().catch((e) => setError(e.message)) }, [refresh])

  const openEvent = useCallback(async (id: number) => {
    try { setDetail(await api.get<EventDetail>(`/api/internship/events/${id}`)) }
    catch (e) { setError((e as Error).message) }
  }, [])

  async function submitFact() {
    if (!detail) return
    if (!fact.task_fact.trim()) { setError('请填写任务事实'); return }
    try {
      await api.post(`/api/internship/company/events/${detail.event.id}/facts`, fact)
      setMsg('企业事实已记录；这不是替学生确认条件恢复，学院仍会独立核实')
      setFact({ task_fact: '', claim: '' })
      await openEvent(detail.event.id)
    } catch (e) { setError((e as Error).message) }
  }

  return (
    <div>
      <h1 className="page-title">企业任务事实核实（受限视图）</h1>
      <p className="page-desc">
        你只能看到本企业获准查看的任务事实与“企业可见”附件；学生对学院的私密说明对你不可见。
        你可以核实任务事实，但“问题已解决”的说法不能代学生确认实践条件已恢复。
      </p>
      <ErrorCallout message={error} />
      {msg && <div className="callout success">✓ {msg}</div>}
      <InfoCallout>企业联系人被更换后，旧账号立即失去全部访问与提交权限。</InfoCallout>

      <div className="card">
        <h2>本企业相关事件</h2>
        <table>
          <thead><tr><th>#</th><th>学生</th><th>事件</th><th>状态</th><th></th></tr></thead>
          <tbody>
            {events.map((e) => (
              <tr key={e.id}>
                <td>{e.id}</td><td>{e.student_name}</td><td>{e.title}</td><td>{e.status}</td>
                <td><button className="btn small" onClick={() => openEvent(e.id)}>查看公开事实</button></td>
              </tr>
            ))}
            {events.length === 0 && <tr><td colSpan={5} className="muted">暂无可查看事件</td></tr>}
          </tbody>
        </table>
      </div>

      {detail && (
        <div className="card">
          <InternEventTimeline detail={detail} />
          <div className="card" style={{ marginTop: 14 }}>
            <h2>提交企业核实的任务事实</h2>
            <div className="field"><label>任务事实（仅围绕批准岗位的允许任务）</label>
              <input value={fact.task_fact} onChange={(e) => setFact({ ...fact, task_fact: e.target.value })} /></div>
            <div className="field"><label>企业说法</label>
              <input value={fact.claim} onChange={(e) => setFact({ ...fact, claim: e.target.value })}
                placeholder="例如：企业称问题已解决（不构成学生确认）" /></div>
            <button className="btn" onClick={submitFact}>提交企业事实</button>
          </div>
        </div>
      )}
    </div>
  )
}
