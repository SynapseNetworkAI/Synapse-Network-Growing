// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, expect, it, vi } from 'vitest'
import RequirementDetail from './RequirementDetail'

const api = vi.hoisted(() => ({ getRequirement: vi.fn(), getProjects: vi.fn() }))
vi.mock('../api', () => ({ api }))
vi.mock('../components/workbench', async importOriginal => ({
  ...await importOriginal<typeof import('../components/workbench')>(),
  useToast: () => ({ success: vi.fn(), error: vi.fn() }),
}))

function detail(status: string, resolution: string | null = null) {
  const waiting = status === 'awaiting_operator'
  return {
    requirement: {
      id: 3, title: '九九乘法表', description_markdown: '验证输出', acceptance_criteria_markdown: '输出正确', status: waiting ? 'blocked' : 'in_progress',
      state: waiting ? 'awaiting_operator' : 'executing', priority: 'normal', allowed_actions: ['view_workflow'],
    },
    attachments: [], execution_plan: {}, acceptance_contract: {}, assets_status: 'ready',
    active_workflow_run_id: 3,
    active_workflow_run_summary: {
      id: 3, status, current_state: status, workflow_key: 'agent_self_repair',
      resolution, pending_human_gate_count: waiting ? 1 : 0,
    },
  }
}

async function openDetail() {
  vi.useFakeTimers()
  api.getProjects.mockResolvedValue([])
  await act(async () => {
    render(
      <MemoryRouter initialEntries={['/requirements/3']}>
        <Routes>
          <Route path="/requirements/:id" element={<RequirementDetail />} />
          <Route path="/workflows/:id" element={<div>工作流门禁</div>} />
        </Routes>
      </MemoryRouter>,
    )
  })
}

afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.resetAllMocks()
})

it('refreshes regression progress, stops on timeout and links to the gate', async () => {
  api.getRequirement.mockResolvedValueOnce(detail('awaiting_ci'))
    .mockRejectedValueOnce(new Error('temporary outage'))
    .mockResolvedValueOnce(detail('awaiting_operator', 'ci_timeout_needs_human'))
  await openDetail()
  expect(screen.getByTestId('requirement-lifecycle-current').textContent).toContain('正在执行最终回归')
  await act(async () => { await vi.advanceTimersByTimeAsync(5000) })
  expect(screen.getByTestId('requirement-lifecycle-current').textContent).toContain('最终回归超时')
  await act(async () => { await vi.advanceTimersByTimeAsync(30000) })
  expect(api.getRequirement).toHaveBeenCalledTimes(3)
  expect(api.getProjects).toHaveBeenCalledTimes(1)
  fireEvent.click(screen.getByText('查看待处理事项'))
  expect(screen.getByText('工作流门禁')).toBeTruthy()
})

it('does not overlap refreshes while a slow response is outstanding', async () => {
  api.getRequirement.mockResolvedValueOnce(detail('running')).mockReturnValueOnce(new Promise(() => {}))
  await openDetail()
  await act(async () => { await vi.advanceTimersByTimeAsync(20000) })
  expect(api.getRequirement).toHaveBeenCalledTimes(2)
})

it('shows the delivered pull request when the operator gate appears', async () => {
  const review = detail('awaiting_operator')
  const url = 'https://github.com/example/demo/pull/123'
  api.getRequirement.mockResolvedValueOnce(detail('running')).mockResolvedValueOnce({
    ...review,
    active_workflow_run_summary: { ...review.active_workflow_run_summary, delivery_pr_url: url },
  })
  await openDetail()
  await act(async () => { await vi.advanceTimersByTimeAsync(1000) })
  expect(screen.getByTestId('requirement-lifecycle-current').textContent).toContain('草稿 PR 已创建')
  expect(screen.getByRole('link', { name: '查看草稿 PR' }).getAttribute('href')).toBe(url)
})
