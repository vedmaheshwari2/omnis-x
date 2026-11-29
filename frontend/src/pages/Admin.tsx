import { useEffect, useState } from 'react'
import { Badge, Button, ErrorState, Field, Loading, Modal, PageHeader, Panel, Select, StatusBadge, Tabs } from '../components/ui'
import { api } from '../lib/api'
import { when } from '../lib/format'
import { useApi } from '../lib/hooks'
import { useApp } from '../lib/store'

export default function Admin() {
  const { can, status } = useApp()
  const tabs = [
    ...(can('admin') ? [{ id: 'users', label: 'Users & approvals' }, { id: 'orgs', label: 'Teams & organisations' }] : []),
    ...(can('admin', 'supervisor') ? [{ id: 'access', label: 'Access requests' }] : []),
    ...(can('admin', 'auditor') ? [{ id: 'audit', label: 'Audit log' }] : []),
  ]
  const [tab, setTab] = useState(new URLSearchParams(location.search).get('tab') || tabs[0]?.id)
  const storageAlert = status?.ephemeral_db && !status?.cloud_memory?.enabled
  return (
    <>
      <PageHeader title="Admin console" purpose="Account approvals, roles, teams, need-to-know access decisions and the security audit log. Every action here is audited." />
      {storageAlert && (
        <div className="mb-4 rounded-lg border border-amber/40 bg-amber/10 px-4 py-3 text-[12.5px] text-ink">
          <strong>Database persistence needed:</strong> {status?.cloud_memory?.suspended ? 'Vercel Blob store quota is exceeded/suspended' : 'No persistent database is connected'}. Connect a free <strong>Neon Postgres</strong> database in Vercel Project → Storage (setting <code className="mono">DATABASE_URL</code>) so new accounts, approvals, and uploads persist across server restarts.
        </div>
      )}
      <Tabs value={tab} onChange={setTab} tabs={tabs} />
      {tab === 'users' && <Users />}
      {tab === 'orgs' && <Orgs />}
      {tab === 'access' && <AccessRequests />}
      {tab === 'audit' && <Audit />}
    </>
  )
}

