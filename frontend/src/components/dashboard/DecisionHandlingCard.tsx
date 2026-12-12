'use client'

import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import type { DashboardStats } from '@/types'

interface DecisionHandlingCardProps {
  data: DashboardStats['decision_handling']
}

export function DecisionHandlingCard({ data }: DecisionHandlingCardProps) {
  const { total } = data
  const rows = [
    { label: 'Decided automatically', count: data.automated, color: 'bg-[hsl(var(--chart-approved))]' },
    { label: 'Checked by staff, kept', count: data.reviewed, color: 'bg-slate-400' },
    // Amber: the one row worth watching. Many changes mean staff and the
    // model disagree.
    { label: 'Changed by staff', count: data.overridden, color: 'bg-amber-500' },
  ]

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">Who made the decision</CardTitle>
        <CardDescription>If staff often change decisions, the model needs checking.</CardDescription>
      </CardHeader>
      <CardContent>
        {total === 0 ? (
          <p className="text-sm text-muted-foreground">No decisions yet.</p>
        ) : (
          <>
            <div className="flex h-2 gap-0.5 overflow-hidden rounded-full" aria-hidden="true">
              {rows
                .filter((r) => r.count > 0)
                .map((r) => (
                  <div key={r.label} className={r.color} style={{ width: `${(r.count / total) * 100}%` }} />
                ))}
            </div>
            <ul className="mt-4 space-y-2 text-sm">
              {rows.map((r) => (
                <li key={r.label} className="flex items-center justify-between gap-4">
                  <span className="flex items-center gap-2">
                    <span className={`h-2.5 w-2.5 rounded-sm ${r.color}`} aria-hidden="true" />
                    {r.label}
                  </span>
                  <span className="tabular-nums text-muted-foreground">{r.count.toLocaleString('en-AU')}</span>
                </li>
              ))}
            </ul>
          </>
        )}
      </CardContent>
    </Card>
  )
}
