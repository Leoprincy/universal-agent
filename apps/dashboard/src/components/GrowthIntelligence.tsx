/* eslint-disable @typescript-eslint/no-explicit-any */
import { useCallback, useEffect, useState } from 'react'
import { growthApi } from '../lib/api'

type Sched = { id: string; enabled: boolean; interval_hours: number; next_run_at?: string | null }
type RecItem = { recommendation: string; reason: string; priority: string }
type OppItem = { id: string; title: string; category: string; confidence?: number | null; status: string }
const card = 'bg-slate-800 rounded-lg p-4 border border-slate-700'
const btn = 'px-3 py-1.5 text-sm bg-slate-700 hover:bg-slate-600 rounded'

export default function GrowthIntelligence({ pid }: { pid: string }) {
  const [metrics, setMetrics] = useState<Record<string, unknown> | null>(null)
  const [opps, setOpps] = useState<Record<string, unknown>[]>([])
  const [recs, setRecs] = useState<Record<string, unknown>[]>([])
  const [sched, setSched] = useState<Record<string, unknown>[]>([])
  const [days, setDays] = useState(30)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')

  const load = useCallback(async () => {
    try {
      const [m, o, r, s] = await Promise.all([
        growthApi.metrics(pid, days), growthApi.opportunities(pid),
        growthApi.recommendations(pid), growthApi.getSchedule(pid)])
      setMetrics(m); setOpps(o.items || []); setRecs(r.items || [])
      setSched(s.items || []); setErr('')
    } catch (e: unknown) { setErr((e as Error)?.message || 'load failed') }
  }, [pid, days])
  useEffect(() => { load() }, [load])

  const optimize = async () => {
    setBusy(true)
    try { await growthApi.optimize(pid); await load() }
    catch (e: unknown) { setErr((e as Error)?.message || 'optimize failed') }
    setBusy(false)
  }
  const enableSchedule = async () => {
    setBusy(true)
    try { await growthApi.schedule(pid); await load() }
    catch (e: unknown) { setErr((e as Error)?.message || 'schedule failed') }
    setBusy(false)
  }

  return (
    <div className="space-y-4">
      <div className="flex items-center gap-3">
        <h2 className="text-lg font-semibold">Growth Intelligence</h2>
        <select value={days} onChange={e => setDays(+e.target.value)}
          className="bg-slate-800 border border-slate-600 rounded px-2 py-1 text-sm">
          <option value={7}>7d</option><option value={30}>30d</option>
          <option value={90}>90d</option>
        </select>
        <button className={btn} disabled={busy} onClick={optimize}>
          {busy ? 'running…' : 'run optimization'}</button>
        <button className={btn} disabled={busy} onClick={enableSchedule}>
          enable daily schedule</button>
      </div>
      {err && <div className="text-red-400 text-sm">{err}</div>}

      {metrics && (
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
          <div className={card}><div className="text-xs text-slate-400">Prospects</div>
            <div className="text-xl">{(metrics.prospects as any).total}</div></div>
          <div className={card}><div className="text-xs text-slate-400">Campaigns</div>
            <div className="text-xl">{(metrics.campaigns as any).total}</div></div>
          <div className={card}><div className="text-xs text-slate-400">Conversions</div>
            <div className="text-xl">{(metrics.conversions as any).total}
              <span className="text-xs text-slate-400">
                {' '}rate: {(metrics.conversions as any).rate === 'unknown' ? 'unknown' : (metrics.conversions as any).rate}</span></div></div>
          <div className={card}><div className="text-xs text-slate-400">Opportunities</div>
            <div className="text-xl">{opps.length}</div></div>
        </div>
      )}

      <div className="grid md:grid-cols-2 gap-4">
        <div className={card}>
          <h3 className="font-medium mb-2">Recommendations</h3>
          {recs.length === 0 && <div className="text-sm text-slate-400">none</div>}
          {recs.map((r, i) => (
            <div key={i} className="text-sm border-b border-slate-700 py-2 last:border-0">
              <div className="font-medium">{String((r as RecItem).recommendation)}</div>
              <div className="text-xs text-slate-400">{String((r as RecItem).reason)} · {String((r as RecItem).priority)}</div>
            </div>))}
        </div>
        <div className={card}>
          <h3 className="font-medium mb-2">Opportunities</h3>
          {opps.length === 0 && <div className="text-sm text-slate-400">none</div>}
          {opps.slice(0, 10).map((o) => (
            <div key={String((o as OppItem).id)} className="text-sm border-b border-slate-700 py-2 last:border-0">
              <div className="font-medium">{String((o as OppItem).title)}</div>
              <div className="text-xs text-slate-400">{String((o as OppItem).category)} · conf:{(o as OppItem).confidence ?? '—'} · {String((o as OppItem).status)}</div>
            </div>))}
        </div>
      </div>

      {sched.length > 0 && (
        <div className={card}>
          <h3 className="font-medium mb-2">Optimization schedule</h3>
          {sched.map((s: any) => (
            <div key={(s as Sched).id} className="text-sm">
              {(s as Sched).interval_hours}h interval · {(s as Sched).enabled ? 'enabled' : 'disabled'}
              {(s as Sched).next_run_at && ` · next: ${new Date((s as Sched).next_run_at as string).toLocaleString()}`}
            </div>))}
        </div>)}

      {(metrics?.data_coverage as any) && (
        <div className={card}>
          <h3 className="font-medium mb-2">Data coverage</h3>
          <div className="text-xs text-slate-400">
            campaigns:{String(((metrics as any).data_coverage as any).has_campaigns)} ·
            recipients:{String(((metrics as any).data_coverage as any).has_recipients)} ·
            conversions:{String(((metrics as any).data_coverage as any).has_conversions)} ·
            delivery evidence:{String(((metrics as any).data_coverage as any).has_delivery_evidence)}
          </div>
          <div className="text-xs text-slate-500 mt-1">{((metrics as any).recipients as any)?.note}</div>
        </div>)}
    </div>
  )
}
