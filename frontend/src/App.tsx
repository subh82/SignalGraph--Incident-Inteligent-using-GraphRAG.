import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  Activity, ArrowDownRight, ArrowUpRight, Bot, Check, ChevronDown, Clock3,
  Command, GitBranch, Globe2, Layers3, LifeBuoy, Radio, Search, Send,
  ShieldCheck, Siren, Sparkles, UserRound, X, Zap,
} from 'lucide-react'
import {
  Background, Controls, ReactFlow, type Edge, type Node, type NodeProps,
} from '@xyflow/react'
import '@xyflow/react/dist/style.css'
import { api, type CopilotResponse, type GraphEdge, type Incident, type ServiceNode, type TimelineEvent, websocketUrl } from './api'

type DashboardData = {
  metrics: {
    active_incidents: number
    severity_breakdown: Record<string, number>
    mtta_minutes: number
    mttr_minutes: number
    oncall_interruptions_week: number
    oncall_ack_rate: number
    reliability_streak_days: number
    auto_resolved_percent: number
  }
  roster: { members: Array<{ role: string; handle: string; name: string; status: string }>; handoff_at: string }
  incidents: { triggered: Incident[]; acknowledged: Incident[]; watch: Incident[] }
  topology: { nodes: ServiceNode[]; edges: GraphEdge[]; summary: { total: number; healthy: number; degraded: number } }
  insight: { incident_id: string; title: string; finding: string; confidence: number; blast_radius: string[]; similar_incident_id: string; recommended_action: { action_type: 'ROLLBACK'; target_service: string; target_build: number } }
}

function countdown(value: string, now: Date) {
  const remaining = Math.max(0, new Date(value).getTime() - now.getTime())
  const totalMinutes = Math.ceil(remaining / 60000)
  const hours = Math.floor(totalMinutes / 60)
  const minutes = totalMinutes % 60
  return `${hours}H ${String(minutes).padStart(2, '0')}M`
}

const columns = [
  { id: 'triggered', label: 'TRIGGERED', color: 'red' },
  { id: 'acknowledged', label: 'ACKNOWLEDGED', color: 'amber' },
  { id: 'watch', label: 'WATCH', color: 'blue' },
] as const

function ServiceCard({ data }: NodeProps<Node<{ service: ServiceNode; highlighted: boolean; dimmed: boolean }>>) {
  const { service, highlighted, dimmed } = data
  const database = service.kind === 'Database'
  return (
    <div className={`graph-node ${database ? 'database-node' : ''} ${service.status === 'degraded' ? 'node-degraded' : ''} ${highlighted ? 'node-highlighted' : ''} ${dimmed ? 'node-dimmed' : ''}`}>
      <span className={`node-pulse ${service.status === 'degraded' ? 'pulse-amber' : ''}`} />
      <div className="node-name">{service.name}</div>
      <div className="node-meta">{database ? service.type : `${service.rps} rpm · p99 ${service.latency_p99}ms`}</div>
      <div className={`node-status ${service.status === 'degraded' ? 'text-amber-400' : ''}`}>{service.status || 'healthy'}</div>
    </div>
  )
}

const nodeTypes = { service: ServiceCard }

function timeAgo(value: string) {
  const minutes = Math.max(1, Math.floor((Date.now() - new Date(value).getTime()) / 60000))
  return minutes < 60 ? `${minutes}m ago` : `${Math.floor(minutes / 60)}h ago`
}

