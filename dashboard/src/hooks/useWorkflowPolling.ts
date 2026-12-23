import { useEffect, useEffectEvent } from 'react'
import type { DeclarativeWorkflowRunSummary } from '../api'

export function isActiveRun(run: DeclarativeWorkflowRunSummary | null | undefined) {
  return !!run && !run.pending_human_gate_count &&
    ['pending', 'queued', 'running', 'awaiting_ci', 'processing_ci_result'].includes(run.status)
}

// Poll one request at a time. Cleanup also invalidates responses already in flight.
export function useWorkflowPolling<T>(
  id: number | null,
  load: (id: number) => Promise<T>,
  update: (value: T) => DeclarativeWorkflowRunSummary | null | undefined,
  onError?: () => void,
) {
  const received = useEffectEvent(update)
  const failed = useEffectEvent(() => onError?.())
  useEffect(() => {
    if (id === null) return
    let stopped = false
    let timer: number
    let failures = 0
    async function poll(key: number) {
      try {
        const next = await load(key)
        if (stopped) return
        failures = 0
        const run = received(next)
        if (!isActiveRun(run)) return
        timer = window.setTimeout(() => poll(key), run?.status === 'awaiting_ci' ? 5000 : 2000)
      } catch {
        if (stopped) return
        failures += 1
        failed()
        timer = window.setTimeout(() => poll(key), Math.min(30000, 2000 * 2 ** failures))
      }
    }
    timer = window.setTimeout(() => poll(id), 1000)
    return () => {
      stopped = true
      window.clearTimeout(timer)
    }
  }, [id, load])
}
