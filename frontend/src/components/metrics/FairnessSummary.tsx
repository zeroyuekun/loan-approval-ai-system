'use client'

import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { titleCase } from '@/lib/utils'
import type { ModelMetrics } from '@/types'

/**
 * Fairness for loan officers: per group, how often the model approves, and
 * whether that is far below the best-treated group. Uses the same rule as
 * the technical view (the four-fifths rule on the model's approval rates)
 * without the data-science vocabulary.
 */

export type GroupVerdict = 'ok' | 'lower' | 'too-few'

export interface GroupRow {
  name: string
  tested: number
  approvalRate: number
  verdict: GroupVerdict
}

export interface PlainFairness {
  title: string
  rows: GroupRow[]
  sentence: string
  flagged: boolean
}

// Why a gap is there, for the attributes this model checks. Kept to what the
// data actually does: lending rules treat casual and newer self-employed
// income as less stable, and the test data gives each state different
// incomes and credit scores.
const WHY: Record<string, string> = {
  employment_type: 'This is expected: lending rules treat less stable income as higher risk.',
  state: 'This mostly reflects different incomes and credit scores between states in the test data.',
}

const TITLES: Record<string, string> = {
  employment_type: 'By employment type',
  applicant_type: 'By single or couple',
  state: 'By state',
}

// Short names that read naturally in a sentence ("Casual applicants ...").
// States stay as their codes, which officers already use.
const GROUP_LABELS: Record<string, string> = {
  payg_permanent: 'Permanent',
  payg_casual: 'Casual',
  self_employed: 'Self-employed',
  contract: 'Contract',
  single: 'Single',
  couple: 'Couple',
}

const groupLabel = (key: string) => GROUP_LABELS[key.toLowerCase()] ?? titleCase(key)

const pct = (x: number) => `${Math.round(x * 100)}%`

export function plainFairness(attribute: string, data: Record<string, unknown>): PlainFairness | null {
  const groups = data?.groups as
    | Record<string, { count: number; predicted_approval_rate: number; included_in_fairness?: boolean }>
    | undefined
  if (!groups || Object.keys(groups).length === 0) return null

  const entries = Object.entries(groups).map(([key, g]) => ({
    name: groupLabel(key),
    tested: g.count,
    approvalRate: g.predicted_approval_rate,
    judged: g.included_in_fairness !== false,
  }))
  const judged = entries.filter((e) => e.judged)
  const best = judged.reduce((a, b) => (b.approvalRate > a.approvalRate ? b : a), judged[0])

  const rows: GroupRow[] = entries
    .map((e) => ({
      name: e.name,
      tested: e.tested,
      approvalRate: e.approvalRate,
      verdict: (!e.judged || !best
        ? 'too-few'
        : best.approvalRate > 0 && e.approvalRate / best.approvalRate < 0.8
          ? 'lower'
          : 'ok') as GroupVerdict,
    }))
    .sort((a, b) => b.approvalRate - a.approvalRate)

  const lower = rows.filter((r) => r.verdict === 'lower')
  let sentence: string
  if (!best || judged.length < 2) {
    sentence = 'Not enough applications in each group to compare yet.'
  } else if (lower.length === 0) {
    sentence = 'All groups are approved at similar rates.'
  } else {
    const worst = lower[lower.length - 1]
    sentence = `${worst.name} applicants are approved less often: ${pct(worst.approvalRate)} vs ${pct(best.approvalRate)} for ${best.name}.`
    if (WHY[attribute]) sentence += ` ${WHY[attribute]}`
  }

  return { title: TITLES[attribute] ?? `By ${titleCase(attribute).toLowerCase()}`, rows, sentence, flagged: lower.length > 0 }
}

const VERDICT: Record<GroupVerdict, { text: string; className: string }> = {
  ok: { text: 'OK', className: 'text-muted-foreground' },
  lower: { text: 'Lower than others', className: 'font-medium text-amber-700' },
  'too-few': { text: 'Too few to judge', className: 'text-muted-foreground' },
}

export function FairnessSummary({ metrics }: { metrics: ModelMetrics }) {
  const sections = Object.entries(metrics.fairness_metrics ?? {})
    .map(([attribute, data]) => plainFairness(attribute, data as Record<string, unknown>))
    .filter((s): s is PlainFairness => s !== null)

  if (sections.length === 0) {
    return <p className="text-sm text-muted-foreground">No fairness check recorded for this model.</p>
  }

  return (
    <div className="space-y-4">
      <p className="text-sm text-muted-foreground">
        How often the model approves each group. Flagged when far below the best-treated group.
      </p>
      <div className="grid gap-4 lg:grid-cols-3">
        {sections.map((s) => (
          <Card key={s.title}>
            <CardHeader className="pb-3">
              <CardTitle className="text-base">{s.title}</CardTitle>
              <CardDescription className={s.flagged ? 'text-amber-800' : undefined}>{s.sentence}</CardDescription>
            </CardHeader>
            <CardContent>
              <table className="w-full text-sm">
                <thead className="text-xs text-muted-foreground">
                  <tr>
                    <th className="pb-2 text-left font-medium">Group</th>
                    <th className="pb-2 text-right font-medium">Approved</th>
                    <th className="pb-2 text-right font-medium">Status</th>
                  </tr>
                </thead>
                <tbody className="tabular-nums">
                  {s.rows.map((r) => (
                    <tr key={r.name} className="border-t">
                      <td className="py-1.5">{r.name}</td>
                      <td className="py-1.5 text-right">{pct(r.approvalRate)}</td>
                      <td className={`py-1.5 text-right ${VERDICT[r.verdict].className}`}>{VERDICT[r.verdict].text}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </CardContent>
          </Card>
        ))}
      </div>
    </div>
  )
}
