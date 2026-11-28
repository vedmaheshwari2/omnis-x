import { Lock } from 'lucide-react'
import { useState } from 'react'
import { api } from '../lib/api'
import { useApp } from '../lib/store'
import { Button, Field } from './ui'

/** Shown wherever the server says an item belongs to a case the user is not assigned to. */
export function RestrictedPanel({ info }: { info: any }) {
  const { toast } = useApp()
  const [reason, setReason] = useState('')
  const [sent, setSent] = useState(false)
  const [busy, setBusy] = useState(false)
  const inv = info?.investigation_id
  return (
    <div className="panel p-6 border-amber/40 max-w-2xl">
      <div className="flex items-center gap-2 mb-2"><Lock size={18} className="text-amber" /><div className="font-semibold text-[15px]">Restricted — need-to-know</div></div>
      <p className="text-[13px]">{info?.message || 'This item belongs to a case you are not assigned to.'}</p>
      <p className="text-[12.5px] text-muted mt-1">A match exists, but its details are visible only to the assigned team. Requests are reviewed by that team's supervisor; approval gives time-limited, read-only access and is audited.</p>
      {inv && !sent && <div className="mt-4 space-y-2">
        <Field label="Why do you need access? (required)"><textarea className="input min-h-[70px]" value={reason} onChange={(e) => setReason(e.target.value)} placeholder={`e.g. The same domain appears in my case; I need to compare infrastructure with ${inv}.`} /></Field>
        <Button variant="primary" busy={busy} disabled={reason.trim().length < 15} onClick={async () => { setBusy(true); try { await api.post('/access-requests', { investigation_id: inv, reason }); setSent(true); toast('Access requested — the case supervisor has been notified', 'ok') } catch (e: any) { toast(e.message, 'error') } finally { setBusy(false) } }}>Request access to {inv}</Button>
      </div>}
      {sent && <p className="text-[13px] text-ok mt-3">Request sent. You'll be notified when the supervisor decides.</p>}
    </div>
  )
}
