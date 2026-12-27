from __future__ import annotations

import math
import os
from typing import Any
from urllib.parse import quote

import httpx
from google import genai
from google.genai import types

from app.data import (
    DATABASES,
    DEPENDENCIES,
    DEPLOYMENTS,
    DOCUMENTS,
    INCIDENTS,
    SERVICE_CALLS,
    SERVICES,
)


GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip().strip('"').strip("'")
GEMINI_EMBEDDING_MODEL = os.getenv("GEMINI_EMBEDDING_MODEL", "gemini-embedding-001").strip()
HF_MODEL = os.getenv("HF_EMBEDDING_MODEL", "Qwen/Qwen3-Embedding-4B")
HF_TOKEN = os.getenv("HUGGINGFACE_API_KEY") or os.getenv("HF_TOKEN")
AZURE_ENDPOINT = os.getenv("AZURE_OPENAI_ENDPOINT", "").strip().strip('"').strip("'").rstrip("/")
AZURE_API_KEY = os.getenv("AZURE_OPENAI_API_KEY", "").strip().strip('"').strip("'")
AZURE_DEPLOYMENT = os.getenv("AZURE_OPENAI_DEPLOYMENT_NAME", "").strip().strip('"').strip("'")
AZURE_API_VERSION = os.getenv("AZURE_OPENAI_API_VERSION", "2024-12-01-preview").strip().strip('"').strip("'")
_evidence_embeddings: dict[str, list[float]] = {}


def graph_edges() -> list[dict]:
    edges = [
        {"id": f"CALLS-{source}-{target}", "source": source, "target": target, "type": "CALLS"}
        for source, target in SERVICE_CALLS
    ]
    edges.extend(
        {"id": f"DEPENDS_ON-{service}-{database}", "source": service, "target": database, "type": "DEPENDS_ON"}
        for service, databases in DEPENDENCIES.items()
        for database in databases
    )
    return edges


def downstream_services(service_id: str) -> list[str]:
    adjacency: dict[str, list[str]] = {}
    for source, target in SERVICE_CALLS:
        adjacency.setdefault(source, []).append(target)
    visited: set[str] = set()
    pending = list(adjacency.get(service_id, []))
    while pending:
        node = pending.pop(0)
        if node == service_id or node in visited:
            continue
        visited.add(node)
        pending.extend(adjacency.get(node, []))
    return sorted(visited)


def latest_deployment(service_id: str) -> dict | None:
    return next((item for item in DEPLOYMENTS if item["service_id"] == service_id), None)


def incident_context(query: str) -> dict[str, Any]:
    lowered = query.casefold()
    matched = [
        service["id"] for service in SERVICES
        if service["id"].replace("-", " ") in lowered or service["id"] in lowered
    ]
    if "payment" in lowered:
        matched.append("payments")
    if "order" in lowered:
        matched.extend(["orders", "checkout"])
    service_ids = list(dict.fromkeys(matched))
    if not service_ids:
        service_ids = ["payments"]
    graph = []
    for service_id in service_ids[:3]:
        service = next(item for item in SERVICES if item["id"] == service_id)
        graph.append({
            "service": service,
            "downstream_services": downstream_services(service_id),
            "latest_deployment": latest_deployment(service_id),
            "dependencies": DEPENDENCIES.get(service_id, []),
        })
    return {"services": graph}


def _cosine_similarity(left: list[float], right: list[float]) -> float:
    if not left or len(left) != len(right):
        return 0.0
    dot = sum(a * b for a, b in zip(left, right))
    left_norm = math.sqrt(sum(a * a for a in left))
    right_norm = math.sqrt(sum(b * b for b in right))
    return dot / (left_norm * right_norm) if left_norm and right_norm else 0.0


