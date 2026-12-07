import { Badge } from './components'
import type { ReactNode } from 'react'

export const EVENT_STATUS_LABEL: Record<string, string> = {
  open: '待接办',
  verifying: '核实中',
  negotiating: '协商中',
  monitoring: '措施复查中',
  escalated: '已转交处置',
  awaiting_confirmation: '待学生确认',
  closed: '已结案',
  reopened: '结案后再发生',
}

export const RISK_LABEL: Record<string, string> = {
  task_change: '任务变化',
  no_mentor: '无人指导',
  stopwork: '停工',
  coordination: '需学院协调',
  other: '其他事项',
}

export const TRANSFER_LABEL: Record<string, string> = {
  none: '未转交',
  pending: '已收件·待受理',
  accepted: '已正式受理',
}

const KIND_BADGE: Record<string, 'green' | 'amber' | 'red' | 'blue' | 'gray'> = {
  report: 'blue',
  claim: 'blue',
  contact: 'amber',
  verify: 'amber',
  negotiate: 'amber',
  measure: 'blue',
  review: 'blue',
  handover: 'amber',
  handover_accept: 'green',
  handover_reject: 'red',
  escalate: 'red',
  transfer_accept: 'green',
  confirm_request: 'amber',
  student_confirm: 'green',
  student_reject: 'red',
  close: 'green',
  reopen: 'red',
  merge: 'gray',
  withdraw: 'gray',
  company_fact: 'blue',
  credit_hint: 'amber',
  credit_review: 'green',
}

export const RECORD_KIND_LABEL: Record<string, string> = {
  report: '学生周报',
  claim: '责任分派/认领',
  contact: '联系',
  verify: '核实',
  negotiate: '协商',
  measure: '协商措施',
  review: '复查',
  handover: '发起交接',
  handover_accept: '确认接收交接',
  handover_reject: '拒收交接',
  escalate: '转交处置',
  transfer_accept: '专班正式受理',
  confirm_request: '请学生确认',
  student_confirm: '学生确认',
  student_reject: '学生不接受',
  close: '结案',
  reopen: '再发生立案',
  merge: '事件合并',
  withdraw: '撤回周报',
  company_fact: '企业核实事实',
  credit_hint: '学分待核提示',
  credit_review: '学院另审',
}

export function recordBadge(kind: string): ReactNode {
  return <Badge kind={KIND_BADGE[kind] ?? 'gray'}>{RECORD_KIND_LABEL[kind] ?? kind}</Badge>
}

export function eventStatusBadge(status: string): ReactNode {
  const map: Record<string, 'green' | 'amber' | 'red' | 'blue' | 'gray'> = {
    open: 'red',
    verifying: 'amber',
    negotiating: 'amber',
    monitoring: 'blue',
    escalated: 'red',
    awaiting_confirmation: 'amber',
    closed: 'green',
    reopened: 'red',
  }
  return <Badge kind={map[status] ?? 'gray'}>{EVENT_STATUS_LABEL[status] ?? status}</Badge>
}

export function severityBadge(severity: string): ReactNode {
  return severity === 'serious'
    ? <Badge kind="red">严重风险</Badge>
    : <Badge kind="gray">普通</Badge>
}
