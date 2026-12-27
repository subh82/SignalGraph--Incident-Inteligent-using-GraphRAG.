from __future__ import annotations

from datetime import datetime, timedelta, timezone


NOW = datetime.now(timezone.utc)

SERVICE_NAMES = [
    "api-gateway", "auth-svc", "users", "checkout", "payments", "cart",
    "inventory", "search-svc", "recommendations", "catalog", "pricing",
    "shipping", "notify-svc", "orders", "web-frontend", "mobile-api",
    "feature-flags", "fraud-detection", "tax-svc", "returns", "reviews",
    "image-cdn", "analytics", "scheduler", "support-portal",
]

SERVICE_DETAILS = {
    "api-gateway": ("Edge", "healthy", 0.12, 42),
    "auth-svc": ("Identity", "healthy", 0.04, 31),
    "users": ("Identity", "healthy", 0.02, 24),
    "checkout": ("Commerce", "degraded", 2.4, 384),
    "payments": ("Payments", "degraded", 4.8, 612),
    "cart": ("Commerce", "healthy", 0.08, 96),
    "inventory": ("Commerce", "healthy", 0.03, 118),
    "search-svc": ("Discovery", "healthy", 0.05, 72),
    "recommendations": ("Discovery", "healthy", 0.01, 54),
    "catalog": ("Discovery", "healthy", 0.02, 88),
    "pricing": ("Commerce", "healthy", 0.03, 66),
    "shipping": ("Fulfillment", "healthy", 0.01, 92),
    "notify-svc": ("Platform", "healthy", 0.01, 38),
    "orders": ("Commerce", "degraded", 1.1, 246),
    "web-frontend": ("Experience", "healthy", 0.01, 22),
    "mobile-api": ("Experience", "healthy", 0.01, 36),
    "feature-flags": ("Platform", "healthy", 0.01, 18),
    "fraud-detection": ("Risk", "healthy", 0.02, 103),
    "tax-svc": ("Payments", "healthy", 0.01, 41),
    "returns": ("Fulfillment", "healthy", 0.01, 48),
    "reviews": ("Discovery", "healthy", 0.01, 32),
    "image-cdn": ("Platform", "healthy", 0.01, 16),
    "analytics": ("Data", "healthy", 0.01, 120),
    "scheduler": ("Platform", "healthy", 0.01, 14),
    "support-portal": ("Experience", "healthy", 0.01, 12),
}

SERVICE_CALLS = [
    ("web-frontend", "api-gateway"), ("mobile-api", "api-gateway"),
    ("api-gateway", "auth-svc"), ("api-gateway", "checkout"),
    ("api-gateway", "search-svc"), ("api-gateway", "users"),
    ("payments", "checkout"), ("payments", "fraud-detection"),
    ("payments", "tax-svc"), ("checkout", "cart"),
    ("checkout", "inventory"), ("checkout", "pricing"),
    ("checkout", "orders"), ("checkout", "analytics"),
    ("orders", "shipping"), ("orders", "notify-svc"),
    ("search-svc", "catalog"), ("search-svc", "recommendations"),
    ("recommendations", "users"), ("catalog", "image-cdn"),
    ("returns", "orders"), ("support-portal", "api-gateway"),
    ("scheduler", "analytics"),
]

DATABASES = [
    {"id": "postgres-primary", "name": "postgres-primary", "type": "PostgreSQL", "region": "us-east-1"},
    {"id": "redis-shared", "name": "redis-shared", "type": "Redis", "region": "us-east-1"},
    {"id": "opensearch-main", "name": "opensearch-main", "type": "OpenSearch", "region": "us-east-1"},
]

DEPENDENCIES = {
    "users": ["postgres-primary", "redis-shared"],
    "checkout": ["postgres-primary", "redis-shared"],
    "payments": ["postgres-primary", "redis-shared"],
    "cart": ["redis-shared"],
    "inventory": ["postgres-primary", "redis-shared"],
    "orders": ["postgres-primary"],
    "search-svc": ["opensearch-main", "redis-shared"],
    "catalog": ["postgres-primary", "opensearch-main"],
    "recommendations": ["redis-shared"],
    "pricing": ["postgres-primary", "redis-shared"],
    "shipping": ["postgres-primary"],
}


