'use client'

import { useState, useMemo } from 'react'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Button } from '@/components/ui/button'
import { Calculator, TrendingUp } from 'lucide-react'
import { cn, formatCurrency } from '@/lib/utils'
import type { QuotedRate } from '@/types'

/** Shown until a rate is quoted (no decision yet, or a denial). */
const INDICATIVE_RATE = 6.5

interface RepaymentCalculatorProps {
  loanAmount?: number
  loanTermMonths?: number
  /** The rate the approval email quoted; without it the estimate uses an indicative rate. */
  quote?: QuotedRate | null
}

/**
 * Calculate monthly P&I repayment.
 * Formula: M = P * r * (1+r)^n / ((1+r)^n - 1)
 * where P = principal, r = monthly rate, n = number of months
 */
function calculateMonthlyRepayment(principal: number, annualRate: number, months: number): number {
  if (principal <= 0 || months <= 0) return 0
  if (annualRate <= 0) return principal / months

  const monthlyRate = annualRate / 100 / 12
  const factor = Math.pow(1 + monthlyRate, months)
  return (principal * monthlyRate * factor) / (factor - 1)
}

export function RepaymentCalculator({
  loanAmount = 300000,
  loanTermMonths = 360,
  quote,
}: RepaymentCalculatorProps) {
  const [stressBuffer, setStressBuffer] = useState(0)

  const interestRate = quote?.interest_rate ?? INDICATIVE_RATE
  const effectiveRate = interestRate + stressBuffer
  // The quoted comparison rate is for the quoted rate only, not a stressed one.
  const comparison = stressBuffer === 0 ? quote : null

  const results = useMemo(() => {
    const monthly = calculateMonthlyRepayment(loanAmount, effectiveRate, loanTermMonths)
    const totalRepayment = monthly * loanTermMonths
    const totalInterest = totalRepayment - loanAmount

    return { monthly, totalRepayment, totalInterest }
  }, [loanAmount, effectiveRate, loanTermMonths])

  const baseResults = useMemo(() => {
    const monthly = calculateMonthlyRepayment(loanAmount, interestRate, loanTermMonths)
    return { monthly }
  }, [loanAmount, interestRate, loanTermMonths])

  const stressIncrease = results.monthly - baseResults.monthly

  return (
    <Card>
      <CardHeader className="pb-3">
        <CardTitle className="flex items-center gap-2 text-base">
          <Calculator className="h-4 w-4 text-blue-600" />
          Repayment Estimator
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-5">
        <div className="grid grid-cols-3 gap-4">
          <div>
            <p className="text-xs text-muted-foreground">Loan Amount</p>
            <p className="font-semibold text-sm">{formatCurrency(loanAmount)}</p>
          </div>
          <div>
            <p className="text-xs text-muted-foreground">Term</p>
            <p className="font-semibold text-sm">{loanTermMonths} months</p>
          </div>
          <div>
            <p className="text-xs text-muted-foreground">{quote ? 'Rate' : 'Indicative rate'}</p>
            <p className="font-semibold text-sm">{effectiveRate.toFixed(2)}% p.a.</p>
            {comparison && (
              <p className="text-xs text-muted-foreground">
                Comparison {comparison.comparison_rate.toFixed(2)}% p.a.*
              </p>
            )}
          </div>
        </div>

        {/* Stress test buttons */}
        <div className="space-y-2">
          <div className="flex items-center gap-1.5">
            <TrendingUp className="h-3.5 w-3.5 text-amber-600" />
            <span className="text-xs font-medium">Interest Rate Stress Test</span>
          </div>
          <div className="flex gap-2">
            {[0, 1, 2, 3].map((buffer) => (
              <Button
                key={buffer}
                variant="outline"
                size="sm"
                className={cn(
                  "flex-1 text-xs",
                  stressBuffer === buffer && "bg-amber-50 border-amber-300 text-amber-800"
                )}
                onClick={() => setStressBuffer(buffer)}
                aria-pressed={stressBuffer === buffer}
                aria-label={buffer === 0 ? 'Base rate' : `Plus ${buffer} percent stress test`}
              >
                {buffer === 0 ? 'Base' : `+${buffer}%`}
              </Button>
            ))}
          </div>
          <p className="text-[11px] text-muted-foreground">
            APRA serviceability: lenders must assess at a buffer of at least +3% above the product rate.
          </p>
        </div>

        {/* Results */}
        <div className="rounded-lg bg-muted p-4 space-y-2">
          <div className="flex justify-between items-baseline">
            <span className="text-sm">Monthly Repayment</span>
            <span className="text-lg font-bold">{formatCurrency(results.monthly)}</span>
          </div>
          {stressBuffer > 0 && (
            <div className="flex justify-between items-baseline text-amber-600">
              <span className="text-xs">Increase from stress test</span>
              <span className="text-sm font-medium">+{formatCurrency(stressIncrease)}/mo</span>
            </div>
          )}
          <div className="flex justify-between items-baseline pt-1 border-t border-border/50">
            <span className="text-xs text-muted-foreground">Total Interest</span>
            <span className="text-sm text-muted-foreground">{formatCurrency(results.totalInterest)}</span>
          </div>
          <div className="flex justify-between items-baseline">
            <span className="text-xs text-muted-foreground">Total Repayment</span>
            <span className="text-sm text-muted-foreground">{formatCurrency(results.totalRepayment)}</span>
          </div>
        </div>

        <p className="text-[11px] text-muted-foreground leading-relaxed">
          This estimate is indicative only and does not constitute a loan offer. Actual
          repayments may vary based on the approved rate, fees, and loan structure. Figures
          assume principal and interest repayments over the full loan term.
        </p>
        {comparison && (
          <p className="text-[11px] text-muted-foreground leading-relaxed">
            *Comparison rate calculated on a {comparison.comparison_benchmark}. WARNING: This
            comparison rate applies only to the example given. Different loan amounts and
            terms will result in different comparison rates. Costs such as redraw fees and
            early repayment costs are not included.
          </p>
        )}
      </CardContent>
    </Card>
  )
}