function App() {
  const [data, setData] = useState<DashboardData | null>(null)
  const [loadError, setLoadError] = useState('')
  const [loading, setLoading] = useState(true)
  const [serviceFilter, setServiceFilter] = useState('all')
  const [severityFilter, setSeverityFilter] = useState('all')
  const [teamFilter, setTeamFilter] = useState('all')
  const [windowFilter, setWindowFilter] = useState('24h')
  const [now, setNow] = useState(new Date())
  const [drawerOpen, setDrawerOpen] = useState(false)
  const [activeIncident, setActiveIncident] = useState('INC-2291')
  const [query, setQuery] = useState('')
  const [answer, setAnswer] = useState<CopilotResponse | null>(null)
  const [copilotBusy, setCopilotBusy] = useState(false)
  const [action, setAction] = useState<{ id: string; status: string; action_type: string; target_service: string; target_build: number | null } | null>(null)
  const [actionBusy, setActionBusy] = useState(false)
  const [actionMessage, setActionMessage] = useState('')
  const [timeline, setTimeline] = useState<TimelineEvent[]>([])
  const [timelineStatus, setTimelineStatus] = useState<'connecting' | 'live' | 'offline'>('connecting')
  const [hoveredNode, setHoveredNode] = useState<string | null>(null)

  const refresh = useCallback(async () => {
    setLoading(true)
    setLoadError('')
    try {
      const [metrics, roster, incidents, topology, insight] = await Promise.all([
        api<DashboardData['metrics']>(`/dashboard/metrics?window=${encodeURIComponent(windowFilter)}&service=${encodeURIComponent(serviceFilter)}&team=${encodeURIComponent(teamFilter)}`),
        api<DashboardData['roster']>('/oncall/roster'),
        api<DashboardData['incidents']>('/incidents'),
        api<DashboardData['topology']>('/graph/topology'),
        api<DashboardData['insight']>('/copilot/active-insight'),
      ])
      setData({ metrics, roster, incidents, topology, insight })
    } catch (error) {
      setLoadError(error instanceof Error ? error.message : 'Unable to load incident data.')
    } finally {
      setLoading(false)
    }
  }, [windowFilter, serviceFilter, teamFilter])

  useEffect(() => { void refresh() }, [refresh])
  useEffect(() => {
    const timer = window.setInterval(() => setNow(new Date()), 1000)
    return () => window.clearInterval(timer)
  }, [])
  useEffect(() => {
    if (!drawerOpen || !activeIncident) return
    const socket = new WebSocket(websocketUrl(`/ws/timeline/${activeIncident}`))
    socket.onopen = () => setTimelineStatus('live')
    socket.onmessage = (event) => {
      try {
        const next = JSON.parse(event.data) as TimelineEvent
        if (next.id) setTimeline((current) => current.some((item) => item.id === next.id) ? current : [...current, next])
      } catch {
        setTimelineStatus('offline')
      }
    }
    socket.onerror = () => setTimelineStatus('offline')
    socket.onclose = () => setTimelineStatus('offline')
    return () => socket.close()
  }, [drawerOpen, activeIncident])

  const allIncidents = useMemo(() => data ? [
    ...data.incidents.triggered, ...data.incidents.acknowledged, ...data.incidents.watch,
  ] : [], [data])
  const visibleIncidents = allIncidents.filter((incident) =>
    (serviceFilter === 'all' || incident.service === serviceFilter)
    && (severityFilter === 'all' || incident.severity === severityFilter),
  ).filter((incident) =>
    teamFilter === 'all'
    || data?.topology.nodes.find((node) => node.id === incident.service)?.team?.toLowerCase() === teamFilter.toLowerCase(),
  )
  const impactedNodes = useMemo(() => {
    if (!data || !hoveredNode) return new Set<string>()
    const visited = new Set<string>()
    const pending = [hoveredNode]
    while (pending.length) {
      const current = pending.pop()!
      if (visited.has(current)) continue
      visited.add(current)
      data.topology.edges.filter((edge) => edge.type === 'CALLS' && edge.source === current).forEach((edge) => pending.push(edge.target))
    }
    return visited
  }, [data, hoveredNode])

  const graphNodes: Node[] = data ? data.topology.nodes.map((service) => ({
    id: service.id,
    type: 'service',
    position: service.position,
    data: {
      service,
      highlighted: hoveredNode ? impactedNodes.has(service.id) : false,
      dimmed: Boolean(hoveredNode && !impactedNodes.has(service.id)),
    },
  })) : []
  const graphEdges: Edge[] = data ? data.topology.edges.map((edge) => ({
    id: edge.id,
    source: edge.source,
    target: edge.target,
    label: edge.type === 'DEPENDS_ON' ? 'uses' : undefined,
    animated: edge.type === 'CALLS' && (edge.source === hoveredNode || impactedNodes.has(edge.source)),
    style: {
      stroke: hoveredNode && (impactedNodes.has(edge.source) && impactedNodes.has(edge.target)) ? '#8b7cff' : '#2a3545',
      strokeWidth: hoveredNode && impactedNodes.has(edge.source) && impactedNodes.has(edge.target) ? 1.8 : 1,
    },
    labelStyle: { fill: '#758197', fontSize: 9 },
  })) : []

  const openCopilot = (incidentId = 'INC-2291', prompt = '') => {
    setActiveIncident(incidentId)
    setQuery(prompt)
    setAnswer(null)
    setAction(null)
    setActionMessage('')
    setTimeline([])
    setDrawerOpen(true)
  }

  const submitQuery = async (event: React.FormEvent) => {
    event.preventDefault()
    if (query.trim().length < 2) return
    setCopilotBusy(true)
    setActionMessage('')
    try {
      const response = await api<CopilotResponse>('/copilot/query', {
        method: 'POST',
        body: JSON.stringify({ query: query.trim(), language: 'auto', incident_id: activeIncident }),
      })
      setAnswer(response)
    } catch (error) {
      setActionMessage(error instanceof Error ? error.message : 'Copilot request failed.')
    } finally {
      setCopilotBusy(false)
    }
  }

  const proposeAction = async (actionType: 'ROLLBACK' | 'RESTART_CACHE', targetService: string) => {
    setActionBusy(true)
    setActionMessage('')
    try {
      const proposed = await api<typeof action>('/remediation/propose', {
        method: 'POST',
        body: JSON.stringify({ incident_id: activeIncident, action_type: actionType, target_service: targetService }),
      })
      setAction(proposed)
      setActionMessage('Pending incident commander approval.')
    } catch (error) {
      setActionMessage(error instanceof Error ? error.message : 'Unable to propose remediation.')
    } finally {
      setActionBusy(false)
    }
  }

  const decideAction = async (approved: boolean) => {
    if (!action) return
    setActionBusy(true)
    setActionMessage('')
    try {
      const updated = await api<typeof action>(`/remediation/${action.id}/${approved ? 'approve' : 'reject'}`, {
        method: 'POST',
        body: JSON.stringify(approved
          ? { approved_by: '@priya', comment: 'Approved from the incident war room.' }
          : { rejected_by: '@priya', comment: 'Rejected from the incident war room.' }),
      })
      setAction(updated)
      setActionMessage(approved ? 'Approved. Simulation completed; no production system was changed.' : 'Remediation proposal rejected.')
    } catch (error) {
      setActionMessage(error instanceof Error ? error.message : 'Unable to update remediation.')
    } finally {
      setActionBusy(false)
    }
  }

  const acknowledge = async (incident: Incident) => {
    try {
      await api(`/incidents/${incident.id}/ack`, { method: 'POST', body: JSON.stringify({ engineer_id: '@priya' }) })
      await refresh()
    } catch (error) {
      setLoadError(error instanceof Error ? error.message : 'Could not acknowledge incident.')
    }
  }

  const filteredColumn = (column: typeof columns[number]) =>
    visibleIncidents.filter((incident) => incident.status.toLowerCase() === column.id)

  return (
    <div className="min-h-screen bg-canvas text-slate-100">
      <header className="topbar">
        <div className="brand">
          <div className="brand-mark"><Command size={17} /></div>
          <div><div className="brand-title">Subham</div><div className="brand-caption">INCIDENT INTELLIGENCE DASHBOARD</div></div>
        </div>
        <div className="topbar-right">
          <span className="system-pill"><span className="status-dot" /> SYSTEMS OPERATIONAL</span>
          <span className="utc-clock"><Clock3 size={13} /> {now.toLocaleTimeString('en-GB', { timeZone: 'UTC', hour12: false })} UTC</span>
          <span className="live-badge"><span className="live-dot" /> LIVE</span>
          <button className="avatar-button" aria-label="Open on-call assistant" onClick={() => openCopilot()}><UserRound size={16} /></button>
        </div>
      </header>

      <main className="main-shell">
        <div className="page-heading">
          <div><div className="eyebrow">SUBHAM / INCIDENT COMMAND CENTER</div><h1>Good evening, <span>Subham</span></h1><p>Here’s what’s happening across your services right now.</p></div>
          <button className="outline-button" onClick={() => void refresh()}><Activity size={15} /> Refresh telemetry <span className="refresh-time">live</span></button>
        </div>

        <section className="filter-strip" aria-label="Incident filters">
          <div className="filter-label"><Layers3 size={14} /> FILTERS</div>
          <label className="select-wrap"><span>Service</span><select value={serviceFilter} onChange={(event) => setServiceFilter(event.target.value)}><option value="all">All services</option>{['checkout', 'payments', 'search-svc', 'orders', 'inventory'].map((service) => <option key={service}>{service}</option>)}</select><ChevronDown size={13} /></label>
          <label className="select-wrap"><span>Severity</span><select value={severityFilter} onChange={(event) => setSeverityFilter(event.target.value)}><option value="all">All severity</option>{['SEV-1', 'SEV-2', 'SEV-3'].map((severity) => <option key={severity}>{severity}</option>)}</select><ChevronDown size={13} /></label>
          <label className="select-wrap"><span>Team</span><select value={teamFilter} onChange={(event) => setTeamFilter(event.target.value)}><option value="all">All teams</option><option>Platform</option><option>Payments</option><option>Commerce</option><option>Discovery</option></select><ChevronDown size={13} /></label>
          <div className="filter-spacer" />
          <div className="window-select">{['1h', '24h', '7d', '30d'].map((range) => <button key={range} className={windowFilter === range ? 'selected' : ''} onClick={() => setWindowFilter(range)}>{range}</button>)}</div>
        </section>

        {loadError && <div className="error-banner"><Siren size={16} /><span>{loadError}</span><button onClick={() => void refresh()}>Retry</button></div>}

        <section className="metrics-grid">
          <Metric label="ACTIVE INCIDENTS" value={data?.metrics.active_incidents ?? '—'} detail={<><span className="text-red-400">{data?.metrics.severity_breakdown['SEV-1'] ?? 0} SEV-1</span><span className="dot-sep">·</span><span>{data?.metrics.severity_breakdown['SEV-2'] ?? 0} SEV-2</span></>} icon={<Siren size={15} />} tone="red" />
          <Metric label="MTTA" value={data ? `${data.metrics.mtta_minutes}m` : '—'} detail={<><ArrowDownRight size={13} className="text-emerald-400" /> 12% vs last week</>} icon={<Clock3 size={15} />} tone="violet" />
          <Metric label="MTTR" value={data ? `${data.metrics.mttr_minutes}m` : '—'} detail={<><ArrowDownRight size={13} className="text-emerald-400" /> 8% vs last week</>} icon={<Zap size={15} />} tone="amber" />
          <Metric label="ON-CALL HEALTH" value={data ? `${data.metrics.oncall_ack_rate}%` : '—'} detail={<>{data?.metrics.oncall_interruptions_week ?? '—'} interruptions / wk</>} icon={<UserRound size={15} />} tone="blue" />
          <Metric label="RELIABILITY STREAK" value={data ? `${data.metrics.reliability_streak_days}d` : '—'} detail={<>Since last SEV-1 incident</>} icon={<ShieldCheck size={15} />} tone="green" />
          <Metric label="AUTO-RESOLVED" value={data ? `${data.metrics.auto_resolved_percent}%` : '—'} detail={<><ArrowUpRight size={13} className="text-emerald-400" /> 4% vs last week</>} icon={<Sparkles size={15} />} tone="violet" />
        </section>

        <section className="oncall-strip">
          <div className="oncall-title"><div className="oncall-icon"><Radio size={15} /></div><div><strong>ON CALL NOW</strong><small>LIVE ROTATION</small></div></div>
          {data?.roster.members.map((member, index) => <div className="oncall-member" key={member.role}><div className={`person-avatar avatar-${index}`}>{member.name.split(' ').map((part) => part[0]).join('')}</div><div><div className="member-role">{member.role}{index === 0 && <span className="handoff"> · HANDOFF IN {countdown(data.roster.handoff_at, now)}</span>}</div><div className="member-name">{member.name} <span>{member.handle}</span></div></div></div>)}
          {!data && <div className="oncall-placeholder">Loading current rotation…</div>}
          <div className="rotation-state"><span className="live-dot" /> ROTATION ACTIVE</div>
        </section>

        <section className="insight-banner">
          <div className="insight-icon"><Sparkles size={18} /></div>
          <div className="insight-copy"><div className="insight-label">ROOT-CAUSE COPILOT <span className="confidence">{data ? `${Math.round(data.insight.confidence * 100)}% CONFIDENCE` : 'ANALYZING'}</span></div><strong>{data?.insight.finding ?? 'Checking deployment telemetry and service dependencies…'}</strong><p>Potential blast radius: <b>{data?.insight.blast_radius.slice(0, 4).join(' · ') || '—'}</b><span className="dot-sep"> · </span>Similar incident <b>{data?.insight.similar_incident_id ?? '—'}</b> was mitigated with a controlled rollback.</p></div>
          <button className="investigate-button" onClick={() => openCopilot(data?.insight.incident_id, 'Why are order failures increasing after the payment deployment, and what else is affected?')}><Sparkles size={15} /> Ask about this insight <span>→</span></button>
        </section>

        <section className="workspace-grid">
          <div className="panel incident-panel">
            <PanelHeading icon={<Siren size={15} />} title="Live incident board" badge={`${visibleIncidents.length} OPEN`} />
            <div className="incident-columns">
              {columns.map((column) => {
                const incidents = filteredColumn(column)
                return <div className="incident-column" key={column.id}>
                  <div className={`column-label ${column.color}`}><span className="tiny-dot" />{column.label}<span className="column-count">{incidents.length}</span></div>
                  {incidents.map((incident) => <IncidentCard key={incident.id} incident={incident} onAck={() => void acknowledge(incident)} onOpen={() => openCopilot(incident.id, `Investigate ${incident.id}: ${incident.title}`)} />)}
                  {!incidents.length && <div className="empty-column">No incidents</div>}
                </div>
              })}
            </div>
            <button className="view-all" onClick={() => openCopilot()}>Open incident command <span>→</span></button>
          </div>

          <div className="panel graph-panel">
            <PanelHeading icon={<GitBranch size={15} />} title="Service dependency map" badge={data ? `${data.topology.summary.healthy} HEALTHY · ${data.topology.summary.degraded} DEGRADED` : 'LOADING'} />
            <div className="graph-legend"><span><i className="legend-dot green" /> Healthy</span><span><i className="legend-dot amber" /> Degraded</span><span className="graph-hint">Hover to map blast radius · click a service to investigate</span></div>
            <div className="graph-canvas">
              {data && <ReactFlow
                nodes={graphNodes}
                edges={graphEdges}
                nodeTypes={nodeTypes}
                fitView
                fitViewOptions={{ padding: 0.22, maxZoom: 0.9 }}
                minZoom={0.25}
                maxZoom={1.4}
                proOptions={{ hideAttribution: true }}
                onNodeMouseEnter={(_, node) => setHoveredNode(node.id)}
                onNodeMouseLeave={() => setHoveredNode(null)}
                onNodeClick={(_, node) => openCopilot('INC-2291', `Investigate ${node.id} health and its downstream blast radius.`)}
              >
                <Background color="#17212f" gap={24} size={1} />
                <Controls showInteractive={false} />
              </ReactFlow>}
              {!data && <div className="graph-loading">Connecting service graph…</div>}
              <div className="graph-region"><Globe2 size={11} /> us-east-1 · 25 SERVICES</div>
            </div>
            <div className="graph-footer"><span><span className="status-dot" /> Graph synced {now.toLocaleTimeString('en-GB', { timeZone: 'UTC', hour12: false })} UTC</span><button onClick={() => openCopilot()}>Explore graph <span>↗</span></button></div>
          </div>

          <div className="panel timeline-panel">
            <PanelHeading icon={<Activity size={15} />} title="Incident timeline" badge={<><span className="live-dot" /> STREAMING</>} />
            <div className="timeline-incident"><div className="timeline-sev">SEV-1</div><div><strong>INC-2291</strong><span> · payments</span><small>Updated 2 min ago</small></div><button onClick={() => openCopilot('INC-2291')}>↗</button></div>
            <div className="timeline-feed">
              {(timeline.length ? timeline.slice(-5).reverse() : [
                { id: 'seed-1', kind: 'ALERT', actor: 'monitoring', message: 'Payment authorization p99 exceeded 600 ms', created_at: new Date(Date.now() - 2 * 60000).toISOString() },
                { id: 'seed-2', kind: 'DEPLOYMENT', actor: 'deploy-bot', message: 'Build #4471 deployed to payments', created_at: new Date(Date.now() - 19 * 60000).toISOString() },
                { id: 'seed-3', kind: 'COPILOT', actor: 'GraphRAG Copilot', message: 'Shared connection-pool pressure may affect checkout and orders', created_at: new Date(Date.now() - 25 * 60000).toISOString() },
              ] as TimelineEvent[]).map((event) => <TimelineItem key={event.id} event={event} />)}
            </div>
            <div className="timeline-bottom"><span className={timelineStatus === 'live' ? 'text-emerald-400' : ''}><span className={`live-dot ${timelineStatus !== 'live' ? 'dot-muted' : ''}`} /> {timelineStatus === 'live' ? 'LIVE CONNECTION' : 'OPEN INVESTIGATION TO STREAM'}</span><button onClick={() => openCopilot('INC-2291')}>View full timeline <span>→</span></button></div>
          </div>
        </section>

        <footer className="page-footer"><span><LifeBuoy size={13} /> Subham · Incident Intelligence</span><span>DEMO DATA · NO PRODUCTION ACTIONS ARE EXECUTED</span><span>API {loading ? 'CONNECTING' : loadError ? 'DISCONNECTED' : 'CONNECTED'}</span></footer>
      </main>

      {drawerOpen && <div className="drawer-overlay" onMouseDown={(event) => { if (event.target === event.currentTarget) setDrawerOpen(false) }}>
        <aside className="copilot-drawer">
          <div className="drawer-header"><div className="drawer-brand"><div className="drawer-spark"><Bot size={17} /></div><div><strong>GraphRAG Copilot</strong><small>INCIDENT INVESTIGATION · {activeIncident}</small></div></div><button className="icon-button" onClick={() => setDrawerOpen(false)} aria-label="Close copilot"><X size={18} /></button></div>
          <div className="drawer-status"><span className="status-dot violet-dot" /> HYBRID RETRIEVAL <span className="dot-sep">·</span> MULTILINGUAL <span className="drawer-spacer" /><span className="live-dot" /> {timelineStatus.toUpperCase()}</div>
          <div className="drawer-content">
            <div className="assistant-message"><div className="assistant-avatar"><Sparkles size={14} /></div><div><div className="message-meta">GRAPHRAG COPILOT <span>· just now</span></div><p>I can investigate this incident using service relationships, live timeline events, and past postmortems. Ask in English, Hindi, or Hinglish.</p></div></div>
            <div className="suggestions-block"><div className="suggestions-heading">Need a starting point? Choose a question:</div><div className="suggestion-row">{[
              { label: 'Trace service impact', query: 'What is the blast radius of the latest payments deployment?' },
              { label: 'Compare deployments', query: 'Compare the latest payments deployment with the previous healthy build.' },
              { label: 'Find similar incidents', query: 'Find similar historical incidents and their resolutions.' },
            ].map((item) => <button key={item.label} onClick={() => setQuery(item.query)}>{item.label}</button>)}</div></div>
            {answer && <div className="assistant-result"><div className="result-heading"><Sparkles size={14} /> INVESTIGATION RESULT</div><p className="answer-text">{answer.answer}</p>
              {answer.evidence_nodes.length > 0 && <div className="evidence-block"><div className="evidence-label">RETRIEVED EVIDENCE <span>{answer.evidence_nodes.length} SOURCES</span></div>{answer.evidence_nodes.map((evidence) => <div className="evidence-item" key={evidence.id}><div className="evidence-icon"><Search size={12} /></div><div><strong>{evidence.title}</strong><small>{evidence.id} · {evidence.type} · relevance {Math.round(evidence.score * 100)}%</small></div>{evidence.url && <a href={evidence.url} target="_blank" rel="noreferrer" aria-label={`Open ${evidence.title}`}>↗</a>}</div>)}</div>}
              {answer.suggested_action && <RemediationCard action={action} busy={actionBusy} message={actionMessage} suggestion={answer.suggested_action} onPropose={() => void proposeAction(answer.suggested_action.action_type, answer.suggested_action.target_service)} onApprove={() => void decideAction(true)} onReject={() => void decideAction(false)} />}
            </div>}
            {!answer && <div className="graph-context-card"><div className="context-head"><GitBranch size={13} /> GRAPH CONTEXT <span>LIVE</span></div><div className="context-path"><span>payments</span><ArrowDownRight size={13} /><span>checkout</span><ArrowDownRight size={13} /><span>orders</span></div><div className="context-note">Multi-hop dependency traversal · 3 downstream services at risk</div><div className="context-citation"><span>SIMILAR POSTMORTEM</span><strong>INC-2104 · Payment pool exhaustion</strong><small>Rollback restored service in 11 minutes</small></div></div>}
            {actionMessage && !answer && <div className="inline-error">{actionMessage}</div>}
          </div>
          <form className="copilot-composer" onSubmit={(event) => void submitQuery(event)}>
            <label className="composer-label" htmlFor="incident-question">Ask a question about {activeIncident}</label>
            <p className="composer-hint">Answers are based on incident data, service dependencies, and postmortems.</p>
            <textarea id="incident-question" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="For example: What changed before this incident, and which services are affected?" rows={3} onKeyDown={(event) => { if (event.key === 'Enter' && !event.shiftKey) { event.preventDefault(); void submitQuery(event) } }} />
            <div className="composer-bottom"><span><Globe2 size={12} /> English, Hindi, or Hinglish <span className="dot-sep">·</span> Enter to send</span><button type="submit" disabled={copilotBusy || query.trim().length < 2}>{copilotBusy ? <span className="spinner" /> : <Send size={14} />}<span>{copilotBusy ? 'Thinking' : 'Send question'}</span></button></div>
          </form>
          <div className="drawer-disclaimer"><ShieldCheck size={12} /> Remediation requires explicit human approval. Actions are simulated.</div>
        </aside>
      </div>}
    </div>
  )
}

