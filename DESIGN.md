---
name: MCP Nexus
description: Copperplate Dispatch — warm parchment workspace framed by a deep espresso navigation rail, brushed copper primary actions, and verdigris connected states.
colors:
  copper-primary: "#b95627"
  copper-primary-dark: "#df7944"
  parchment-ground: "#f7f4ee"
  ivory-card: "#fffdf9"
  espresso-rail: "#1d1816"
  espresso-ink: "#1d1816"
  verdigris-connected: "#176d5d"
  verdigris-tint: "#e3f2ee"
  ochre-warning: "#c77d24"
  oxblood-danger: "#c12b1f"
  linen-border: "#ded6c8"
typography:
  display:
    fontFamily: "Schibsted Grotesk, ui-sans-serif, system-ui, sans-serif"
    fontSize: "1.875rem"
    fontWeight: 700
    lineHeight: 1.2
    letterSpacing: "-0.025em"
  headline:
    fontFamily: "Schibsted Grotesk, ui-sans-serif, system-ui, sans-serif"
    fontSize: "1.25rem"
    fontWeight: 600
    lineHeight: 1.3
    letterSpacing: "-0.02em"
  body:
    fontFamily: "Public Sans, ui-sans-serif, system-ui, sans-serif"
    fontSize: "0.875rem"
    fontWeight: 400
    lineHeight: 1.5
    letterSpacing: "0em"
  mono:
    fontFamily: "JetBrains Mono, ui-monospace, monospace"
    fontSize: "0.75rem"
    fontWeight: 500
    lineHeight: 1.4
rounded:
  sm: "8px"
  md: "10px"
  lg: "12px"
spacing:
  sm: "8px"
  md: "16px"
  lg: "24px"
components:
  button-primary:
    backgroundColor: "{colors.copper-primary}"
    textColor: "{colors.ivory-card}"
    rounded: "{rounded.sm}"
    padding: "6px 12px"
    height: "32px"
  button-primary-hover:
    backgroundColor: "#a54a1f"
  card-surface:
    backgroundColor: "{colors.ivory-card}"
    textColor: "{colors.espresso-ink}"
    rounded: "{rounded.lg}"
    padding: "20px"
---

## Overview

**Creative North Star: "Copperplate Dispatch"**

MCP Nexus is structured as a warm editorial workbench rather than a dark generic SaaS dashboard. A deep espresso navigation rail anchors the workspace on the left while warm alabaster parchment opens on the right so status, permissions, and connected developer apps remain legible without visual noise.

**Key Characteristics:**
- Daylight-first warm alabaster parchment canvas paired with an always-dark espresso navigation rail and a matching warm espresso dark theme.
- Brushed copper (`#b95627`) reserved exclusively for primary actions and active rail focus; verdigris (`#176d5d`) owns connected and live states.
- Role-adaptive workspace disclosure: developers start on the simplified 5-link sidebar and **My MCP Apps** conduit view.

## Colors

**The One Semantic Rule.** Copper signals an action the user can take (`Continue with Google`, `Authorize Jira`, active navigation dot); verdigris strictly confirms live or per-user connected health.

- **Parchment Ground (`#f7f4ee`):** Primary viewport background (`hsl(39 32% 95%)`).
- **Ivory Sheet (`#fffdf9`):** Card and form container surface (`hsl(40 50% 99%)`) bordered by `1px solid #ded6c8`.
- **Espresso Rail (`#1d1816`):** Persistent navigation rail and dark gateway endpoint footer.
- **Brushed Copper (`#b95627`):** Primary CTA fills, focus rings, and active indicator accents.
- **Verdigris (`#176d5d` / `#e3f2ee`):** Connected OAuth status pills, live gateway badge, and completed conduit steps.

## Typography

- **Display & Headings (`Schibsted Grotesk`):** Bold tight tracking (`-0.025em`) for page titles, auth hero headline, and card names.
- **UI Body (`Public Sans`):** Calm, readable copy across descriptions, tables, and form labels (`12px–14px`), using `tabular-nums` for tool counts and latency readouts.
- **Monospace (`JetBrains Mono`):** Used strictly for `/mcp` URLs, connected emails, tool identifiers, and JSON schemas—never as decoration.

## Layout

- **Application Shell:** `224px` (collapsible to `56px`) fixed espresso rail (`bg-rail`) alongside a `48px` card header (`TopNav`) and scrollable `1400px` max-width main region with `20px–28px` breathing room.
- **Auth Split:** Desktop `12`-column asymmetric split (`5` columns espresso summary panel + `7` columns centered ivory login sheet on parchment), collapsing cleanly on mobile viewports.

## Elevation & Depth

- **Flat Border Discipline:** Containers declare elevation via `1px solid hsl(var(--border))` rather than heavy drop shadows. Hover states lift only the inner `.nexus-card-surface` (`-2px`, `180ms cubic-bezier(0.16, 1, 0.3, 1)`) while keeping the bordered frame fixed.
- **Motion Budget:** Page transitions enter via `.nexus-page-enter` (`220ms`), app cards stagger up to `180ms`, and the 3-step Connection Conduit uses `.nexus-conduit-line`—all gracefully reduced under `prefers-reduced-motion`.

## Shapes

- Cards and banners use `12px` (`rounded-xl`); buttons, inputs, and inner nav pills use `8px` (`rounded-lg` / `rounded-md`); status badges use subtle `4px` chips or compact pills.

## Components

- **Primary Button (`button-primary`):** Solid copper background, crisp ivory text, subtle press scale (`0.985`).
- **Connection Conduit Banner:** 3-step horizontal state bar showing admin-listed apps, personal OAuth progress, and unified `/mcp` availability.
- **Workspace App Card:** Fixed frame with `.nexus-card-surface` hover lift, provider indicator, connected email chip, and direct action buttons (`Authorize`, `Use Tools`, `Ask AI`).

## Do's and Don'ts

### Do:
- **Do** keep developers on the simplified sidebar and **My MCP Apps** view by default, with full infrastructure views one toggle away.
- **Do** pair light-mode warning and error callouts with dark accessible text (`text-amber-700 dark:text-amber-300`, `text-rose-700 dark:text-rose-300`).
- **Do** keep animation durations crisp (`150ms–260ms`) and respect `prefers-reduced-motion`.

### Don't:
- **Don't** introduce cold indigo/purple-on-slate AI template gradients, neon glows, or decorative one-sided card border stripes.
- **Don't** expose server edit/toggle controls or shared admin credentials in developer views.