function Users() {
  const { data, error, loading, reload } = useApi<any[]>('/admin/users')
  const { data: orgs } = useApi<any[]>('/orgs')
  const { toast, refreshMe } = useApp()
  const [users, setUsers] = useState<any[]>([])
  const [busyId, setBusyId] = useState<string | null>(null)
  const [nu, setNu] = useState<any>(null)
  const [rejecting, setRejecting] = useState<{ id: string; email: string; name: string } | null>(null)
  const [rejectReason, setRejectReason] = useState('')
  const [filter, setFilter] = useState<'all' | 'pending' | 'active' | 'rejected' | 'suspended'>('all')
  useEffect(() => { if (data) setUsers(data) }, [data])

  const multiOrg = (orgs || []).length > 1
  const teams = (orgs || []).flatMap((o) => o.teams.map((t: any) => ({ value: t.id, label: multiOrg ? `${t.name} · ${o.name}` : t.name })))

  const act = async (uid: string | null, fn: () => Promise<any>, msg: string, optimistic?: (prev: any[]) => any[]) => {
    setBusyId(uid || 'new')
    try {
      const r = await fn()
      if (optimistic) setUsers(optimistic)
      toast(typeof msg === 'string' ? msg : 'Updated', 'ok')
      reload()
      refreshMe()
      return r
    } catch (e: any) {
      toast(e.message, 'error')
    } finally {
      setBusyId(null)
    }
  }

  if (loading && !data) return <Loading rows={5} />
  if (error) return <ErrorState error={error} retry={reload} />

  const pendingList = users.filter((u) => u.status === 'pending')
  const counts = {
    all: users.length,
    pending: pendingList.length,
    active: users.filter((u) => u.status === 'active').length,
    rejected: users.filter((u) => u.status === 'rejected').length,
    suspended: users.filter((u) => u.status === 'suspended').length,
  }
  const rows = filter === 'all' ? users : users.filter((u) => u.status === filter)

  return (
    <div className="space-y-4">
      {pendingList.length > 0 && (
        <Panel title={`Pending investigator requests (${pendingList.length})`} subtitle="Verify identity with the applicant's organisation before approving." tone="warn">
          <div className="grid md:grid-cols-2 gap-3">
            {pendingList.map((u) => (
              <div key={u.id} className="panel-raised p-3.5 flex flex-col gap-2.5 border border-amber/30 rounded">
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <div className="font-medium text-[13.5px]">{u.display_name}</div>
                    <div className="mono text-[11.5px] text-faint">{u.email}</div>
                  </div>
                  <Badge tone="amber">{u.role}</Badge>
                </div>
                {u.requested_note && <div className="text-[12px] text-muted bg-surface/60 border border-line/60 rounded px-2.5 py-1.5">{u.requested_note}</div>}
                <div className="grid grid-cols-2 gap-2">
                  <Select value={u.role} disabled={busyId === u.id} onChange={(v) => act(u.id, () => api.patch(`/admin/users/${u.id}`, { role: v }), 'Role updated', (prev) => prev.map((x) => (x.id === u.id ? { ...x, role: v } : x)))} options={['analyst', 'investigator', 'supervisor', 'auditor'].map((r) => ({ value: r, label: r }))} />
                  <Select value={u.team_id || ''} disabled={busyId === u.id} onChange={(v) => act(u.id, () => api.patch(`/admin/users/${u.id}`, v ? { team_id: v } : { clear_team: true }), 'Team updated', (prev) => prev.map((x) => (x.id === u.id ? { ...x, team_id: v || null } : x)))} options={[{ value: '', label: '— assign team —' }, ...teams]} />
                </div>
                <div className="flex items-center justify-end gap-2 pt-1">
                  <Button size="sm" variant="danger" busy={busyId === u.id} onClick={() => { setRejecting({ id: u.id, email: u.email, name: u.display_name }); setRejectReason('') }}>Reject</Button>
                  <Button size="sm" variant="primary" busy={busyId === u.id} onClick={() => act(u.id, () => api.patch(`/admin/users/${u.id}`, { status: 'active' }), `Approved ${u.display_name}`, (prev) => prev.map((x) => (x.id === u.id ? { ...x, status: 'active' } : x)))}>Approve</Button>
                </div>
              </div>
            ))}
          </div>
        </Panel>
      )}

      <Panel title="All users" subtitle="Administrator accounts are protected as the highest role and cannot be edited or suspended." actions={<div className="flex flex-wrap items-center gap-1.5">
        {(['all', 'pending', 'active', 'rejected', 'suspended'] as const).map((st) => (
          <Button key={st} size="sm" variant={filter === st ? 'primary' : 'ghost'} onClick={() => setFilter(st)}>
            {st} ({counts[st]})
          </Button>
        ))}
        <Button size="sm" variant="primary" onClick={() => setNu({ email: '', display_name: '', role: 'investigator', team_id: teams[0]?.value || '' })}>Create user</Button>
      </div>} bodyClass="p-0">
        <div className="overflow-x-auto"><table className="w-full text-[12px]"><thead><tr className="border-b border-line">{['User', 'Role', 'Team', 'Status', '2FA', 'Last sign-in', 'Actions'].map((h) => <th key={h} className={`label text-left px-2.5 py-2 whitespace-nowrap${h === 'Last sign-in' ? ' hidden 2xl:table-cell' : ''}`}>{h}</th>)}</tr></thead>
          <tbody>{rows.map((u) => {
            const isProtected = !!u.protected || u.role === 'admin'
            const statusTone = u.status === 'active' ? 'green' : u.status === 'pending' ? 'amber' : 'red'
            return (
            <tr key={u.id} className="border-b border-line/50 align-middle">
              <td className="px-2.5 py-2 max-w-[200px]"><div className="truncate font-medium">{u.display_name} {u.is_demo && <Badge tone="amber">demo</Badge>} {isProtected && <Badge tone="cyan">highest</Badge>}</div><div className="mono text-faint text-[11px] truncate">{u.email}</div>{u.requested_note && <div className="text-2xs text-muted mt-0.5 truncate" title={u.requested_note}>{u.requested_note}</div>}</td>
              <td className="px-2.5 py-2">{isProtected ? <Badge tone="cyan">admin</Badge> : <Select className="w-28" value={u.role} disabled={busyId === u.id} onChange={(v) => act(u.id, () => api.patch(`/admin/users/${u.id}`, { role: v }), 'Role updated', (prev) => prev.map((x) => (x.id === u.id ? { ...x, role: v } : x)))} options={['citizen', 'analyst', 'investigator', 'supervisor', 'auditor'].map((r) => ({ value: r, label: r }))} />}</td>
              <td className="px-2.5 py-2">{u.role !== 'citizen' && !isProtected && <Select className="w-44" value={u.team_id || ''} disabled={busyId === u.id} onChange={(v) => act(u.id, () => api.patch(`/admin/users/${u.id}`, v ? { team_id: v } : { clear_team: true }), 'Team updated', (prev) => prev.map((x) => (x.id === u.id ? { ...x, team_id: v || null } : x)))} options={[{ value: '', label: '— none —' }, ...teams]} />}</td>
              <td className="px-2.5 py-2 whitespace-nowrap"><Badge tone={statusTone}>{u.status}{u.locked ? ' · locked' : ''}</Badge></td>
              <td className="px-2.5 py-2 whitespace-nowrap">{u.role === 'citizen' ? '—' : u.mfa_enabled ? <Badge tone="green">on</Badge> : <Badge tone={u.is_demo ? 'gray' : 'amber'}>{u.is_demo ? 'demo-exempt' : 'not set'}</Badge>}</td>
              <td className="px-2.5 py-2 mono text-faint whitespace-nowrap hidden 2xl:table-cell">{when(u.last_login)}</td>
              <td className="px-2.5 py-2 whitespace-nowrap">{isProtected ? <span className="text-2xs text-faint">Protected</span> : <div className="flex flex-wrap items-center gap-1.5">
                {u.status !== 'active' && <Button size="sm" variant="primary" busy={busyId === u.id} onClick={() => act(u.id, () => api.patch(`/admin/users/${u.id}`, { status: 'active' }), 'Approved', (prev) => prev.map((x) => (x.id === u.id ? { ...x, status: 'active' } : x)))}>Approve</Button>}
                {u.status === 'pending' && <Button size="sm" variant="danger" busy={busyId === u.id} onClick={() => { setRejecting({ id: u.id, email: u.email, name: u.display_name }); setRejectReason('') }}>Reject</Button>}
                {u.status === 'active' && <Button size="sm" variant="danger" busy={busyId === u.id} onClick={() => act(u.id, () => api.patch(`/admin/users/${u.id}`, { status: 'suspended' }), 'Suspended — sessions revoked', (prev) => prev.map((x) => (x.id === u.id ? { ...x, status: 'suspended' } : x)))}>Suspend</Button>}
                {u.status !== 'active' && <Button size="sm" variant="ghost" busy={busyId === u.id} onClick={() => act(u.id, () => api.del(`/admin/users/${u.id}`), 'User removed', (prev) => prev.filter((x) => x.id !== u.id))}>Delete</Button>}
                {u.role !== 'citizen' && u.status === 'active' && <Button size="sm" busy={busyId === u.id} onClick={() => act(u.id, () => api.post(`/admin/users/${u.id}/reset-mfa`), '2FA reset — user re-enrols at next sign-in')}>Reset 2FA</Button>}
                {u.status === 'active' && <Button size="sm" variant="ghost" busy={busyId === u.id} onClick={() => act(u.id, () => api.post(`/admin/users/${u.id}/reset-password`), `Reset code sent to ${u.email}`)}>Reset password</Button>}
              </div>}</td>
            </tr>
          )})}</tbody></table></div>
        <Modal open={!!rejecting} onClose={() => setRejecting(null)} title="Reject investigator request">
          {rejecting && <div className="space-y-3">
            <p className="text-[13px] text-muted">Reject access request for <strong>{rejecting.name}</strong> ({rejecting.email})?</p>
            <Field label="Reason (optional)"><input className="input" placeholder="e.g. Could not verify organisation ID" value={rejectReason} onChange={(e) => setRejectReason(e.target.value)} /></Field>
            <div className="flex justify-end gap-2">
              <Button variant="ghost" onClick={() => setRejecting(null)}>Cancel</Button>
              <Button variant="danger" onClick={async () => { const target = rejecting; setRejecting(null); await act(target.id, () => api.patch(`/admin/users/${target.id}`, { status: 'rejected', ...(rejectReason.trim() ? { reason: rejectReason.trim() } : {}) }), 'Request rejected', (prev) => prev.map((x) => (x.id === target.id ? { ...x, status: 'rejected' } : x))) }}>Reject request</Button>
            </div>
          </div>}
        </Modal>
        <Modal open={!!nu} onClose={() => setNu(null)} title="Create user">
          {nu && <div className="space-y-3">
            <Field label="Name"><input className="input" value={nu.display_name} onChange={(e) => setNu({ ...nu, display_name: e.target.value })} /></Field>
            <Field label="Email"><input className="input" value={nu.email} onChange={(e) => setNu({ ...nu, email: e.target.value })} /></Field>
            <div className="grid grid-cols-2 gap-3"><Field label="Role"><Select value={nu.role} onChange={(v) => setNu({ ...nu, role: v })} options={['analyst', 'investigator', 'supervisor', 'auditor'].map((r) => ({ value: r, label: r }))} /></Field>
              <Field label="Team"><Select value={nu.team_id} onChange={(v) => setNu({ ...nu, team_id: v })} options={[{ value: '', label: '— none —' }, ...teams]} /></Field></div>
            <Button variant="primary" busy={busyId === 'new'} onClick={async () => { const r = await act('new', () => api.post('/admin/users', { ...nu, team_id: nu.team_id || null }), 'User created'); if (r) setNu(null) }}>Create</Button>
          </div>}
        </Modal>
      </Panel>
    </div>
  )
}

