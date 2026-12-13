import { isAssessmentInFlight } from '@/lib/utils'

/** Exponential polling backoff: 2s -> 4s -> 8s -> 16s -> 30s max. */
export function nextPollInterval(pollCount: number): number {
  return Math.min(2000 * Math.pow(2, pollCount), 30000)
}

const IN_FLIGHT_POLL_MS = 5_000
// The backend retries a failed dispatch once per 60s beat tick
const QUEUE_RETRY_POLL_MS = 60_000

/** How often to re-fetch an application with this status; false once it is settled. */
export function applicationPollInterval(status: string | undefined): number | false {
  if (status === 'queue_failed') return QUEUE_RETRY_POLL_MS
  return status && isAssessmentInFlight(status) ? IN_FLIGHT_POLL_MS : false
}

/** Celery states after which a task will never change again. */
const TERMINAL_TASK_STATES = new Set(['SUCCESS', 'FAILURE', 'REVOKED'])

export function isTerminalTaskStatus(status: string | undefined): boolean {
  return status !== undefined && TERMINAL_TASK_STATES.has(status)
}

/**
 * Longest a client keeps polling one task. Celery reports PENDING forever for
 * an unknown or expired task id, so without a cap a stale id polls until the
 * tab closes.
 */
export const MAX_TASK_POLL_MS = 15 * 60 * 1000

export function taskPollingExpired(startedAt: number, now: number = Date.now()): boolean {
  return now - startedAt > MAX_TASK_POLL_MS
}