function Metric({ label, value, detail, icon, tone }: { label: string; value: string | number; detail: React.ReactNode; icon: React.ReactNode; tone: string }) {
  return <article className="metric-card"><div className="metric-top"><span>{label}</span><span className={`metric-icon ${tone}`}>{icon}</span></div><div className="metric-value">{value}</div><div className="metric-detail">{detail}</div><div className={`metric-spark ${tone}`}><span /><span /><span /><span /><span /><span /><span /><span /><span /><span /><span /><span /></div></article>
}

function PanelHeading({ icon, title, badge }: { icon: React.ReactNode; title: string; badge: React.ReactNode }) {
  return <div className="panel-heading"><div className="panel-title">{icon}<h2>{title}</h2></div><div className="panel-badge">{badge}</div></div>
}

function IncidentCard({ incident, onAck, onOpen }: { incident: Incident; onAck: () => void; onOpen: () => void }) {
  return <article className="incident-card" onClick={onOpen} role="button" tabIndex={0} onKeyDown={(event) => { if (event.key === 'Enter') onOpen() }}>
    <div className="incident-card-top"><span className={`severity-pill ${incident.severity.toLowerCase()}`}><span />{incident.severity}</span><span className="incident-age">{timeAgo(incident.created_at)}</span></div>
    <strong className="incident-title">{incident.title}</strong><div className="incident-id">{incident.id} <span>·</span> {incident.service}</div>
    <div className="incident-card-footer"><span className="assignee"><UserRound size={11} /> {incident.assignee}</span>{incident.status === 'TRIGGERED' ? <button className="ack-button" onClick={(event) => { event.stopPropagation(); onAck() }}><Check size={11} /> ACK</button> : <span className="ack-state"><Check size={11} /> ACKED</span>}</div>
  </article>
}

