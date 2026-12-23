import type { AgentRequirementDetail } from '../api'
import { isActiveRun } from '../hooks/useWorkflowPolling'
import { StateBadge } from './workbench'

const STATUS_LABEL: Record<string, string> = {
  draft: '草稿',
  planning: '规划中',
  ready: '待执行',
  executing: '执行中',
  delivering: '交付中',
  ready_for_merge: '待合并',
  awaiting_operator: '待人工处理',
  awaiting_ci: '最终回归中',
  processing_ci_result: '处理回归结果',
  pending: '已排队',
  succeeded: '已完成',
  completed: '已完成',
  failed: '失败',
  running: '执行中',
  blocked: '阻塞',
  needs_revision: '需修订',
  delivery_ready: '待发布',
  done: '已完成',
  cancelled: '已关闭',
  deleted: '已删除',
}

function statusTone(status: string) {
  if (status === 'succeeded' || status === 'completed' || status === 'done' || status === 'ready_for_merge' || status === 'delivery_ready') return 'delivered'
  if (['executing', 'running', 'delivering', 'awaiting_ci', 'processing_ci_result', 'pending'].includes(status)) return 'running'
  if (status === 'awaiting_operator' || status === 'blocked' || status === 'needs_revision' || status === 'cancelled') return 'blocked'
  if (status === 'failed') return 'blocked'
  if (status === 'ready') return 'ready'
  return 'muted'
}

export function RequirementStatus({ state }: Readonly<{ state: string }>) {
  return <StateBadge tone={statusTone(state)}>{STATUS_LABEL[state] || state}</StateBadge>
}

const LIFECYCLE_STEPS = [
  { key: 'created', label: '创建' },
  { key: 'planning', label: '规划' },
  { key: 'ready', label: '待工作流' },
  { key: 'execution', label: '工作流' },
  { key: 'delivery', label: '交付' },
  { key: 'merge', label: '待合并' },
  { key: 'done', label: '完成' },
]

const LIFECYCLE_STATE_INDEX: Record<string, number> = {
  draft: 0,
  planning: 1,
  ready: 2,
  executing: 3,
  running: 3,
  delivering: 4,
  delivery_ready: 4,
  ready_for_merge: 5,
  completed: 6,
  done: 6,
  cancelled: 2,
  deleted: 2,
}

function lifecycleIndex(detail: AgentRequirementDetail, state: string) {
  if (state in LIFECYCLE_STATE_INDEX) return LIFECYCLE_STATE_INDEX[state]
  if (state === 'failed' || state === 'cancelled' || state === 'deleted' || state === 'awaiting_operator') {
    if (detail.latest_release_id || detail.latest_release) return 5
    if (detail.active_workflow_run_id || detail.requirement.active_workflow_run_id) return 4
    return 2
  }
  return 0
}

function lifecycleDescription(detail: AgentRequirementDetail, state: string) {
  const releaseState = detail.latest_release?.state || detail.latest_release?.status || ''
  const run = detail.active_workflow_run_summary ?? detail.requirement.active_workflow_run_summary
  if (state === 'failed') return detail.failure_reason ? `自动主链已终止：${detail.failure_reason}` : '自动主链已终止，需要人工介入'
  if (state === 'cancelled') return '需求已关闭，不会继续自动推进'
  if (state === 'deleted') return '需求已删除，不能再提交、启动 workflow 或进入人工门禁'
  if (run?.current_state === 'open_pr' && isActiveRun(run)) return '最终回归已通过，正在推送代码并同步草稿 PR。'
  if (run?.status === 'awaiting_ci') return '验收已通过，正在执行最终回归测试。页面将自动刷新。'
  if (run?.resolution === 'ci_timeout_needs_human') return '最终回归超时。补丁已保留，请在工作流中重跑最终回归。'
  if (run?.resolution === 'ci_failed_needs_human' || run?.resolution === 'ci_runner_failed_needs_human') return '最终回归失败，请查看工作流日志，修复后重试。'
  if (run?.pending_human_gate_count && run.delivery_pr_url && !run.delivery_is_simulated) return '草稿 PR 已创建，请在工作流中审核交付结果。'
  if (state === 'awaiting_operator') return detail.attention_reason ? `需要人工处理：${detail.attention_reason}` : '需要人工处理后才能继续'
  if (state === 'planning' || detail.assets_status === 'pending') return '验收标准与状态机计划正在生成'
  if (state === 'ready') return '需求已就绪，可以创建状态机工作流'
  if (state === 'executing' || state === 'running') return '状态机正在驱动 agent atom 和 deterministic atom'
  if (state === 'delivering' || state === 'delivery_ready') {
    if (releaseState === 'repairing') return 'delivery repair 自动修复中'
    return '验证已过，正在 push / open PR / delivery repair'
  }
  if (state === 'ready_for_merge') return 'PR 已打开，等待最终 merge'
  if (state === 'completed' || state === 'done') return '需求生命周期已完成'
  return '需求已进入生命周期主线'
}