def _extract_embeddings(payload: Any, expected_count: int) -> list[list[float]]:
    if isinstance(payload, dict) and "embeddings" in payload:
        payload = payload["embeddings"]
    if not isinstance(payload, list):
        raise ValueError("Hugging Face returned an unexpected embedding response.")
    if payload and isinstance(payload[0], (int, float)):
        payload = [payload]
    if payload and isinstance(payload[0], list) and payload[0] and isinstance(payload[0][0], list):
        payload = [[sum(vector[i] for vector in token_vectors) / len(token_vectors) for i in range(len(token_vectors[0]))] for token_vectors in payload]
    if len(payload) != expected_count or any(
        not isinstance(vector, list) or not vector or not all(isinstance(value, (int, float)) for value in vector)
        for vector in payload
    ):
        raise ValueError("Hugging Face returned an unexpected embedding response.")
    return [[float(value) for value in vector] for vector in payload]


def _extract_gemini_embeddings(response: Any, expected_count: int) -> list[list[float]]:
    embeddings = getattr(response, "embeddings", None)
    if not isinstance(embeddings, list) or len(embeddings) != expected_count:
        raise ValueError("Gemini returned an unexpected embedding response.")
    vectors = [getattr(embedding, "values", None) for embedding in embeddings]
    if any(
        not isinstance(vector, list) or not vector or not all(isinstance(value, (int, float)) for value in vector)
        for vector in vectors
    ):
        raise ValueError("Gemini returned an unexpected embedding response.")
    return [[float(value) for value in vector] for vector in vectors]


async def embed_texts(texts: list[str], *, query_count: int = 0) -> list[list[float]]:
    if not texts:
        return []
    if not 0 <= query_count <= len(texts):
        raise ValueError("query_count must be between zero and the number of texts.")
    if GEMINI_API_KEY:
        async with genai.Client(api_key=GEMINI_API_KEY).aio as client:
            vectors: list[list[float]] = []
            if query_count:
                query_response = await client.models.embed_content(
                    model=GEMINI_EMBEDDING_MODEL,
                    contents=texts[:query_count],
                    config=types.EmbedContentConfig(task_type="RETRIEVAL_QUERY"),
                )
                vectors.extend(_extract_gemini_embeddings(query_response, query_count))
            document_texts = texts[query_count:]
            if document_texts:
                document_response = await client.models.embed_content(
                    model=GEMINI_EMBEDDING_MODEL,
                    contents=document_texts,
                    config=types.EmbedContentConfig(task_type="RETRIEVAL_DOCUMENT"),
                )
                vectors.extend(_extract_gemini_embeddings(document_response, len(document_texts)))
        return vectors

    url = f"https://router.huggingface.co/hf-inference/models/{quote(HF_MODEL, safe='/')}"
    headers = {"Authorization": f"Bearer {HF_TOKEN}"} if HF_TOKEN else {}
    async with httpx.AsyncClient(timeout=60) as client:
        response = await client.post(url, headers=headers, json={
            "inputs": texts,
            "options": {"wait_for_model": True},
        })
    if response.is_error:
        detail = response.text[:500]
        raise httpx.HTTPStatusError(
            f"Hugging Face embedding request failed ({response.status_code}): {detail}",
            request=response.request,
            response=response,
        )
    try:
        return _extract_embeddings(response.json(), len(texts))
    except (ValueError, TypeError, IndexError) as error:
        raise ValueError(f"Unable to parse Hugging Face embedding response: {error}") from error