def build_services() -> list[dict]:
    services = []
    for name in SERVICE_NAMES:
        team, status, error_rate, latency = SERVICE_DETAILS[name]
        services.append({
            "id": name,
            "name": name,
            "team": team,
            "status": status,
            "region": "us-east-1",
            "error_rate": error_rate,
            "latency_p99": latency,
            "rps": 840 if name == "api-gateway" else 320 if name == "checkout" else 145,
        })
    return services


def build_deployments() -> list[dict]:
    deployments = []
    for index in range(50):
        service = SERVICE_NAMES[index % len(SERVICE_NAMES)]
        build = 4471 - (index // len(SERVICE_NAMES))
        deployed_at = NOW - timedelta(minutes=19 + (index // 25) * 40 + index % 25)
        deployments.append({
            "id": f"DEP-{build}-{service}",
            "build_number": build,
            "commit_hash": f"{(index + 1) * 7919:040x}"[-40:],
            "deployed_at": deployed_at.isoformat(),
            "author": ["@priya", "@marco", "@anika", "@dchen"][index % 4],
            "status": "degraded" if service in {"payments", "checkout"} and index < 25 else "healthy",
            "service_id": service,
        })
    deployments.sort(key=lambda item: item["deployed_at"], reverse=True)
    return deployments


def build_incidents() -> list[dict]:
    incidents = []
    active = [
        ("INC-2291", "Payment authorization latency spike", "SEV-1", "TRIGGERED", "payments", "checkout", "payment deployment increased connection pool wait time"),
        ("INC-2288", "Elevated checkout error rate", "SEV-2", "ACKNOWLEDGED", "checkout", "orders", "payment timeout propagation"),
        ("INC-2284", "Order processing queue backlog", "SEV-2", "ACKNOWLEDGED", "orders", "notify-svc", "downstream processing delay"),
        ("INC-2281", "Search indexing lag", "SEV-3", "WATCH", "search-svc", "catalog", "index refresh saturation"),
        ("INC-2279", "Inventory cache miss increase", "SEV-3", "WATCH", "inventory", "checkout", "shared cache pressure"),
    ]
    for index, item in enumerate(active):
        incident_id, title, severity, status, service, affected, root_cause = item
        incidents.append({
            "id": incident_id,
            "title": title,
            "severity": severity,
            "status": status,
            "service": service,
            "affected_service": affected,
            "assignee": ["@priya", "@marco", "@anika", "@dchen", "Unassigned"][index],
            "created_at": (NOW - timedelta(minutes=8 + index * 11)).isoformat(),
            "root_cause": root_cause,
            "summary": f"{title}. Signals indicate {root_cause}.",
            "acknowledged_by": "@marco" if status == "ACKNOWLEDGED" else None,
        })
    for index in range(100):
        service = SERVICE_NAMES[index % len(SERVICE_NAMES)]
        incident_id = f"INC-{2104 + index}"
        incidents.append({
            "id": incident_id,
            "title": f"{service} {['latency regression', 'error-rate increase', 'capacity warning', 'dependency timeout'][index % 4]}",
            "severity": ["SEV-2", "SEV-3", "SEV-3", "SEV-4"][index % 4],
            "status": "RESOLVED",
            "service": service,
            "affected_service": SERVICE_NAMES[(index + 4) % len(SERVICE_NAMES)],
            "assignee": ["@priya", "@marco", "@anika", "@dchen"][index % 4],
            "created_at": (NOW - timedelta(days=1 + index)).isoformat(),
            "root_cause": [
                f"Connection pool saturation in {service}",
                f"Recent deployment introduced elevated latency in {service}",
                f"Shared Redis cache pressure affected {service}",
                f"Downstream timeout propagated through {service}",
            ][index % 4],
            "summary": f"Historical postmortem: {service} recovered after targeted rollback and connection-pool tuning.",
            "acknowledged_by": ["@priya", "@marco", "@anika", "@dchen"][index % 4],
        })
    return incidents


def build_documents() -> list[dict]:
    documents = [
        {
            "id": "RB-PAY-014",
            "title": "Payments connection pool saturation runbook",
            "type": "RUNBOOK",
            "language": "en",
            "url": "https://runbooks.example.internal/payments/connection-pool",
            "content": "When payment authorization latency rises after a deployment, inspect pool wait time and database connection utilization. Compare the current build with the previous healthy build. Roll back only after the incident commander approves. Verify checkout authorization success and postgres-primary saturation after mitigation.",
            "service_id": "payments",
        },
        {
            "id": "PM-INC-2104",
            "title": "INC-2104: Payment pool exhaustion resolved by rollback",
            "type": "POSTMORTEM",
            "language": "en",
            "url": "https://postmortems.example.internal/INC-2104",
            "content": "A payments deployment raised database connection acquisition time and caused checkout authorization failures. The team rolled back build 4469, drained stale connections, and restored service in 11 minutes. The shared postgres-primary and redis-shared dependencies increased the blast radius.",
            "service_id": "payments",
        },
        {
            "id": "RB-INC-003",
            "title": "Incident response and rollback approval",
            "type": "RUNBOOK",
            "language": "en",
            "url": "https://runbooks.example.internal/platform/rollback",
            "content": "The incident commander must approve production rollback actions. Record the approver and change rationale, monitor affected services, and verify recovery before resolving the incident.",
            "service_id": "api-gateway",
        },
        {
            "id": "SLACK-INC-2288",
            "title": "INC-2288 war-room note",
            "type": "INCIDENT_NOTE",
            "language": "hi-en",
            "url": "https://incidents.example.internal/INC-2288",
            "content": "Payment deployment ke baad checkout timeouts badhe. Rollback approval ke baad auth success rate aur postgres pool wait ko verify karein.",
            "service_id": "checkout",
        },
    ]
    for index in range(46):
        service = SERVICE_NAMES[index % len(SERVICE_NAMES)]
        documents.append({
            "id": f"RB-{service.upper()}-{index + 1:03d}",
            "title": f"{service} service health and recovery runbook",
            "type": "RUNBOOK",
            "language": "en",
            "url": f"https://runbooks.example.internal/services/{service}",
            "content": f"Troubleshooting guidance for {service}: check recent deployments, service error rate, p99 latency, dependency health, and shared database or cache saturation. Follow the service rollback checklist and verify dependent services recover.",
            "service_id": service,
        })
    return documents


SERVICES = build_services()
DEPLOYMENTS = build_deployments()
INCIDENTS = build_incidents()
DOCUMENTS = build_documents()

TIMELINES: dict[str, list[dict]] = {
    "INC-2291": [
        {"id": "EV-2", "kind": "DEPLOYMENT", "actor": "deploy-bot", "message": "Build #4471 deployed to payments", "created_at": (NOW - timedelta(minutes=19)).isoformat()},
        {"id": "EV-1", "kind": "ALERT", "actor": "monitoring", "message": "Payment authorization p99 exceeded 600 ms", "created_at": (NOW - timedelta(minutes=8)).isoformat()},
        {"id": "EV-3", "kind": "COPILOT", "actor": "GraphRAG Copilot", "message": "Shared connection-pool pressure may affect checkout and orders", "created_at": (NOW - timedelta(minutes=2)).isoformat()},
    ],
    "INC-2288": [
        {"id": "EV-4", "kind": "ALERT", "actor": "monitoring", "message": "Checkout authorization errors elevated", "created_at": (NOW - timedelta(minutes=19)).isoformat()},
    ],
}

REMEDIATIONS: dict[str, dict] = {}
