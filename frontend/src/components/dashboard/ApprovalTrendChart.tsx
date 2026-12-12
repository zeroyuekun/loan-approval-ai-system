'use client'

import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { ChartHoverPanel, renderEmptyTooltip, useChartHover } from '@/components/metrics/ChartHoverPanel'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'

interface ApprovalTrendChartProps {
  volume: Array<{ date: string; count: number }>
  approvalTrend: Array<{ date: string; rate: number; approved: number; denied: number }>
}

const WINDOW_DAYS = 30

// One chart, one axis: each day is a single bar split by outcome, so the bar's
// height is the day's volume and its blue share is the day's approval rate.
// Approved sits on the baseline so approvals are always measured from zero.
const SERIES = [
  { key: 'approved', label: 'Approved', color: 'hsl(var(--chart-approved))' },
  { key: 'declined', label: 'Declined', color: 'hsl(var(--chart-declined))' },
  { key: 'pending', label: 'In progress', color: 'hsl(var(--muted-foreground) / 0.35)' },
] as const

type SeriesKey = (typeof SERIES)[number]['key']

interface DayRow {
  iso: string
  label: string
  approved: number
  declined: number
  pending: number
}

function isoDay(d: Date): string {
  const m = String(d.getMonth() + 1).padStart(2, '0')
  const day = String(d.getDate()).padStart(2, '0')
  return `${d.getFullYear()}-${m}-${day}`
}

function parseDay(iso: string): Date {
  return new Date(`${iso}T00:00:00`)
}

function shortDate(iso: string): string {
  return parseDay(iso).toLocaleDateString('en-AU', { day: 'numeric', month: 'short' })
}

function longDate(iso: string): string {
  return parseDay(iso).toLocaleDateString('en-AU', { weekday: 'short', day: 'numeric', month: 'short' })
}

function percent(part: number, whole: number): string {
  if (whole === 0) return '–'
  const value = Math.round((part / whole) * 1000) / 10
  return `${Number.isInteger(value) ? value.toFixed(0) : value.toFixed(1)}%`
}

/**
 * Builds one row per calendar day so quiet days show as gaps on a true time
 * axis instead of the busy days being squeezed together.
 */
export function buildDailyRows(
  volume: ApprovalTrendChartProps['volume'],
  approvalTrend: ApprovalTrendChartProps['approvalTrend'],
  today: Date = new Date(),
): DayRow[] {
  const decided = new Map(approvalTrend.map((d) => [d.date, d]))
  const counts = new Map(volume.map((d) => [d.date, d.count]))
  const known = [...counts.keys(), ...decided.keys()].sort()

  const end = known.length > 0 && known[known.length - 1] > isoDay(today) ? parseDay(known[known.length - 1]) : today
  const start = new Date(end.getFullYear(), end.getMonth(), end.getDate() - (WINDOW_DAYS - 1))
  if (known.length > 0 && known[0] < isoDay(start)) start.setTime(parseDay(known[0]).getTime())

  const rows: DayRow[] = []
  for (let d = new Date(start); isoDay(d) <= isoDay(end); d.setDate(d.getDate() + 1)) {
    const iso = isoDay(d)
    const approved = decided.get(iso)?.approved ?? 0
    const declined = decided.get(iso)?.denied ?? 0
    const total = counts.get(iso) ?? approved + declined
    rows.push({ iso, label: shortDate(iso), approved, declined, pending: Math.max(0, total - approved - declined) })
  }
  return rows
}

interface SegmentProps {
  x?: number
  y?: number
  width?: number
  height?: number
  fill?: string
  payload?: DayRow
}

/** Rounds only the top end of whichever segment is the top of its day's stack. */
function makeSegment(key: SeriesKey) {
  const above = SERIES.slice(SERIES.findIndex((s) => s.key === key) + 1).map((s) => s.key)
  // recharts types a custom bar shape as (props: unknown) => JSX.Element.
  function Segment(props: unknown) {
    const { x = 0, y = 0, width = 0, height = 0, fill, payload } = props as SegmentProps
    if (height <= 0 || width <= 0) return <g />

    const isTop = payload ? above.every((k) => payload[k] === 0) : true
    const r = isTop ? Math.min(4, width / 2, height) : 0
    // A 2px surface gap separates stacked segments; it comes off the top of
    // every segment except the topmost one.
    const h = isTop ? height : Math.max(0, height - 2)
    const top = isTop ? y : y + 2
    const d = `M${x},${top + h} V${top + r} Q${x},${top} ${x + r},${top} H${x + width - r} Q${x + width},${top} ${x + width},${top + r} V${top + h} Z`
    return <path d={d} fill={fill} />
  }
  Segment.displayName = `Segment(${key})`
  return Segment
}

const SEGMENTS = Object.fromEntries(SERIES.map((s) => [s.key, makeSegment(s.key)])) as Record<
  SeriesKey,
  ReturnType<typeof makeSegment>
>

