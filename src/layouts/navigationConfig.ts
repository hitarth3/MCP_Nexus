import {
  Activity,
  BarChart3,
  BookOpen,
  Bot,
  CheckSquare,
  Compass,
  Database,
  FileText,
  GitBranch,
  History,
  LayoutDashboard,
  LayoutGrid,
  MessageSquareCode,
  PlaySquare,
  Radio,
  Server,
  Settings,
  ShieldAlert,
  Wrench,
} from 'lucide-react';
import type { LucideIcon } from 'lucide-react';

export interface NavItem {
  label: string;
  path: string;
  icon: LucideIcon;
  badgeCount?: number;
}

export interface NavGroup {
  title: string;
  items: NavItem[];
}

export const NAV_GROUPS: NavGroup[] = [
  {
    title: 'Overview',
    items: [
      { label: 'My MCP Apps', path: '/my-apps', icon: LayoutGrid },
      { label: 'Dashboard', path: '/dashboard', icon: LayoutDashboard },
    ],
  },
  {
    title: 'MCP Infrastructure',
    items: [
      { label: 'MCP Servers', path: '/servers', icon: Server },
      { label: 'Server Registry', path: '/registry', icon: Compass },
      { label: 'Tool Explorer', path: '/tools', icon: Wrench },
      { label: 'Resources', path: '/resources', icon: Database },
      { label: 'Prompts', path: '/prompts', icon: MessageSquareCode },
      { label: 'MCP Playground', path: '/playground', icon: PlaySquare },
      { label: 'Protocol Inspector', path: '/inspector', icon: Radio },
    ],
  },
  {
    title: 'AI Orchestration',
    items: [
      { label: 'Workflows', path: '/workflows', icon: GitBranch },
      { label: 'AI Assistant', path: '/assistant', icon: Bot },
    ],
  },
  {
    title: 'Governance',
    items: [
      { label: 'Execution History', path: '/executions', icon: History },
      { label: 'Approvals', path: '/approvals', icon: CheckSquare },
      { label: 'Security Center', path: '/security', icon: ShieldAlert },
      { label: 'Analytics', path: '/analytics', icon: BarChart3 },
      { label: 'Audit Logs', path: '/audit-logs', icon: FileText },
    ],
  },
  {
    title: 'Administration',
    items: [{ label: 'Settings', path: '/settings', icon: Settings }],
  },
];

export const DEVELOPER_NAV_GROUPS: NavGroup[] = [
  {
    title: 'Workspace',
    items: [
      { label: 'My MCP Apps', path: '/my-apps', icon: LayoutGrid },
      { label: 'AI Assistant', path: '/assistant', icon: Bot },
      { label: 'Try Tools', path: '/playground', icon: PlaySquare },
      { label: 'Workflows', path: '/workflows', icon: GitBranch },
    ],
  },
  {
    title: 'Account',
    items: [{ label: 'Settings', path: '/settings', icon: Settings }],
  },
];

export const ROUTE_TITLES: Record<string, string> = {
  '/my-apps': 'My MCP Apps',
  '/dashboard': 'Dashboard',
  '/servers': 'MCP Servers',
  '/registry': 'Server Registry',
  '/tools': 'Tool Explorer',
  '/resources': 'Resources',
  '/prompts': 'Prompts',
  '/playground': 'MCP Playground',
  '/inspector': 'Protocol Inspector',
  '/workflows': 'Workflows',
  '/assistant': 'AI Assistant',
  '/executions': 'Execution History',
  '/approvals': 'Approvals',
  '/security': 'Security Center',
  '/analytics': 'Analytics',
  '/audit-logs': 'Audit Logs',
  '/settings': 'Settings',
  '/unauthorized': 'Unauthorized',
};

export { Activity, BookOpen };
