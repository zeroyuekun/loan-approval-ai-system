import { render, screen } from '@testing-library/react'
import { usePathname } from 'next/navigation'
import { DashboardLayout } from '@/components/layout/DashboardLayout'

vi.mock('next/navigation', () => ({
  usePathname: vi.fn(() => '/dashboard'),
}))

vi.mock('next/link', () => ({
  default: ({ children, href, ...props }: React.PropsWithChildren<{ href: string }>) => (
    <a href={href} {...props}>{children}</a>
  ),
}))

vi.mock('@/lib/auth', () => ({
  useAuth: () => ({
    user: { username: 'admin', first_name: 'Admin', last_name: 'User', role: 'admin' },
    logout: vi.fn(),
  }),
}))

vi.mock('@/components/ui/logo', () => ({
  LogoIcon: () => <div data-testid="logo-icon" />,
}))

describe('DashboardLayout', () => {
  it.each([
    ['/dashboard/audit', 'Audit Log'],
    ['/dashboard/emails', 'Generated Emails'],
    ['/dashboard/applications/abc', 'Application Detail'],
  ])('titles %s as "%s"', (pathname, title) => {
    vi.mocked(usePathname).mockReturnValue(pathname)

    render(<DashboardLayout>content</DashboardLayout>)

    expect(screen.getByRole('heading', { level: 2, name: title })).toBeInTheDocument()
  })
})
