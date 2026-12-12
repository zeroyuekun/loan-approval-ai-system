import { describe, expect, it } from 'vitest'
import { render, screen } from '@testing-library/react'
import { ApprovalTrendChart, buildDailyRows } from '@/components/dashboard/ApprovalTrendChart'

// recharts' ResponsiveContainer needs ResizeObserver, which jsdom lacks.
class ResizeObserverMock {
  observe() {}
  unobserve() {}
  disconnect() {}
}
globalThis.ResizeObserver = ResizeObserverMock as unknown as typeof ResizeObserver

const today = new Date(2026, 11, 13) // 13 Dec 2026, local time

describe('buildDailyRows', () => {
  it('returns one row per calendar day for the 30-day window, ending today', () => {
    const rows = buildDailyRows([], [], today)
    expect(rows).toHaveLength(30)
    expect(rows[0].iso).toBe('2026-11-14')
    expect(rows[29].iso).toBe('2026-12-13')
  })

  it('fills quiet days with zeros instead of dropping them', () => {
    const rows = buildDailyRows(
      [
        { date: '2026-12-01', count: 3 },
        { date: '2026-12-10', count: 2 },
      ],
      [
        { date: '2026-12-01', rate: 50, approved: 1, denied: 1 },
        { date: '2026-12-10', rate: 100, approved: 2, denied: 0 },
      ],
      today,
    )
    const byIso = Object.fromEntries(rows.map((r) => [r.iso, r]))
    expect(byIso['2026-12-01']).toMatchObject({ approved: 1, declined: 1, pending: 1 })
    expect(byIso['2026-12-05']).toMatchObject({ approved: 0, declined: 0, pending: 0 })
    expect(byIso['2026-12-10']).toMatchObject({ approved: 2, declined: 0, pending: 0 })
  })

  it('extends the window rather than dropping a day the server included', () => {
    const rows = buildDailyRows([{ date: '2026-11-13', count: 1 }], [], today)
    expect(rows[0].iso).toBe('2026-11-13')
    expect(rows[0].pending).toBe(1)
    expect(rows).toHaveLength(31)
  })
})

describe('ApprovalTrendChart', () => {
  it('shows the outcome totals in the legend and a table of busy days', () => {
    const iso = (offset: number) => {
      const d = new Date()
      d.setDate(d.getDate() - offset)
      return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
    }
    render(
      <ApprovalTrendChart
        volume={[
          { date: iso(3), count: 5 },
          { date: iso(1), count: 4 },
        ]}
        approvalTrend={[
          { date: iso(3), rate: 75, approved: 3, denied: 1 },
          { date: iso(1), rate: 66.7, approved: 2, denied: 1 },
        ]}
      />,
    )
    // The headline rate lives in the dashboard's top numbers, not here.
    expect(screen.queryByText(/approved of/)).not.toBeInTheDocument()
    const legend = screen.getByRole('list', { name: 'Legend' })
    expect(legend).toHaveTextContent('Approved5')
    expect(legend).toHaveTextContent('Declined2')
    expect(legend).toHaveTextContent('In progress2')
    expect(screen.getByRole('img')).toHaveAccessibleName(/9 applications, 5 approved, 2 declined, 2 in progress/)
    // The table view lists only days with activity.
    expect(screen.getAllByRole('row')).toHaveLength(3)
  })

  it('shows the empty state when nothing arrived in the window', () => {
    render(<ApprovalTrendChart volume={[]} approvalTrend={[]} />)
    expect(screen.getByText('No applications in the last 30 days.')).toBeInTheDocument()
    expect(screen.queryByText(/approved of/)).not.toBeInTheDocument()
  })
})
