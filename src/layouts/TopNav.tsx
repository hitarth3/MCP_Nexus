import { Fragment } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import {
  Bell,
  CheckCheck,
  ChevronRight,
  LogOut,
  Menu,
  Moon,
  Search,
  Sun,
  User as UserIcon,
} from 'lucide-react';
import { useUiStore } from '@/store/uiStore';
import { useAuthStore } from '@/store/authStore';
import { formatRelativeTime } from '@/lib/formatters';
import { ROUTE_TITLES } from './navigationConfig';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu';

export function TopNav() {
  const location = useLocation();
  const navigate = useNavigate();
  const theme = useUiStore((s) => s.theme);
  const toggleTheme = useUiStore((s) => s.toggleTheme);
  const setMobileNavOpen = useUiStore((s) => s.setMobileNavOpen);
  const setGlobalSearchOpen = useUiStore((s) => s.setGlobalSearchOpen);
  const notifications = useUiStore((s) => s.notifications);
  const markAllNotificationsRead = useUiStore((s) => s.markAllNotificationsRead);

  const user = useAuthStore((s) => s.session?.user);
  const logout = useAuthStore((s) => s.logout);

  const unreadCount = notifications.filter((n) => !n.read).length;

  const segments = location.pathname.split('/').filter(Boolean);
  const breadcrumbs = segments.map((seg, idx) => {
    const path = `/${segments.slice(0, idx + 1).join('/')}`;
    return {
      label: ROUTE_TITLES[path] ?? seg,
      path,
    };
  });

  return (
    <header className="flex h-12 shrink-0 items-center justify-between gap-3 border-b border-border bg-card px-3 sm:px-5">
      <div className="flex items-center gap-2.5 min-w-0">
        <Button
          variant="ghost"
          size="icon"
          className="lg:hidden"
          onClick={() => setMobileNavOpen(true)}
          aria-label="Open menu"
        >
          <Menu className="h-4 w-4" />
        </Button>

        <nav className="flex items-center gap-1.5 text-xs text-muted-foreground min-w-0" aria-label="Breadcrumb">
          <Link to="/dashboard" className="hover:text-foreground hidden sm:inline">
            Nexus
          </Link>
          {breadcrumbs.map((crumb, idx) => (
            <Fragment key={crumb.path}>
              <ChevronRight className="h-3.5 w-3.5 hidden sm:inline shrink-0" />
              {idx === breadcrumbs.length - 1 ? (
                <span className="truncate font-medium text-foreground">{crumb.label}</span>
              ) : (
                <Link to={crumb.path} className="truncate hover:text-foreground">
                  {crumb.label}
                </Link>
              )}
            </Fragment>
          ))}
        </nav>
      </div>

      <div className="flex items-center gap-2 shrink-0">
        <button
          onClick={() => setGlobalSearchOpen(true)}
          className="hidden md:flex h-7 w-56 items-center justify-between rounded-md border border-border bg-background px-2.5 text-xs text-muted-foreground hover:border-primary/40 hover:text-foreground transition-colors"
        >
          <span className="flex items-center gap-1.5">
            <Search className="h-3.5 w-3.5" />
            Search servers, tools, routes...
          </span>
          <kbd className="rounded border border-border bg-secondary px-1 text-[10px]">⌘K</kbd>
        </button>

        <Button
          variant="ghost"
          size="icon"
          className="md:hidden"
          onClick={() => setGlobalSearchOpen(true)}
          aria-label="Global search"
        >
          <Search className="h-4 w-4" />
        </Button>

        <Badge variant="success" className="hidden sm:inline-flex">
          <span className="h-1.5 w-1.5 rounded-full bg-verdigris" />
          Gateway Online
        </Badge>

        <Button variant="ghost" size="icon" onClick={toggleTheme} aria-label="Toggle theme" title="Toggle theme">
          {theme === 'dark' ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
        </Button>

        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button variant="ghost" size="icon" className="relative" aria-label="Notifications">
              <Bell className="h-4 w-4" />
              {unreadCount > 0 && (
                <span className="absolute right-1.5 top-1.5 h-2 w-2 rounded-full bg-primary" />
              )}
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end" className="w-80 p-0">
            <div className="flex items-center justify-between border-b border-border px-3 py-2">
              <span className="text-xs font-semibold">Notifications</span>
              <button
                onClick={markAllNotificationsRead}
                className="inline-flex items-center gap-1 text-[11px] text-primary hover:underline"
              >
                <CheckCheck className="h-3 w-3" />
                Mark all read
              </button>
            </div>
            <div className="max-h-72 overflow-y-auto divide-y divide-border">
              {notifications.map((n) => (
                <button
                  key={n.id}
                  onClick={() => n.link && navigate(n.link)}
                  className="w-full text-left px-3 py-2.5 hover:bg-accent/60 transition-colors"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-medium text-foreground">{n.title}</span>
                    {!n.read && <span className="h-1.5 w-1.5 rounded-full bg-primary shrink-0" />}
                  </div>
                  <p className="mt-0.5 text-[11px] text-muted-foreground">{n.message}</p>
                  <span className="mt-1 block text-[10px] text-muted-foreground">{formatRelativeTime(n.timestamp)}</span>
                </button>
              ))}
            </div>
          </DropdownMenuContent>
        </DropdownMenu>

        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <button className="flex items-center gap-2 rounded-md border border-border bg-secondary/50 px-2 py-1 text-left hover:bg-accent transition-colors">
              <div className="flex h-5 w-5 items-center justify-center rounded-full bg-primary/15 text-primary">
                <UserIcon className="h-3 w-3" />
              </div>
              <div className="hidden sm:flex flex-col leading-none">
                <span className="text-xs font-medium text-foreground">{user?.name ?? 'Guest'}</span>
                <span className="text-[10px] capitalize text-muted-foreground">{user?.role ?? 'viewer'}</span>
              </div>
            </button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end" className="w-56">
            <DropdownMenuLabel>
              <div className="text-xs font-medium text-foreground">{user?.email}</div>
              <div className="text-[10px] text-muted-foreground">{user?.organization} · {user?.workspace}</div>
            </DropdownMenuLabel>
            <DropdownMenuSeparator />
            <DropdownMenuItem onClick={() => navigate('/settings')}>Settings</DropdownMenuItem>
            <DropdownMenuItem
              onClick={() => {
                logout();
                navigate('/login');
              }}
              className="text-rose-400 focus:text-rose-400"
            >
              <LogOut className="h-3.5 w-3.5" />
              Sign out
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
      </div>
    </header>
  );
}