function Orgs() {
  const { data, reload } = useApi<any[]>('/orgs')
  const { toast } = useApp()
  const [org, setOrg] = useState('')
  const [team, setTeam] = useState({ name: '', org_id: '' })
  return (
    <div className="grid lg:grid-cols-2 gap-4">
      <Panel title="Organisations & teams">
        {(data || []).map((o) => <div key={o.id} className="panel-raised p-3 mb-2"><div className="font-medium">{o.name} <span className="mono text-faint text-[11px]">{o.id}</span></div><div className="flex flex-wrap gap-1 mt-1">{o.teams.map((t: any) => <Badge key={t.id}>{t.name}</Badge>)}</div></div>)}
      </Panel>
      <Panel title="Add">
        <Field label="New organisation"><div className="flex gap-2"><input className="input" value={org} onChange={(e) => setOrg(e.target.value)} /><Button onClick={async () => { try { await api.post('/admin/orgs', { name: org }); setOrg(''); reload(); toast('Organisation created', 'ok') } catch (e: any) { toast(e.message, 'error') } }}>Add</Button></div></Field>
        <div className="mt-4 space-y-2"><Field label="New team"><input className="input" value={team.name} onChange={(e) => setTeam({ ...team, name: e.target.value })} /></Field>
          <Select value={team.org_id} onChange={(v) => setTeam({ ...team, org_id: v })} options={[{ value: '', label: 'Choose organisation' }, ...(data || []).map((o) => ({ value: o.id, label: o.name }))]} />
          <Button onClick={async () => { try { await api.post('/admin/teams', team); setTeam({ name: '', org_id: '' }); reload(); toast('Team created', 'ok') } catch (e: any) { toast(e.message, 'error') } }}>Add team</Button></div>
      </Panel>
    </div>
  )
}

