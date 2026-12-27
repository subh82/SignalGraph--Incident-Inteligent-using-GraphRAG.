from __future__ import annotations

import asyncio
import os
from datetime import datetime, timedelta, timezone
from typing import Literal
from uuid import uuid4

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

load_dotenv()

from app import data
from app.services import (
    DATABASES,
    DEPENDENCIES,
    DEPLOYMENTS,
    DOCUMENTS,
    INCIDENTS,
    SERVICES,
    downstream_services,
    generate_answer,
    incident_context,
    latest_deployment,
    retrieve_evidence,
    topology,
)


app = FastAPI(
    title="Incident Intelligence GraphRAG",
    version="1.0.0",
    description="Graph-based incident investigation with approval-gated simulated remediation.",
)
origins = [
    origin.strip()
    for origin in os.getenv("FRONTEND_ORIGINS", "http://localhost:5173").split(",")
    if origin.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class AckRequest(BaseModel):
    engineer_id: str = Field(min_length=1, max_length=80)


class CopilotRequest(BaseModel):
    query: str = Field(min_length=2, max_length=2000)
    language: Literal["auto", "en", "hi"] = "auto"
    incident_id: str | None = None


class RemediationRequest(BaseModel):
    incident_id: str
    action_type: Literal["ROLLBACK", "RESTART_CACHE"]
    target_service: str


class ApprovalRequest(BaseModel):
    approved_by: str = Field(min_length=1, max_length=80)
    comment: str = Field(default="", max_length=500)


class RejectionRequest(BaseModel):
    rejected_by: str = Field(min_length=1, max_length=80)
    comment: str = Field(default="", max_length=500)


def _append_event(incident_id: str, kind: str, actor: str, message: str) -> dict:
    event = {
        "id": f"EV-{uuid4().hex[:10]}",
        "kind": kind,
        "actor": actor,
        "message": message,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    data.TIMELINES.setdefault(incident_id, []).append(event)
    return event


def _incident_or_404(incident_id: str) -> dict:
    incident = next((item for item in INCIDENTS if item["id"] == incident_id), None)
    if incident is None:
        raise HTTPException(status_code=404, detail="Incident not found.")
    return incident


@app.get("/health")
async def health() -> dict:
    return {"status": "ok", "services": len(SERVICES), "incidents": len(INCIDENTS)}


@app.get("/api/v1/dashboard/metrics")
async def dashboard_metrics(
    window: str = Query(default="24h"),
    service: str = Query(default="all"),
    team: str = Query(default="all"),
) -> dict:
    team_services = {
        item["id"] for item in SERVICES
        if team == "all" or item["team"].casefold() == team.casefold()
    }
    active = [
        item for item in INCIDENTS
        if item["status"] != "RESOLVED"
        and (service == "all" or item["service"] == service)
        and item["service"] in team_services
    ]
    return {
        "window": window,
        "service": service,
        "team": team,
        "active_incidents": len(active),
        "severity_breakdown": {
            severity: sum(item["severity"] == severity for item in active)
            for severity in ("SEV-1", "SEV-2", "SEV-3", "SEV-4")
        },
        "mtta_minutes": 3.8,
        "mttr_minutes": 24.6,
        "oncall_interruptions_week": 7,
        "oncall_ack_rate": 98,
        "reliability_streak_days": 42,
        "auto_resolved_percent": 31,
    }


@app.get("/api/v1/oncall/roster")
async def oncall_roster(team: str = Query(default="Platform")) -> dict:
    return {
        "team": team,
        "handoff_at": (datetime.now(timezone.utc) + timedelta(hours=3, minutes=36)).isoformat(),
        "members": [
            {"role": "Primary", "handle": "@priya", "name": "Priya Sharma", "status": "ON CALL"},
            {"role": "Secondary", "handle": "@marco", "name": "Marco Silva", "status": "BACKUP"},
            {"role": "Manager", "handle": "@anika", "name": "Anika Rao", "status": "ESCALATION"},
        ],
    }


@app.get("/api/v1/incidents")
async def list_incidents(
    severity: str | None = None,
    service: str | None = None,
) -> dict:
    active = [
        item for item in INCIDENTS
        if item["status"] != "RESOLVED"
        and (not severity or item["severity"] == severity)
        and (not service or item["service"] == service)
    ]
    return {
        "triggered": [item for item in active if item["status"] == "TRIGGERED"],
        "acknowledged": [item for item in active if item["status"] == "ACKNOWLEDGED"],
        "watch": [item for item in active if item["status"] == "WATCH"],
    }


@app.post("/api/v1/incidents/{incident_id}/ack")
async def acknowledge_incident(incident_id: str, payload: AckRequest) -> dict:
    incident = _incident_or_404(incident_id)
    if incident["status"] == "RESOLVED":
        raise HTTPException(status_code=409, detail="Resolved incidents cannot be acknowledged.")
    incident["status"] = "ACKNOWLEDGED"
    incident["acknowledged_by"] = payload.engineer_id
    event = _append_event(incident_id, "COMMENT", payload.engineer_id, "Acknowledged incident.")
    return {"incident": incident, "event": event}


@app.get("/api/v1/graph/topology")
async def graph_topology() -> dict:
    return topology()


@app.get("/api/v1/graph/blast-radius/{service_id}")
async def graph_blast_radius(service_id: str) -> dict:
    if not any(service["id"] == service_id for service in SERVICES):
        raise HTTPException(status_code=404, detail="Service not found.")
    impacted = downstream_services(service_id)
    return {
        "source": service_id,
        "impacted_nodes": impacted,
        "risk_level": "HIGH" if len(impacted) >= 5 else "MEDIUM" if impacted else "LOW",
    }


@app.get("/api/v1/copilot/active-insight")
async def active_insight() -> dict:
    incident = _incident_or_404("INC-2291")
    deployment = latest_deployment("payments")
    return {
        "incident_id": incident["id"],
        "title": "Payment latency is linked to the latest payments rollout",
        "finding": "Connection-pool wait time rose after build #4471; shared dependencies may amplify impact.",
        "confidence": 0.89,
        "build_number": deployment["build_number"] if deployment else None,
        "blast_radius": downstream_services("payments"),
        "similar_incident_id": "INC-2104",
        "recommended_action": {
            "action_type": "ROLLBACK",
            "target_service": "payments",
            "target_build": 4470,
            "requires_approval": True,
        },
    }


@app.post("/api/v1/copilot/query")
async def copilot_query(payload: CopilotRequest) -> dict:
    context = incident_context(payload.query)
    try:
        evidence = await retrieve_evidence(payload.query)
        answer = await generate_answer(payload.query, context, evidence)
    except httpx.HTTPStatusError as error:
        raise HTTPException(status_code=502, detail=str(error)) from error
    except httpx.RequestError as error:
        raise HTTPException(status_code=502, detail=f"AI provider request failed: {error}") from error
    except RuntimeError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=502, detail=str(error)) from error

    first_service = context["services"][0]["service"]["id"]
    deployment = latest_deployment(first_service)
    return {
        "answer": answer,
        "evidence_nodes": [
            {"id": item["id"], "title": item["title"], "type": item["type"], "score": item["score"]}
            for item in evidence
        ],
        "citations": [
            {"id": item["id"], "title": item["title"], "url": item["url"], "score": item["score"]}
            for item in evidence
        ],
        "suggested_action": {
            "action_type": "ROLLBACK",
            "target_service": first_service,
            "target_build": deployment["build_number"] - 1 if deployment else None,
            "requires_approval": True,
        },
    }


@app.post("/api/v1/copilot/summarize/{incident_id}")
async def summarize_incident(incident_id: str) -> dict:
    incident = _incident_or_404(incident_id)
    timeline = data.TIMELINES.get(incident_id, [])
    graph = incident_context(f"{incident['service']} {incident['title']}")
    try:
        summary = await generate_answer(
            f"Create an executive and technical postmortem summary for {incident_id}. "
            "Include impact, likely root cause, response timeline, and follow-up actions.",
            {"incident": incident, "timeline": timeline, "graph": graph},
            [],
        )
    except httpx.HTTPStatusError as error:
        raise HTTPException(status_code=502, detail=str(error)) from error
    except httpx.RequestError as error:
        raise HTTPException(status_code=502, detail=f"AI provider request failed: {error}") from error
    except RuntimeError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=502, detail=str(error)) from error
    return {"incident_id": incident_id, "summary": summary, "format": "markdown"}