function TimelineItem({ event }: { event: TimelineEvent }) {
  const tone = event.kind === 'ALERT' ? 'event-red' : event.kind === 'DEPLOYMENT' ? 'event-blue' : event.kind === 'MITIGATE' ? 'event-amber' : 'event-violet'
  return <div className="timeline-item"><div className={`event-icon ${tone}`}>{event.kind === 'ALERT' ? <Siren size={12} /> : event.kind === 'DEPLOYMENT' ? <GitBranch size={12} /> : event.kind === 'MITIGATE' ? <ShieldCheck size={12} /> : <Sparkles size={12} />}</div><div className="event-content"><div className="event-meta"><span>{event.actor}</span><time>{timeAgo(event.created_at)}</time></div><p>{event.message}</p></div></div>
}

function RemediationCard({ action, busy, message, suggestion, onPropose, onApprove, onReject }: {
  action: { id: string; status: string; action_type: string; target_service: string; target_build: number | null } | null
  busy: boolean
  message: string
  suggestion: CopilotResponse['suggested_action']
  onPropose: () => void
  onApprove: () => void
  onReject: () => void
}) {
  const pending = action?.status === 'PENDING_APPROVAL'
  return <div className="remediation-card"><div className="remediation-head"><div className="remediation-icon"><ShieldCheck size={14} /></div><div><div className="evidence-label">SUGGESTED REMEDIATION <span>HUMAN GATE</span></div><strong>{action?.action_type ?? suggestion.action_type} {action?.target_service ?? suggestion.target_service}{(action?.target_build ?? suggestion.target_build) ? ` → build #${action?.target_build ?? suggestion.target_build}` : ''}</strong></div></div>
    <p>{action?.status === 'APPROVED_SIMULATED' ? 'Simulation complete. Production was not changed.' : action?.status === 'REJECTED' ? 'This proposed action was rejected.' : 'Review the target and proposed action before approval. Execution is simulated only.'}</p>
    {!action && <button className="propose-button" disabled={busy} onClick={onPropose}>{busy ? 'Preparing…' : 'Create approval request'}</button>}
    {pending && <div className="remediation-actions"><button className="approve-button" disabled={busy} onClick={onApprove}><Check size={13} /> Approve & simulate</button><button className="reject-button" disabled={busy} onClick={onReject}>Reject</button></div>}
    {action?.status === 'APPROVED_SIMULATED' && <div className="action-complete"><Check size={13} /> SIMULATED · {action.id}</div>}
    {action?.status === 'REJECTED' && <div className="action-rejected">REJECTED · {action.id}</div>}
    {message && <div className="action-message">{message}</div>}
  </div>
}

export default App