export function AccessRequests() {
  const { data, reload } = useApi<any>('/access-requests')
  const { toast, bump } = useApp()
  const decide = async (id: string, decision: string) => { try { await api.post(`/access-requests/${id}/decide`, { decision, note: decision === 'approve' ? 'Approved for 72 hours' : 'Not justified' }); toast(`Request ${decision}d`, 'ok'); reload(); bump() } catch (e: any) { toast(e.message, 'error') } }
  const row = (r: any, decidable: boolean) => (
    <div key={r.id} className="panel-raised p-3 mb-2">
      <div className="flex flex-wrap items-center gap-2"><span className="mono text-cyan">{r.id}</span><span className="text-[13px]">{r.requester}</span><span className="text-faint">→</span><span className="mono">{r.investigation_id}</span>{r.team && <Badge>{r.team}</Badge>}<StatusBadge status={r.status === 'approved' ? 'resolved' : r.status === 'pending' ? 'open' : 'rejected'} /><span className="text-2xs">{r.status}</span></div>
      <p className="text-[12.5px] mt-1">“{r.reason}”</p>
      <div className="text-2xs text-faint mt-1">{when(r.created_at)}{r.decided_by && ` · decided by ${r.decided_by}`}{r.expires_at && ` · access until ${when(r.expires_at)}`}</div>
      {decidable && r.status === 'pending' && <div className="flex gap-2 mt-2"><Button size="sm" variant="primary" onClick={() => decide(r.id, 'approve')}>Approve (72 h, read-only)</Button><Button size="sm" variant="danger" onClick={() => decide(r.id, 'deny')}>Deny</Button></div>}
    </div>
  )
  return (
    <div className="grid lg:grid-cols-2 gap-4">
      <Panel title="Requests to decide" subtitle="Cross-case access is need-to-know: grant only with a written justification.">{data?.to_decide?.length ? data.to_decide.map((r: any) => row(r, true)) : <p className="text-muted text-[12.5px]">Nothing to decide.</p>}</Panel>
      <Panel title="My requests">{data?.mine?.length ? data.mine.map((r: any) => row(r, false)) : <p className="text-muted text-[12.5px]">You have not requested access to other cases.</p>}</Panel>
    </div>
  )
}

