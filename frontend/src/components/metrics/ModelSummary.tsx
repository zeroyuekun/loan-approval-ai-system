'use client'

import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'
import { normalizeConfusionMatrix } from '@/components/metrics/ConfusionMatrix'
import type { ModelMetrics } from '@/types'

type Verdict = { label: string; className: string }

const GOOD = 'bg-emerald-50 text-emerald-800 hover:bg-emerald-50'
const WATCH = 'bg-amber-50 text-amber-800 hover:bg-amber-50'
const WEAK = 'bg-red-50 text-red-800 hover:bg-red-50'

// Conventional credit-scoring bands for AUC: 0.8+ strong, 0.7-0.8 acceptable.
function reliabilityVerdict(auc: number): Verdict {
  if (auc >= 0.8) return { label: 'Good', className: GOOD }
  if (auc >= 0.7) return { label: 'Fair', className: WATCH }
  return { label: 'Weak', className: WEAK }
}

const n = (x: number) => x.toLocaleString('en-AU')

function SummaryCard({ title, badge, children }: { title: string; badge?: Verdict | null; children: React.ReactNode }) {
  return (
    <Card>
      <CardHeader className="pb-2">
        <div className="flex items-center justify-between gap-2">
          <CardTitle className="text-base">{title}</CardTitle>
          {badge && <Badge className={badge.className}>{badge.label}</Badge>}
        </div>
      </CardHeader>
      <CardContent className="text-sm text-muted-foreground">{children}</CardContent>
    </Card>
  )
}

function BigNumber({ value, label }: { value: string; label: string }) {
  return (
    <div>
      <p className="text-2xl font-semibold tabular-nums text-foreground">{value}</p>
      <p className="text-xs">{label}</p>
    </div>
  )
}

const per100 = (part: number, whole: number) => `${Math.round((part / whole) * 100)} in 100`

/**
 * The three questions a lender asks of the model, answered in plain words.
 * Every figure comes from the held-out test set. The trade-offs (good borrowers
 * declined, approval gaps between groups) are in the Fairness and data-scientist
 * tabs below.
 */
export function ModelSummary({ metrics }: { metrics: ModelMetrics }) {
  const auc = metrics.auc_roc
  // Positive class = approved: tp = approved and repaid, fp = approved and did
  // not repay, tn = declined and would not have repaid.
  const { tp, fp, tn } = normalizeConfusionMatrix(metrics.confusion_matrix)
  const approved = tp + fp
  const defaulters = tn + fp

  return (
    <div className="space-y-2">
      <div className="grid gap-4 md:grid-cols-3">
        <SummaryCard title="How reliable is it?" badge={auc != null ? reliabilityVerdict(auc) : null}>
          {auc == null ? (
            'No reliability score recorded for this model.'
          ) : (
            <div className="space-y-2">
              <BigNumber value={`${Math.round(auc * 100)} in 100`} label="times it ranks the safer borrower higher" />
              <p>Given one borrower who repaid and one who did not, how often it rates the one who repaid as safer.</p>
            </div>
          )}
        </SummaryCard>

        <SummaryCard title="When it approves">
          {approved === 0 ? (
            'No test results recorded for this model.'
          ) : (
            <div className="space-y-2">
              <BigNumber value={per100(tp, approved)} label="approved loans are repaid" />
              <p>Out of {n(approved)} loans it approved in testing.</p>
            </div>
          )}
        </SummaryCard>

        <SummaryCard title="When it declines">
          {defaulters === 0 ? (
            'No test results recorded for this model.'
          ) : (
            <div className="space-y-2">
              <BigNumber value={per100(tn, defaulters)} label="borrowers who would not repay are caught" />
              <p>Out of {n(defaulters)} test borrowers who did not repay.</p>
            </div>
          )}
        </SummaryCard>
      </div>
      <p className="text-xs text-muted-foreground">Trade-offs and fairness by group are in the tabs below.</p>
    </div>
  )
}
