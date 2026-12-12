'use client'

import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import type { DashboardStats } from '@/types'

interface DeclineReasonsCardProps {
  data: DashboardStats['decline_reasons']
}

export function DeclineReasonsCard({ data }: DeclineReasonsCardProps) {
  const { reasons, total_declines: total } = data

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">Why applications were declined</CardTitle>
        <CardDescription>
          {total === 0
            ? 'No declines yet.'
            : `How many of the ${total.toLocaleString('en-AU')} ${total === 1 ? 'decline' : 'declines'} gave each reason.`}
        </CardDescription>
      </CardHeader>
      {reasons.length > 0 && (
        <CardContent>
          <ul className="space-y-4">
            {reasons.map((r) => (
              <li key={r.code}>
                <div className="flex items-baseline justify-between gap-4 text-sm">
                  <span>{r.reason}</span>
                  <span className="shrink-0 tabular-nums text-muted-foreground">
                    {r.count.toLocaleString('en-AU')} of {total.toLocaleString('en-AU')}
                  </span>
                </div>
                <div className="mt-1.5 h-1.5 rounded-full bg-muted" aria-hidden="true">
                  <div className="h-1.5 rounded-full bg-slate-500" style={{ width: `${r.share}%` }} />
                </div>
              </li>
            ))}
          </ul>
        </CardContent>
      )}
    </Card>
  )
}
