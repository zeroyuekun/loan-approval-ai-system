import { Card } from '@/components/ui/card'
import { wholePercent } from '@/lib/utils'
import type { DashboardStats } from '@/types'

interface StatsCardsProps {
  summary: DashboardStats['last_30_days']
}

/**
 * The four numbers a loan officer checks first. Plain figures with one short
 * line each; the window ("last 30 days") is stated once above them.
 */
export function StatsCards({ summary }: StatsCardsProps) {
  const applications = summary?.applications ?? 0
  const approved = summary?.approved ?? 0
  const declined = summary?.declined ?? 0
  const waiting = summary?.waiting ?? 0
  const decided = approved + declined

  const stats = [
    {
      title: 'Applications',
      value: applications.toLocaleString('en-AU'),
      note: 'received',
    },
    {
      title: 'Approved',
      value: decided > 0 ? wholePercent(approved / decided) : '–',
      note: decided > 0 ? `${approved.toLocaleString('en-AU')} of ${decided.toLocaleString('en-AU')} decided` : 'nothing decided yet',
    },
    {
      title: 'Declined',
      value: declined.toLocaleString('en-AU'),
      note: declined > 0 ? 'reasons below' : 'none',
    },
    {
      title: 'Waiting for a decision',
      value: waiting.toLocaleString('en-AU'),
      note: 'right now',
    },
  ]

  return (
    <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
      {stats.map((stat) => (
        <Card key={stat.title} className="p-5">
          <p className="text-sm text-muted-foreground">{stat.title}</p>
          <p className="mt-1 text-3xl font-semibold tabular-nums tracking-tight">{stat.value}</p>
          <p className="mt-1 text-xs text-muted-foreground">{stat.note}</p>
        </Card>
      ))}
    </div>
  )
}
