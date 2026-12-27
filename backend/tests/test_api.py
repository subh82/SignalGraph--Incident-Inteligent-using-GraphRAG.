import unittest

import httpx

from app.main import app


class IncidentApiTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
        )

    async def asyncTearDown(self):
        await self.client.aclose()

    async def test_blast_radius_traverses_multiple_service_hops(self):
        response = await self.client.get("/api/v1/graph/blast-radius/payments")

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["source"], "payments")
        self.assertIn("checkout", body["impacted_nodes"])
        self.assertIn("orders", body["impacted_nodes"])
        self.assertIn("notify-svc", body["impacted_nodes"])

    async def test_dashboard_metrics_apply_service_and_team_filters(self):
        payments = await self.client.get(
            "/api/v1/dashboard/metrics?service=payments&team=Payments",
        )
        commerce = await self.client.get(
            "/api/v1/dashboard/metrics?team=Commerce",
        )

        self.assertEqual(payments.status_code, 200)
        self.assertEqual(payments.json()["active_incidents"], 1)
        self.assertEqual(payments.json()["severity_breakdown"]["SEV-1"], 1)
        self.assertEqual(commerce.json()["active_incidents"], 3)

    async def test_acknowledgement_updates_incident_and_timeline(self):
        response = await self.client.post(
            "/api/v1/incidents/INC-2291/ack",
            json={"engineer_id": "@test-engineer"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["incident"]["status"], "ACKNOWLEDGED")
        self.assertEqual(response.json()["incident"]["acknowledged_by"], "@test-engineer")
        self.assertEqual(response.json()["event"]["actor"], "@test-engineer")

    async def test_remediation_requires_approval_and_rejection_is_terminal(self):
        proposed = await self.client.post(
            "/api/v1/remediation/propose",
            json={
                "incident_id": "INC-2291",
                "action_type": "ROLLBACK",
                "target_service": "payments",
            },
        )
        self.assertEqual(proposed.status_code, 200)
        action = proposed.json()
        self.assertEqual(action["status"], "PENDING_APPROVAL")
        self.assertTrue(action["requires_approval"])

        rejected = await self.client.post(
            f"/api/v1/remediation/{action['id']}/reject",
            json={"rejected_by": "@test-engineer", "comment": "Hold"},
        )
        self.assertEqual(rejected.status_code, 200)
        self.assertEqual(rejected.json()["status"], "REJECTED")

        second_decision = await self.client.post(
            f"/api/v1/remediation/{action['id']}/approve",
            json={"approved_by": "@test-engineer"},
        )
        self.assertEqual(second_decision.status_code, 409)

    async def test_approved_remediation_is_only_simulated(self):
        proposed = await self.client.post(
            "/api/v1/remediation/propose",
            json={
                "incident_id": "INC-2291",
                "action_type": "ROLLBACK",
                "target_service": "payments",
            },
        )
        action_id = proposed.json()["id"]

        approved = await self.client.post(
            f"/api/v1/remediation/{action_id}/approve",
            json={"approved_by": "@test-engineer", "comment": "Approved"},
        )

        self.assertEqual(approved.status_code, 200)
        self.assertEqual(approved.json()["status"], "APPROVED_SIMULATED")
        self.assertIn("no production systems were changed", approved.json()["execution"])


if __name__ == "__main__":
    unittest.main()
