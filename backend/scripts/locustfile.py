"""Locust load-testing profile for MCP Nexus management APIs and gateway workflows.

Run against a live API server:
  locust -f backend/scripts/locustfile.py --host http://127.0.0.1:8000 --headless -u 20 -r 5 -t 30s
"""

from locust import HttpUser, between, task


class McpNexusOperatorUser(HttpUser):
    wait_time = between(0.2, 1.0)
    token: str = ""
    server_id: str = ""
    tool_id: str = ""

    def on_start(self) -> None:
        res = self.client.post(
            "/api/v1/auth/dev-token",
            json={"email": "admin@mcpnexus.dev", "role": "administrator"},
        )
        if res.status_code == 200:
            self.token = res.json()["accessToken"]
        headers = {"Authorization": f"Bearer {self.token}"} if self.token else {}
        tools = self.client.get("/api/v1/tools", headers=headers)
        if tools.status_code == 200 and tools.json():
            first = tools.json()[0]
            self.tool_id = first["id"]
            self.server_id = first["serverId"]

    @task(3)
    def list_tools(self) -> None:
        self.client.get("/api/v1/tools", headers={"Authorization": f"Bearer {self.token}"})

    @task(2)
    def semantic_tool_search(self) -> None:
        self.client.get(
            "/api/v1/tools/semantic-search",
            params={"query": "inspect postgres tables and logs", "mode": "hybrid", "topK": 5},
            headers={"Authorization": f"Bearer {self.token}"},
        )

    @task(2)
    def read_analytics_and_metrics(self) -> None:
        self.client.get("/api/v1/analytics", headers={"Authorization": f"Bearer {self.token}"})
        self.client.get("/metrics")

    @task(1)
    def execute_readonly_tool(self) -> None:
        if self.server_id and self.tool_id:
            self.client.post(
                "/api/v1/tools/execute",
                json={
                    "serverId": self.server_id,
                    "toolId": self.tool_id,
                    "arguments": {},
                    "source": "playground",
                },
                headers={"Authorization": f"Bearer {self.token}"},
            )
