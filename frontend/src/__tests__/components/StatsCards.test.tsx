import { render, screen } from '@testing-library/react'
import { StatsCards } from '@/components/dashboard/StatsCards'

describe('StatsCards', () => {
  const summary = { applications: 1500, approved: 790, declined: 210, waiting: 12 }

  it('shows the four numbers a loan officer checks first', () => {
    render(<StatsCards summary={summary} />)

    expect(screen.getByText('Applications')).toBeInTheDocument()
    expect(screen.getByText('1,500')).toBeInTheDocument()
    expect(screen.getByText('Approved')).toBeInTheDocument()
    expect(screen.getByText('Declined')).toBeInTheDocument()
    expect(screen.getByText('210')).toBeInTheDocument()
    expect(screen.getByText('Waiting for a decision')).toBeInTheDocument()
    expect(screen.getByText('12')).toBeInTheDocument()
  })

  it('shows the approval rate as a whole percentage of decided applications', () => {
    render(<StatsCards summary={summary} />)
    // 790 of 1,000 decided; the 500 still open are not part of the rate.
    expect(screen.getByText('79%')).toBeInTheDocument()
    expect(screen.getByText('790 of 1,000 decided')).toBeInTheDocument()
  })

  it('has no operator numbers such as LLM spend or latency', () => {
    render(<StatsCards summary={summary} />)
    expect(screen.queryByText(/LLM/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/p95/i)).not.toBeInTheDocument()
  })

  it('reads sensibly before anything is decided', () => {
    render(<StatsCards summary={{ applications: 0, approved: 0, declined: 0, waiting: 0 }} />)
    expect(screen.getByText('–')).toBeInTheDocument()
    expect(screen.getByText('nothing decided yet')).toBeInTheDocument()
  })
})