export function ApprovalTrendChart({ volume, approvalTrend }: ApprovalTrendChartProps) {
  const { active, hoverProps } = useChartHover()
  const rows = buildDailyRows(volume, approvalTrend)

  const totals = rows.reduce(
    (acc, r) => ({
      approved: acc.approved + r.approved,
      declined: acc.declined + r.declined,
      pending: acc.pending + r.pending,
    }),
    { approved: 0, declined: 0, pending: 0 },
  )
  const decided = totals.approved + totals.declined
  const applications = decided + totals.pending
  const activeDays = rows.filter((r) => r.approved + r.declined + r.pending > 0)

  // A tick every 7 days, counted back from the latest day so "today" is labelled.
  const ticks = rows.filter((_, i) => (rows.length - 1 - i) % 7 === 0).map((r) => r.label)

  const hovered = active ? rows.find((r) => r.label === active.label) : undefined
  const hoverState =
    active && hovered
      ? {
          label: longDate(hovered.iso),
          items: [
            ...SERIES.map((s) => ({ key: s.key, name: s.label, value: hovered[s.key], color: s.color })),
            {
              key: 'rate',
              name: 'Approved of decided',
              value: percent(hovered.approved, hovered.approved + hovered.declined),
              color: 'transparent',
            },
          ],
        }
      : null

  return (
    <Card>
      <CardHeader className="flex flex-row items-start justify-between gap-4 space-y-0">
        <div className="space-y-1.5">
          <CardTitle className="text-base">Applications &amp; approval rate</CardTitle>
          <CardDescription>
            Each bar is one day in the last 30 days, split by outcome. Taller bars are busier days; more blue means
            more approvals.
          </CardDescription>
        </div>
        {applications > 0 && (
          <div className="shrink-0 text-right">
            <p className="text-2xl font-semibold tabular-nums leading-none">{percent(totals.approved, decided)}</p>
            <p className="mt-1 text-xs text-muted-foreground">approved of {decided} decided</p>
            <p className="text-xs text-muted-foreground">in the last 30 days</p>
          </div>
        )}
      </CardHeader>
      <CardContent>
        {applications === 0 ? (
          <p className="py-16 text-center text-sm text-muted-foreground">No applications in the last 30 days.</p>
        ) : (
          <>
            <ul className="mb-3 flex flex-wrap gap-x-5 gap-y-1 text-xs text-muted-foreground" aria-label="Legend">
              {SERIES.map((s) => (
                <li key={s.key} className="flex items-center gap-1.5">
                  <span className="inline-block h-2.5 w-2.5 rounded-sm" style={{ backgroundColor: s.color }} aria-hidden />
                  {s.label}
                  <span className="font-medium tabular-nums text-foreground">{totals[s.key]}</span>
                </li>
              ))}
            </ul>
            <div
              role="img"
              aria-label={`Last 30 days: ${applications} applications, ${totals.approved} approved, ${totals.declined} declined, ${totals.pending} in progress. ${percent(totals.approved, decided)} of decided applications were approved.`}
            >
              <ResponsiveContainer width="100%" height={220}>
                <BarChart data={rows} margin={{ top: 4, right: 20, bottom: 0, left: -20 }} barCategoryGap="15%" {...hoverProps}>
                  <CartesianGrid vertical={false} stroke="hsl(var(--border))" />
                  <XAxis
                    dataKey="label"
                    ticks={ticks}
                    interval={0}
                    tick={{ fontSize: 12, fill: 'hsl(var(--muted-foreground))' }}
                    tickLine={false}
                    axisLine={{ stroke: 'hsl(var(--border))' }}
                  />
                  <YAxis
                    allowDecimals={false}
                    tick={{ fontSize: 12, fill: 'hsl(var(--muted-foreground))' }}
                    tickLine={false}
                    axisLine={false}
                    width={44}
                  />
                  <Tooltip content={renderEmptyTooltip} cursor={{ fill: 'hsl(var(--muted))', opacity: 0.6 }} />
                  {SERIES.map((s) => (
                    <Bar
                      key={s.key}
                      dataKey={s.key}
                      name={s.label}
                      stackId="day"
                      fill={s.color}
                      shape={SEGMENTS[s.key]}
                      maxBarSize={28}
                      isAnimationActive={false}
                    />
                  ))}
                </BarChart>
              </ResponsiveContainer>
            </div>
            <ChartHoverPanel active={hoverState} placeholder="Hover over a day to see its numbers" />
            <details className="mt-3 text-xs">
              <summary className="cursor-pointer text-muted-foreground hover:text-foreground">Show as table</summary>
              <table className="mt-2 w-full text-left tabular-nums">
                <thead className="text-muted-foreground">
                  <tr>
                    <th className="py-1 font-medium">Day</th>
                    {SERIES.map((s) => (
                      <th key={s.key} className="py-1 text-right font-medium">
                        {s.label}
                      </th>
                    ))}
                    <th className="py-1 text-right font-medium">Approved of decided</th>
                  </tr>
                </thead>
                <tbody>
                  {activeDays.map((r) => (
                    <tr key={r.iso} className="border-t">
                      <td className="py-1">{longDate(r.iso)}</td>
                      <td className="py-1 text-right">{r.approved}</td>
                      <td className="py-1 text-right">{r.declined}</td>
                      <td className="py-1 text-right">{r.pending}</td>
                      <td className="py-1 text-right">{percent(r.approved, r.approved + r.declined)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </details>
          </>
        )}
      </CardContent>
    </Card>
  )
}
