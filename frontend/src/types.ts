export type Role =
  | 'student'
  | 'counselor'
  | 'college_admin'
  | 'requirement_reviewer'
  | 'registrar'
  | 'company'

export interface User {
  id: number
  username: string
  display_name: string
  role: Role
  is_active?: boolean
  department_id: number | null
  reviewer_node_id: number | null
  program_id: number | null
  contact_id: number | null
}

// --------------------------------------------------------------------------- //
// Internship intake & risk intervention
// --------------------------------------------------------------------------- //
export interface ClockInfo {
  minute: number
  mode: 'fixed' | 'pool'
  sla_minutes: number
  read_minutes: number
  handle_minutes: number
}

export interface Company {
  id: number
  code: string
  name: string
  is_active: boolean
}

export interface InternshipApproval {
  id: number
  student_id: number
  company_id: number
  company_name: string
  contact_name: string
  contact_phone: string
  fixed_counselor_id: number
  fixed_counselor_name: string
  position_title: string
  mentor_name: string
  mentor_contact: string
  start_day: number
  end_day: number
  allowed_tasks: string
  status: string
}

export interface InterventionEvent {
  id: number
  student_id: number
  student_name: string
  company_id: number
  company_name: string
  approval_id: number
  title: string
  severity: string
  risk_category: string
  status: string
  responsibility_mode: 'fixed' | 'pool'
  current_owner_id: number | null
  current_owner_name: string | null
  created_minute: number
  first_response_minute: number | null
  closed_minute: number | null
  close_note: string | null
  merged_into_id: number | null
  reopened_from_id: number | null
  escalated: boolean
  transfer_status: string
  latest_review_minute: number | null
  position_title: string
  mentor_name: string
  allowed_tasks: string
  period: [number, number] | null
}

export interface WeeklyReportView {
  id: number
  event_id: number | null
  week_no: number
  filed_minute: number
  summary: string
  task_change: boolean
  no_mentor: boolean
  stopwork: boolean
  need_coordination: boolean
  reported_task_text: string | null
  status: string
  withdrawn_minute: number | null
  withdraw_reason: string | null
}

export interface AttachmentView {
  id: number
  report_id: number
  visibility: 'college_private' | 'company_visible'
  title: string
  content: string
  filed_minute: number
}

export interface InterventionRecordView {
  id: number
  kind: string
  detail: string
  minute: number
  actor_id: number | null
  owner_id: number | null
}

export interface WorkSessionView {
  id: number
  counselor_id: number
  kind: string
  start_minute: number
  end_minute: number
  minutes: number
}

export interface HandoverView {
  id: number
  from_counselor_id: number
  to_counselor_id: number
  status: string
  reason: string
  measures_done: string
  unverified_facts: string
  next_review_point: string
  created_minute: number
  accepted_minute: number | null
}

export interface ConfirmationView {
  id: number
  status: string
  measure_summary: string
  requested_minute: number
  response_minute: number | null
  student_note: string | null
}

export interface CreditHintView {
  id: number
  event_id: number
  student_id: number
  item_code: string
  reason: string
  status: string
  review_note: string | null
}

export interface CompanyFactView {
  id: number
  task_fact: string
  claim: string
  minute: number
}

export interface EscalationView {
  id: number
  event_id: number
  status: string
  target_desk: string
  reason: string
  created_minute: number
  accepted_minute: number | null
  handler_note: string | null
}

export interface EventDetail {
  event: InterventionEvent
  reports: WeeklyReportView[]
  attachments?: AttachmentView[]
  records: InterventionRecordView[]
  work_sessions: WorkSessionView[]
  handovers: HandoverView[]
  confirmations: ConfirmationView[]
  credit_hints: CreditHintView[]
  company_facts: CompanyFactView[]
  escalations: EscalationView[]
  // company-only projection fields
  private_note_visible?: boolean
  company_visible_attachments?: AttachmentView[]
  public_reports?: WeeklyReportView[]
}