@app.post("/api/v1/remediation/propose")
async def propose_remediation(payload: RemediationRequest) -> dict:
    incident = _incident_or_404(payload.incident_id)
    service = next((item for item in SERVICES if item["id"] == payload.target_service), None)
    if service is None:
        raise HTTPException(status_code=404, detail="Target service not found.")
    deployment = latest_deployment(payload.target_service)
    action_id = f"ACT-{uuid4().hex[:10]}"
    action = {
        "id": action_id,
        "incident_id": incident["id"],
        "action_type": payload.action_type,
        "target_service": payload.target_service,
        "target_build": deployment["build_number"] - 1 if deployment and payload.action_type == "ROLLBACK" else None,
        "status": "PENDING_APPROVAL",
        "requires_approval": True,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    data.REMEDIATIONS[action_id] = action
    _append_event(
        incident["id"], "MITIGATE", "GraphRAG Copilot",
        f"Proposed {payload.action_type.lower().replace('_', ' ')} for {payload.target_service}; awaiting human approval.",
    )
    return action


@app.post("/api/v1/remediation/{action_id}/approve")
async def approve_remediation(action_id: str, payload: ApprovalRequest) -> dict:
    action = data.REMEDIATIONS.get(action_id)
    if action is None:
        raise HTTPException(status_code=404, detail="Remediation action not found.")
    if action["status"] != "PENDING_APPROVAL":
        raise HTTPException(status_code=409, detail="Remediation action is no longer pending approval.")
    action["status"] = "APPROVED_SIMULATED"
    action["approved_by"] = payload.approved_by
    action["comment"] = payload.comment
    action["approved_at"] = datetime.now(timezone.utc).isoformat()
    action["execution"] = "Simulated successfully; no production systems were changed."
    _append_event(
        action["incident_id"], "MITIGATE", payload.approved_by,
        f"Approved and simulated {action['action_type'].lower().replace('_', ' ')} for {action['target_service']}.",
    )
    return action


@app.post("/api/v1/remediation/{action_id}/reject")
async def reject_remediation(action_id: str, payload: RejectionRequest) -> dict:
    action = data.REMEDIATIONS.get(action_id)
    if action is None:
        raise HTTPException(status_code=404, detail="Remediation action not found.")
    if action["status"] != "PENDING_APPROVAL":
        raise HTTPException(status_code=409, detail="Remediation action is no longer pending approval.")
    action["status"] = "REJECTED"
    action["rejected_by"] = payload.rejected_by
    action["comment"] = payload.comment
    action["rejected_at"] = datetime.now(timezone.utc).isoformat()
    _append_event(
        action["incident_id"], "COMMENT", payload.rejected_by,
        f"Rejected proposed {action['action_type'].lower().replace('_', ' ')} for {action['target_service']}.",
    )
    return action


@app.websocket("/ws/timeline/{incident_id}")
async def timeline_stream(websocket: WebSocket, incident_id: str) -> None:
    if not any(item["id"] == incident_id for item in INCIDENTS):
        await websocket.close(code=4404, reason="Incident not found.")
        return
    await websocket.accept()
    last_event_id = None
    try:
        while True:
            events = data.TIMELINES.get(incident_id, [])
            new_events = [event for event in events if event["id"] != last_event_id]
            if last_event_id:
                last_index = next((i for i, event in enumerate(events) if event["id"] == last_event_id), -1)
                new_events = events[last_index + 1:] if last_index >= 0 else events
            for event in new_events:
                await websocket.send_json(event)
                last_event_id = event["id"]
            await asyncio.sleep(2)
    except WebSocketDisconnect:
        return
