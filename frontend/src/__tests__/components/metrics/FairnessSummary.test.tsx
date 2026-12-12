import { describe, expect, it } from 'vitest'
import { plainFairness } from '@/components/metrics/FairnessSummary'

const group = (count: number, rate: number, included = true) => ({
  count,
  predicted_approval_rate: rate,
  actual_approval_rate: rate,
  tpr: 0.5,
  fpr: 0.05,
  included_in_fairness: included,
})

describe('plainFairness', () => {
  it('flags a group approved less than 80% as often as the best one, in plain words', () => {
    const result = plainFairness('employment_type', {
      groups: {
        payg_permanent: group(900, 0.36),
        contract: group(300, 0.29),
        self_employed: group(250, 0.23),
      },
    })!

    expect(result.title).toBe('By employment type')
    expect(result.flagged).toBe(true)
    expect(result.rows.map((r) => [r.name, r.verdict])).toEqual([
      ['Permanent', 'ok'],
      ['Contract', 'ok'], // 0.29 / 0.36 = 0.81, inside the 80% rule
      ['Self-employed', 'lower'],
    ])
    expect(result.sentence).toBe(
      'Self-employed applicants are approved less often: 23% vs 36% for Permanent. ' +
        'This is expected: lending rules treat less stable income as higher risk.',
    )
  })

  it('says groups are similar when none is far behind', () => {
    const result = plainFairness('applicant_type', {
      groups: { couple: group(800, 0.34), single: group(700, 0.3) },
    })!
    expect(result.flagged).toBe(false)
    expect(result.sentence).toBe('All groups are approved at similar rates.')
  })

  it('marks small groups as too few to judge and never compares against them', () => {
    const result = plainFairness('state', {
      groups: { NSW: group(900, 0.33), VIC: group(800, 0.34), NT: group(12, 0.9, false) },
    })!
    const nt = result.rows.find((r) => r.name === 'NT')!
    expect(nt.verdict).toBe('too-few')
    // NT's 90% is not the yardstick, so NSW and VIC both pass.
    expect(result.flagged).toBe(false)
  })

  it('returns nothing when a check has no groups', () => {
    expect(plainFairness('state', {})).toBeNull()
  })
})
