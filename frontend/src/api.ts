const API_BASE = (import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000/api/v1').replace(/\/$/, '')

export type Incident = {
  id: string
  title: string
  severity: string
  status: string
  service: string
  affected_service: string
  assignee: string
  created_at: string
}

export type ServiceNode = {
  id: string
  name: string
  kind: string
  type?: string
  status: string
  team?: string
  rps?: number
  latency_p99?: number
  position: { x: number; y: number }
}

export type GraphEdge = { id: string; source: string; target: string; type: string }
export type TimelineEvent = { id: string; kind: string; actor: string; message: string; created_at: string }
export type Evidence = { id: string; title: string; type: string; score: number; url?: string | null }
export type CopilotResponse = {
  answer: string
  evidence_nodes: Evidence[]
  citations: Array<Evidence & { url?: string | null }>
  suggested_action: { action_type: 'ROLLBACK' | 'RESTART_CACHE'; target_service: string; target_build: number | null; requires_approval: boolean }
}

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers)
  if (!headers.has('Content-Type')) headers.set('Content-Type', 'application/json')
  const response = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers,
  })
  if (!response.ok) {
    let message = `Request failed (${response.status})`
    try {
      const body = await response.json() as { detail?: string }
      if (body.detail) message = body.detail
    } catch {
      // Retain the HTTP status when the response is not JSON.
    }
    throw new Error(message)
  }
  return response.json() as Promise<T>
}

export function websocketUrl(path: string): string {
  const url = new URL(API_BASE)
  url.protocol = url.protocol === 'https:' ? 'wss:' : 'ws:'
  return `${url.origin}${path}`
}
