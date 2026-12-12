'use client'

import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'
import { normalizeConfusionMatrix } from '@/components/metrics/ConfusionMatrix'
import { plainFairness } from '@/components/metrics/FairnessSummary'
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

/** The three questions a loan officer asks of the model, answered in plain words. */
export function ModelSummary({ metrics }: { metrics: ModelMetrics }) {
  const auc = metrics.auc_roc
  // Positive class = approved, so a false negative is a good borrower declined.
  const { tp, fp, tn, fn } = normalizeConfusionMatrix(metrics.confusion_matrix)
  const tested = tp + fp + tn + fn
  const fairness = Object.entries(metrics.fairness_metrics ?? {})
    .map(([attribute, data]) => plainFairness(attribute, data as Record<string, unknown>))
    .filter((f) => f !== null)
  const flagged = fairness.filter((f) => f.flagged)

  return (
    <div className="grid gap-4 md:grid-cols-3">
      <SummaryCard title="How reliable is it?" badge={auc != null ? reliabilityVerdict(auc) : null}>
        {auc == null ? (
          'No reliability score recorded for this model.'
        ) : (
          <div className="space-y-2">
            <BigNumber value={`${Math.round(auc * 100)} in 100`} label="times it picks the safer borrower" />
            <p>Given one borrower who repaid and one who did not, how often it rates the one who repaid as safer.</p>
          </div>
        )}
      </SummaryCard>

      <SummaryCard title="What mistakes does it make?">
        {tested === 0 ? (
          'No test results recorded for this model.'
        ) : (
          <div className="space-y-3">
            <p>Tested on {n(tested)} past applications it had not seen:</p>
            <div className="grid grid-cols-2 gap-3">
              <BigNumber value={n(fn)} label="turned away who would have repaid" />
              <BigNumber value={n(fp)} label="approved who did not repay" />
            </div>
            {fn > fp * 2 && <p>It leans cautious: it turns away more good borrowers than it lets risky ones through.</p>}
            {fp > fn * 2 && <p>It leans generous: it lets more risky borrowers through than it turns good ones away.</p>}
          </div>
        )}
      </SummaryCard>

      <SummaryCard
        title="Does it treat groups fairly?"
        badge={
          fairness.length === 0
            ? null
            : flagged.length === 0
              ? { label: 'Yes', className: GOOD }
              : { label: 'Worth a look', className: WATCH }
        }
      >
        {fairness.length === 0 ? (
          'No fairness check recorded for this model.'
        ) : flagged.length === 0 ? (
          'Every group is approved at a similar rate.'
        ) : (
          <ul className="space-y-2">
            {flagged.map((f) => (
              <li key={f.title}>{f.sentence}</li>
            ))}
          </ul>
        )}
      </SummaryCard>
    </div>
  )
}