function lifecycleStepTone(stepStatus: 'done' | 'current' | 'upcoming' | 'terminal') {
  if (stepStatus === 'done') return 'border-emerald-200 bg-emerald-50 text-emerald-700'
  if (stepStatus === 'terminal') return 'border-rose-200 bg-rose-50 text-rose-700'
  if (stepStatus === 'current') return 'border-blue-200 bg-blue-50 text-blue-700'
  return 'border-[color:var(--ops-stroke-soft)] bg-[color:var(--ops-panel-subtle)] text-[color:var(--ops-text-caption)]'
}

function lifecycleDotTone(stepStatus: 'done' | 'current' | 'upcoming' | 'terminal') {
  if (stepStatus === 'done') return 'bg-emerald-500'
  if (stepStatus === 'terminal') return 'bg-rose-500'
  if (stepStatus === 'current') return 'bg-blue-500'
  return 'bg-slate-300'
}

export function RequirementLifecycleStepper({ detail }: Readonly<{ detail: AgentRequirementDetail }>) {
  const state = detail.requirement.state || detail.state || detail.requirement.status || 'draft'
  const currentIndex = lifecycleIndex(detail, state)
  const isTerminal = state === 'failed' || state === 'cancelled' || state === 'deleted'
  const description = lifecycleDescription(detail, state)
  const currentStep = LIFECYCLE_STEPS[currentIndex] || LIFECYCLE_STEPS[0]
  return (
    <div data-testid="requirement-lifecycle" className="mb-5 rounded-2xl border border-[color:var(--ops-stroke-soft)] bg-[color:var(--ops-panel)] px-4 py-4">
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <StateBadge tone={isTerminal ? 'blocked' : statusTone(state)}>{isTerminal ? (state === 'failed' ? '需求失败' : state === 'deleted' ? '需求已删除' : '需求已关闭') : `当前：${currentStep.label}`}</StateBadge>
        <span data-testid="requirement-lifecycle-current" className="text-sm text-[color:var(--ops-text-muted)]">
          {description}
        </span>
      </div>
      <div className="overflow-x-auto pb-1">
        <div className="flex min-w-max items-stretch gap-2">
          {LIFECYCLE_STEPS.map((step, index) => {
            const stepStatus = isTerminal && index === currentIndex ? 'terminal' : index < currentIndex ? 'done' : index === currentIndex ? 'current' : 'upcoming'
            return (
              <div key={step.key} className="flex items-center">
                <div
                  data-testid={`requirement-lifecycle-step-${step.key}`}
                  data-state={stepStatus}
                  className={`min-w-[112px] rounded-2xl border px-3 py-3 ${lifecycleStepTone(stepStatus)}`}
                >
                  <div className="flex items-center gap-2">
                    <span className={`h-2.5 w-2.5 rounded-full ${lifecycleDotTone(stepStatus)}`} />
                    <span className="text-xs font-semibold">{step.label}</span>
                  </div>
                  <div className="mt-1 text-[10px] uppercase tracking-[0.16em] opacity-70">{stepStatus}</div>
                </div>
                {index < LIFECYCLE_STEPS.length - 1 ? <div className="mx-2 h-px w-7 self-center bg-[color:var(--ops-stroke-soft)]" /> : null}
              </div>
            )
          })}
        </div>
      </div>
    </div>
  )
}