function Audit() {
  const [f, setF] = useState({ action: '', actor: '' })
  const { data, loading } = useApi<any[]>(`/admin/audit?action=${encodeURIComponent(f.action)}&actor=${encodeURIComponent(f.actor)}`, [f.action, f.actor])
  return (
    <Panel title="Audit log" actions={<><input className="input py-1.5 w-44" placeholder="Action…" value={f.action} onChange={(e) => setF({ ...f, action: e.target.value })} /><input className="input py-1.5 w-40" placeholder="Actor…" value={f.actor} onChange={(e) => setF({ ...f, actor: e.target.value })} /></>} bodyClass="p-0">
      {loading && !data ? <div className="p-4"><Loading /></div> : <table className="w-full text-[12px]"><thead><tr className="border-b border-line">{['Time (UTC)', 'Actor', 'Action', 'Target', 'IP', 'Details'].map((h) => <th key={h} className="label text-left px-3 py-2">{h}</th>)}</tr></thead>
        <tbody>{(data || []).map((a) => <tr key={a.id} className="border-b border-line/50"><td className="px-3 py-1.5 mono">{when(a.at)}</td><td className="px-3 py-1.5">{a.actor}</td><td className="px-3 py-1.5"><Badge tone={a.action.includes('fail') || a.action.includes('lock') || a.action.includes('mismatch') ? 'red' : 'gray'}>{a.action}</Badge></td>
          <td className="px-3 py-1.5 mono">{a.target}</td><td className="px-3 py-1.5 mono text-faint">{a.ip}</td><td className="px-3 py-1.5 text-muted max-w-[380px] truncate">{JSON.stringify(a.details)}</td></tr>)}</tbody></table>}
    </Panel>
  )
}