async def retrieve_evidence(query: str, limit: int = 5) -> list[dict]:
    lowered_query = query.casefold()
    matched_services = {
        service["id"] for service in SERVICES
        if service["id"] in lowered_query or service["id"].replace("-", " ") in lowered_query
    }
    if "payment" in lowered_query:
        matched_services.add("payments")
    if "order" in lowered_query:
        matched_services.update({"orders", "checkout"})
    relevant_documents = [
        item for item in DOCUMENTS
        if item["service_id"] in matched_services
        or any(word in lowered_query for word in item["title"].casefold().split() if len(word) > 4)
    ]
    relevant_incidents = [
        item for item in INCIDENTS
        if item["status"] == "RESOLVED"
        and (not matched_services or item["service"] in matched_services)
    ]
    candidates = [
        {
            "id": item["id"], "title": item["title"], "type": item["type"],
            "content": item["content"], "url": item["url"],
        }
        for item in (relevant_documents + [doc for doc in DOCUMENTS if doc not in relevant_documents][:8])
    ] + [
        {
            "id": item["id"], "title": item["title"], "type": "INCIDENT",
            "content": f"{item['root_cause']}. {item['summary']}", "url": None,
        }
        for item in relevant_incidents[:10]
    ]
    candidates = candidates[:24]
    uncached = [item for item in candidates if item["id"] not in _evidence_embeddings]
    vectors = await embed_texts([query] + [item["content"] for item in uncached], query_count=1)
    query_vector = vectors[0]
    for item, vector in zip(uncached, vectors[1:]):
        _evidence_embeddings[item["id"]] = vector
    ranked = sorted(
        (
            {
                **item,
                "score": round(_cosine_similarity(query_vector, _evidence_embeddings[item["id"]]), 4),
            }
            for item in candidates
        ),
        key=lambda item: item["score"],
        reverse=True,
    )
    return ranked[:limit]


async def generate_answer(query: str, context: dict, evidence: list[dict]) -> str:
    if not (AZURE_ENDPOINT and AZURE_API_KEY and AZURE_DEPLOYMENT):
        raise RuntimeError("Azure OpenAI is not configured. Check the Azure settings in backend/.env.")
    url = (
        f"{AZURE_ENDPOINT}/openai/deployments/{quote(AZURE_DEPLOYMENT, safe='')}"
        f"/chat/completions?api-version={quote(AZURE_API_VERSION, safe='')}"
    )
    system_prompt = (
        "You are an enterprise SRE incident copilot. Answer in the same language as the user "
        "(English, Hindi, or Hinglish). Ground every claim in the supplied graph and evidence. "
        "State uncertainty clearly; do not invent telemetry or actions. Explain likely cause, "
        "blast radius, relevant historical evidence, and a safe next step. The backend enforces "
        "human approval before any remediation can execute."
    )
    user_context = {
        "question": query,
        "service_graph_context": context,
        "retrieved_evidence": [
            {key: item[key] for key in ("id", "title", "type", "content", "score")}
            for item in evidence
        ],
    }
    async with httpx.AsyncClient(timeout=60) as client:
        response = await client.post(
            url,
            headers={"api-key": AZURE_API_KEY, "Content-Type": "application/json"},
            json={
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": str(user_context)},
                ],
                "temperature": 0.2,
                "max_tokens": 700,
            },
        )
    if response.is_error:
        detail = response.text[:500]
        raise httpx.HTTPStatusError(
            f"Azure OpenAI generation failed ({response.status_code}): {detail}",
            request=response.request,
            response=response,
        )
    try:
        return response.json()["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as error:
        raise ValueError(f"Unable to parse Azure OpenAI response: {error}") from error


def topology() -> dict:
    services = [
        {**service, "kind": "Service", "position": {"x": 260 + (index % 5) * 225, "y": 55 + (index // 5) * 135}}
        for index, service in enumerate(SERVICES)
    ]
    databases = [
        {**database, "kind": "Database", "status": "healthy", "position": {"x": 280 + index * 330, "y": 770}}
        for index, database in enumerate(DATABASES)
    ]
    nodes = services + databases
    statuses = [service["status"] for service in SERVICES]
    return {
        "nodes": nodes,
        "edges": graph_edges(),
        "summary": {
            "total": len(nodes),
            "healthy": sum(status == "healthy" for status in statuses) + len(DATABASES),
            "degraded": sum(status == "degraded" for status in statuses),
        },
    }