export interface TodoInfo {
  owned_event_ids: number[]
  claimable_event_ids: number[]
  incoming_handovers: { handover_id: number; event_id: number; reason: string; from_counselor_id: number }[]
}

export interface CaseMetric {
  event_id: number
  mode: string
  owner_id: number | null
  created_minute: number
  first_response_minute: number | null
  wait_minutes: number | null
  labor_minutes: number
  sla_minutes: number
  within_sla: boolean
  status: string
}

export interface CaseMetrics {
  sla_minutes: number
  handled: number
  within_sla: number
  total_labor_minutes: number
  cases: CaseMetric[]
}

export interface CounselorInfo {
  id: number
  display_name: string
  username: string
  is_active: boolean
  is_qualified: boolean
  disqualified_minute: number | null
  note: string | null
}

export interface Course {
  id: number
  code: string
  name: string
  half_credits: number
}

export interface RequirementNode {
  id: number
  code: string
  title: string
  node_type: 'all' | 'at_least' | 'credits' | 'leaf'
  parent_id: number | null
  min_groups: number | null
  min_half_credits: number | null
  allowed_course_codes: string | null
  sort_order: number
}

export interface GradeFact {
  id: number
  student_id: number
  course_code: string
  status: 'passed' | 'failed' | 'in_progress' | 'unknown'
  half_credits: number
  attempt: number
  term: string
  recorded_day: number
  voided: boolean
  note: string | null
}

export interface Candidate {
  id: number
  student_id: number
  program_id: number
  node_code: string
  course_code: string
  status: string
  submitted_by: number
  submitted_day: number
  decided_day: number | null
  decision_note: string | null
}

export interface CandidateStage {
  candidate_id: number
  node_code: string
  course_code: string
  status: string
  stage: string
  next_step: string
  submitted_day: number
  decided_day: number | null
  note: string | null
}

export interface Approval {
  id: number
  student_id: number
  program_id: number
  node_code: string
  course_codes: string
  status: string
  reviewer_id: number
  created_day: number
  withdrawn_day: number | null
  note: string | null
}

export interface TreeNodeResult {
  code: string
  title: string
  node_type: string
  satisfied: boolean
  half_credits: number
  half_credit_gap: number | null
  reason: string
  exempted: boolean
  courses: string[]
  children: TreeNodeResult[]
  min_half_credits?: number | null
}

export interface FormalReview {
  id: number
  student_id: number
  program_id: number
  status: string
  created_day: number
  confirmed_day: number | null
  allocation_json: string | null
  result_note: string | null
  basis_voided_day: number | null
}

export interface CorrectionTodo {
  id: number
  student_id: number
  review_id: number | null
  kind: string
  detail: string
  status: string
  created_day: number
}

export interface Objection {
  id: number
  student_id: number
  review_id: number | null
  content: string
  status: string
  created_day: number
  answer: string | null
}

export interface AuditLog {
  id: number
  student_id: number | null
  actor_id: number
  day: number
  action: string
  detail: string
}

export interface Substitution {
  id: number
  student_id: number
  program_id: number
  target_node_code: string
  source_course_code: string
  status: string
  created_day: number
  revoked_day: number | null
  reason: string | null
}

export interface Exemption {
  id: number
  student_id: number
  program_id: number
  node_code: string
  status: string
  created_day: number
  revoked_day: number | null
  reason: string | null
}

export interface LeafInfo {
  code: string
  title: string
  allowed_codes: string[]
  substituted_codes: string[]
  approved_codes: string[]
}

export interface AuditState {
  student_id: number
  program_id: number
  passed_courses: { course_code: string; half_credits: number; attempt: number; term: string }[]
  in_progress_courses: string[]
  formal_allocation: Record<string, string[]>
  tree_results: TreeNodeResult[]
  leaves_info?: LeafInfo[]
  problems: string[]
  formal_reviews: FormalReview[]
  correction_todos: CorrectionTodo[]
}
