import { render, screen, fireEvent } from '@testing-library/react'
import { RepaymentCalculator } from '@/components/applications/RepaymentCalculator'

// The figures the approval email quotes for a $20,000 personal loan over 36 months.
const QUOTE = {
  interest_rate: 9.5,
  comparison_rate: 9.86,
  comparison_benchmark: '$30,000 unsecured personal loan over a 5-year term',
}

describe('RepaymentCalculator', () => {
  it('uses the quoted rate, so repayments match the approval email', () => {
    render(<RepaymentCalculator loanAmount={20000} loanTermMonths={36} quote={QUOTE} />)

    expect(screen.getByText('9.50% p.a.')).toBeInTheDocument()
    expect(screen.getByText('Comparison 9.86% p.a.*')).toBeInTheDocument()
    expect(screen.getByText('Monthly Repayment').closest('div')?.textContent).toContain('$640.66')
    expect(screen.getByText(/\$30,000 unsecured personal loan over a 5-year term/)).toBeInTheDocument()
  })

  it('labels the rate indicative and shows no comparison rate when none was quoted', () => {
    render(<RepaymentCalculator loanAmount={300000} loanTermMonths={360} />)

    expect(screen.getByText('Indicative rate')).toBeInTheDocument()
    expect(screen.getByText('6.50% p.a.')).toBeInTheDocument()
    expect(screen.queryByText(/Comparison/)).not.toBeInTheDocument()
    // $300k at 6.5% over 30 years is about $1,896 a month.
    expect(screen.getByText('Monthly Repayment').closest('div')?.textContent).toMatch(/\$1,89[0-9]/)
  })

  it('renders the term', () => {
    render(<RepaymentCalculator loanAmount={500000} loanTermMonths={240} />)

    expect(screen.getByText('240 months')).toBeInTheDocument()
  })

  it('shows stress test buttons', () => {
    render(<RepaymentCalculator />)

    expect(screen.getByText('Base')).toBeInTheDocument()
    expect(screen.getByText('+1%')).toBeInTheDocument()
    expect(screen.getByText('+2%')).toBeInTheDocument()
    expect(screen.getByText('+3%')).toBeInTheDocument()
  })

  it('adds the stress buffer to the quoted rate and hides the comparison rate, which only applies to the quote', () => {
    render(<RepaymentCalculator loanAmount={20000} loanTermMonths={36} quote={QUOTE} />)

    fireEvent.click(screen.getByText('+3%'))

    expect(screen.getByText('12.50% p.a.')).toBeInTheDocument()
    expect(screen.getByText(/Increase from stress test/)).toBeInTheDocument()
    expect(screen.queryByText(/Comparison 9\.86/)).not.toBeInTheDocument()
  })

  it('displays APRA serviceability note', () => {
    render(<RepaymentCalculator />)

    expect(screen.getByText(/APRA serviceability/)).toBeInTheDocument()
  })
})
