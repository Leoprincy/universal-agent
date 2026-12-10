/* eslint-disable @typescript-eslint/no-explicit-any */
import { useCallback, useEffect, useState } from 'react'
import { loopsApi, killswitchApi } from '../lib/api'

const card = 'bg-slate-800 rounded-lg p-4 border border-slate-700'
const btn = 'px-3 py-1.5 text-sm bg-slate-700 hover:bg-slate-600 rounded'

export default function GrowthLoops({ pid }: { pid: string }) {
  const [loops, setLoops] = useState<any[]>([])
  const [cycles, setCycles] = useState<Record<string, any[]>>({})
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [ks, setKs] = useState<{global_env_disabled:boolean;project_disabled:boolean}|null>(null)
  const [showCreate, setShowCreate] = useState(false)
  const [form, setForm] = useState({ name: '', objective: '', mode: 'observe_only' })

  const load = useCallback(async () => {
    try {
      const r = await loopsApi.list(pid)
      setLoops(r.items || []); setErr('')
      const cs: Record<string, any[]> = {}
      for (const l of r.items || []) {
        const lid = String(l.id)
        const c = await loopsApi.cycles(pid, lid)
        cs[lid] = c.items || []
      }
      setCycles(cs)
      killswitchApi.get(pid).then(setKs).catch(()=>setKs(null))
    } catch (e: unknown) { setErr((e as Error)?.message || 'load failed') }
  }, [pid])
  useEffect(() => { load() }, [load])

  const create = async () => {
    setBusy(true)
    try { await loopsApi.create(pid, form); setShowCreate(false); await load() }
    catch (e: unknown) { setErr((e as Error)?.message || 'create failed') }
    setBusy(false)
  }
  const transition = async (id: string, to: string) => {
    setBusy(true)
    try { await loopsApi.transition(pid, id, to); await load() }
    catch (e: unknown) { setErr((e as Error)?.message || 'transition failed') }
    setBusy(false)
  }
  const runCycle = async (id: string) => {
    setBusy(true)
    try { await loopsApi.runCycle(pid, id); await load() }
    catch (e: unknown) { setErr((e as Error)?.message || 'cycle failed') }
    setBusy(false)
  }

  return (
    <div className="space-y-4">
      <div className="flex items-center gap-3">
        <h2 className="text-lg font-semibold">Growth Loops</h2>
        <button className={btn} onClick={() => setShowCreate(!showCreate)}>new loop</button>
        {ks && <button className={btn + (ks.project_disabled ? ' bg-red-700' : '')}
          onClick={async () => { await killswitchApi.set(pid, !ks.project_disabled); load() }}>
          {ks.project_disabled ? 'resume growth' : 'suspend growth'}</button>}
        {ks?.global_env_disabled && <span className="text-xs text-red-400">env kill-switch active</span>}
      </div>
      {err && <div className="text-red-400 text-sm">{err}</div>}
      {showCreate && (
        <div className={card + ' flex gap-2 items-end flex-wrap'}>
          <input placeholder="name" value={form.name}
            onChange={e => setForm({ ...form, name: e.target.value })}
            className="bg-slate-900 border border-slate-600 rounded px-2 py-1 text-sm" />
          <input placeholder="objective" value={form.objective}
            onChange={e => setForm({ ...form, objective: e.target.value })}
            className="bg-slate-900 border border-slate-600 rounded px-2 py-1 text-sm flex-1" />
          <select value={form.mode}
            onChange={e => setForm({ ...form, mode: e.target.value })}
            className="bg-slate-900 border border-slate-600 rounded px-2 py-1 text-sm">
            <option value="observe_only">observe only</option>
            <option value="assisted">assisted</option>
            <option value="bounded_autonomous">bounded</option>
            <option value="approval_required">approval required</option>
          </select>
          <button className={btn} disabled={busy || !form.name || !form.objective}
            onClick={create}>create</button>
        </div>)}
      {loops.length === 0 && <div className={card + ' text-sm text-slate-400'}>No growth loops yet.</div>}
      {loops.map(l => (
        <div key={l.id} className={card}>
          <div className="flex items-center justify-between">
            <div>
              <div className="font-medium">{l.name}</div>
              <div className="text-xs text-slate-400">{l.objective} · {l.mode} · {l.status} · cycles:{l.cycles_run}{l.max_cycles ? `/${l.max_cycles}` : ''}</div>
              {l.next_cycle_at && <div className="text-xs text-slate-500">next: {new Date(l.next_cycle_at).toLocaleString()}</div>}
            </div>
            <div className="flex gap-2">
              {l.status === 'draft' && <button className={btn} onClick={() => transition(l.id, 'ready')}>ready</button>}
              {l.status === 'ready' && <button className={btn} onClick={() => transition(l.id, 'active')}>activate</button>}
              {l.status === 'active' && <>
                <button className={btn} onClick={() => runCycle(l.id)}>run cycle</button>
                <button className={btn} onClick={() => transition(l.id, 'paused')}>pause</button>
                <button className={btn} onClick={() => transition(l.id, 'stopped')}>stop</button>
              </>}
              {l.status === 'paused' && <>
                <button className={btn} onClick={() => transition(l.id, 'active')}>resume</button>
                <button className={btn} onClick={() => transition(l.id, 'stopped')}>stop</button>
              </>}
            </div>
          </div>
          {(cycles[l.id] || []).slice(0, 5).map((c: any) => (
            <div key={c.id} className="mt-2 text-xs border-t border-slate-700 pt-2">
              <span className="text-slate-400">cycle {c.cycle_number} · {c.status}</span>
              {c.decision && <span className="ml-2">decision: {c.decision.action} ({c.decision.mode})</span>}
              {c.error && <span className="ml-2 text-red-400">{c.error}</span>}
            </div>))}
        </div>))}
    </div>
  )
}
