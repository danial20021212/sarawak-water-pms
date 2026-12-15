// Types for the AI gateway API (ai-gateway, FastAPI, default http://localhost:8100).
// Written by hand from ai-gateway/app/main.py (RunOut, DraftSummary, DraftOut), app/review.py (the
// draft content) and app/guardrail.py (guardrail_result). `content` and `guardrail_result` are plain
// JSON objects in the gateway's response model, so their fields are optional here and read defensively.
// Timestamps are ISO strings with an offset, e.g. "2026-12-14T08:01:02.123456Z".

export type DraftStatus = 'blocked' | 'draft' | 'approved' | 'rejected'
export type RunStatus = 'running' | 'done' | 'failed'

/** POST /api/reviews/schedule → 202. */
export interface ReviewAccepted {
  run_id: number
  status: string
}

export interface ToolCall {
  seq: number
  tool: string
  arguments: Record<string, unknown>
  ok: boolean
  called_at: string
}

/** GET /api/runs/{id}. */
export interface Run {
  id: number
  feature: string
  /** The requester. */
  user_id: string
  project_id: string | null
  version_no: number | null
  status: RunStatus
  model: string | null
  prompt_version: string | null
  input_tokens: number | null
  output_tokens: number | null
  /** Set when status is 'failed'. */
  error: string | null
  created_at: string
  finished_at: string | null
  raw_output: string | null
  guardrail_result: GuardrailResult | null
  checks: Record<string, unknown> | null
  draft_id: number | null
  draft_status: DraftStatus | null
  tool_calls: ToolCall[]
}

/** GET /api/drafts. */
export interface DraftSummary {
  id: number
  run_id: number
  status: DraftStatus
  feature: string
  project_id: string | null
  version_no: number | null
  /** User id of whoever requested the run. */
  requested_by: string
  created_at: string
  updated_at: string
}

export interface StatementSource {
  version: number
  /** Null for a project-level fact. */
  activity_id: string | null
}

/**
 * After an officer's edit the gateway runs the guardrail again on the new text, without blocking:
 * every value the cited data doesn't support becomes a flag (review.officer_check).
 */
export interface OfficerFlag {
  text: string
  kind: string
  reason: string | null
}

export interface DraftStatement {
  /** "introduction", a check key (e.g. "project_finish") or "closing". */
  section: string
  text: string
  sources: StatementSource[]
  /** The number guardrail's result: 'fail' on the AI's text, 'flagged' after an officer's edit. */
  guardrail?: 'pass' | 'fail' | 'flagged' | null
  /** True when the statement cites no sources. */
  unverified?: boolean | null
  officer_flags?: OfficerFlag[] | null
}

/** drafts.content for a schedule review letter. */
export interface DraftContent {
  kind?: string
  project_id?: string | null
  project_name?: string | null
  previous_version?: number | null
  current_version?: number | null
  statements?: DraftStatement[]
  /** Set once an officer has edited the statements. */
  edited?: boolean
  /** The guardrail on the officer's latest edit (it does not block). */
  officer_check?: OfficerCheck | null
}

export interface OfficerCheck {
  statements_checked: number
  statements_flagged: number
  statements_unverified: number
}

export interface GuardrailValueFailure {
  text: string
  kind: string
  reason: string | null
}

export interface GuardrailFailure extends GuardrailValueFailure {
  /** Index of the statement in the letter (0-based). */
  statement: number
  section: string | null
}

export interface GuardrailStatementResult {
  index: number
  section: string | null
  result: 'pass' | 'fail'
  unverified: boolean
  failures: GuardrailValueFailure[]
  warnings: string[]
}

export interface GuardrailResult {
  passed: boolean
  statements_checked: number
  statements_failed: number
  statements_unverified: number
  failures: GuardrailFailure[]
  statements?: GuardrailStatementResult[]
}

/** One person's action on a draft (reviews table). */
export interface DraftReview {
  user_id: string
  user_name: string
  role: string
  action: 'edit' | 'approve' | 'reject' | string
  comment: string | null
  /** Set by the database: the approver also requested the run. */
  self_approved: boolean
  created_at: string
}

/** GET /api/drafts/{id}. */
export interface Draft extends DraftSummary {
  model: string | null
  content: DraftContent
  guardrail_result: GuardrailResult | null
  /** Edits, approvals and rejections, oldest first. */
  reviews: DraftReview[]
}

/** PUT /api/drafts/{id}. */
export interface DraftEdit {
  statements: { section: string; text: string; sources: StatementSource[] }[]
  comment?: string | null
}

// ---------------------------------------------------------------- version approvals and the assistant
// Shapes from ai-gateway/app/approvals.py and app/assistant.py (step 4, in progress when this was
// written; the routes in main.py were not there yet). The approvals response is read in one place,
// lib/approvals.ts, which also accepts a list or an object around it.

export type VersionApprovalStatus = 'submitted' | 'approved' | 'rejected'

/** One version's approval state, as the frontend uses it (see lib/approvals.ts for the raw shape). */
export interface VersionApproval {
  version: number
  status: VersionApprovalStatus | string
  /** Who approved or rejected (or submitted) it. */
  by_name: string | null
  by_role: string | null
  /** When, as an ISO timestamp with offset. */
  at: string | null
  /** The rejection reason, or the approval comment. */
  reason: string | null
  /** True when the signed-in user may approve or reject this version now. */
  can_decide: boolean
}

export type AssistantMode = 'ask' | 'write_reason'

/** assistant.HistoryEntry: at most 20 entries of at most 4000 characters; no other fields allowed. */
export interface ChatHistoryItem {
  role: 'user' | 'assistant'
  text: string
}

/** POST /api/assistant/chat body. */
export interface AssistantRequest {
  project_id: string
  version: number
  message: string
  history: ChatHistoryItem[]
  mode: AssistantMode
}

/** A source of an answer: like a letter statement's source, or plain text. */
export type AssistantSource = StatementSource | string | { [key: string]: unknown }

/** POST /api/assistant/chat response. */
export interface AssistantResponse {
  answer: string | null
  sources: AssistantSource[] | null
  /** True when the guardrail stopped the answer; `notice` says why. */
  blocked: boolean
  notice: string | null
}
