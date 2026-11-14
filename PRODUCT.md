# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

- **Developers (primary everyday users):** Connect their own personal Google or Atlassian (Jira) accounts in one click, discover authorized tools, test in Playground, run AI Assistant or workflows, and connect their IDE via one `/mcp` gateway endpoint without touching server configuration or shared admin credentials.
- **Workspace Administrators (setup & governance):** Register and configure MCP servers once (shared credentials or per-user OAuth), configure Workspace OAuth Apps (Google, Atlassian/Jira) once, define RBAC & approval policies, and monitor health, audit logs, and analytics.

## Product Purpose

MCP Nexus is a unified MCP control plane and developer workspace that turns multiple separate MCP servers (`Gmail`, `Jira Cloud`, `PostgreSQL`, `GitHub`, `Monitoring`, `Analytics`, `Filesystem`, `REST API`) into one governed platform—eliminating per-laptop config sprawl, shared inbox credential leaks, and LLM tool overload.

## Positioning

Instead of dumping raw MCP server lists and admin tokens on every developer, MCP Nexus separates **Admin server governance** from **1-click per-user OAuth connection (`My MCP Apps`)** and serves all authorized tools through one namespaced `/mcp` gateway with Hybrid RAG search (Pinecone + BM25), LangGraph HITL approvals, and DAG workflows.

## Operating Context

- Desktop-first engineering & developer operations web app (`http://localhost:5173`), connected live to FastAPI (`:8000`) + MongoDB + Pinecone + Redis.
- High-trust utility surface (`Operate` mode): users return daily to authorize apps, inspect schemas, approve sensitive actions, run tools/agents, and copy `/mcp` connection details cleanly.

## Capabilities and Constraints

- Existing React 18 + Vite + Tailwind + shadcn/Radix + React Router + TanStack Query + Zustand + Recharts + `@xyflow/react` stack and Vitest integration suite (`src/test/pages.test.tsx`) must remain unbroken and passing.
- Per-user OAuth flows (`/auth/google/callback`, `/auth/atlassian/callback`) and RBAC rules (`developer` cannot edit/toggle/delete servers) must preserve full API contracts.
- Reorganize & simplify UI across the shared shell (Sidebar, TopNav, AuthLayout), Login, Developer Hub (`My MCP Apps`), Dashboard, Servers, Playground, and Settings without sacrificing admin functionality.

## Brand Commitments

- Name: **MCP Nexus** (existing SVG mark in `src/assets/Logo.tsx` can evolve in the new palette while retaining the Nexus identity).
- Explicit aesthetic requirement from user: **No AI slop (no generic indigo-on-dark-slate template aesthetic)**, a distinct/fresh color palette, purposeful animations, and noticeably simpler UI for all users.

## Evidence on Hand

- Live MCP servers synced: `Gmail` (`per_user_oauth` / `google`, 19 tools) and `Jira Cloud` (`per_user_oauth` / `atlassian`, 6 tools), plus built-in test/eval MCP servers (`postgres`, `github`, `filesystem`, `monitoring`, `analytics`, `rest_api`).

## Product Principles

1. **Zero credential sharing, zero friction:** Developers connect their own accounts in one click and never touch admin keys or raw server configs.
2. **Progressive disclosure by role:** Developers see plain-English app cards and direct actions first; infrastructure diagnostics and governance stay organized for Admins.
3. **Calm precision over generic dashboard bloat:** Distinct palette, crisp typographic hierarchy, and purposeful state transitions make complex operations effortless to scan.
