import { Outlet, useLocation } from 'react-router-dom';
import { Sidebar } from './Sidebar';
import { TopNav } from './TopNav';
import { GlobalSearchDialog } from './GlobalSearchDialog';
import { useRealtimeEvents } from '@/hooks/useRealtimeEvents';

export function DashboardLayout() {
  useRealtimeEvents();
  const location = useLocation();

  return (
    <div className="flex h-screen w-full overflow-hidden bg-background text-foreground">
      <Sidebar />
      <div className="flex min-w-0 flex-1 flex-col overflow-hidden">
        <TopNav />
        <main className="flex-1 overflow-y-auto p-5 sm:p-7">
          <div key={location.pathname} className="nexus-page-enter mx-auto max-w-[1400px]">
            <Outlet />
          </div>
        </main>
      </div>
      <GlobalSearchDialog />
    </div>
  );
}
