import { useEffect, useRef } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { env } from '@/lib/env';
import { useAuthStore } from '@/store/authStore';
import { useUiStore } from '@/store/uiStore';
import { apiClient } from '@/services/apiClient';
import { OpenApiRealtimeEvent } from '@/types/openapi';

export function useRealtimeEvents() {
  const queryClient = useQueryClient();
  const session = useAuthStore((s) => s.session);
  const addToast = useUiStore((s) => s.addToast);
  const lastSeenTimestampRef = useRef<string | null>(null);

  useEffect(() => {
    if (!session?.accessToken) {
      return;
    }

    let closed = false;
    let ws: WebSocket | null = null;
    let reconnectTimer: number | undefined;

    const handleEvent = (evt: OpenApiRealtimeEvent) => {
      if (evt.timestamp) {
        lastSeenTimestampRef.current = evt.timestamp;
      }
      if (evt.type === 'server.updated') {
        queryClient.invalidateQueries({ queryKey: ['servers'] });
        queryClient.invalidateQueries({ queryKey: ['dashboard'] });
      } else if (evt.type === 'execution.updated') {
        queryClient.invalidateQueries({ queryKey: ['executions'] });
        queryClient.invalidateQueries({ queryKey: ['dashboard'] });
      } else if (evt.type === 'approval.created' || evt.type === 'approval.decided') {
        queryClient.invalidateQueries({ queryKey: ['approvals'] });
        queryClient.invalidateQueries({ queryKey: ['dashboard'] });
        if (evt.type === 'approval.created') {
          addToast({ title: 'New governance approval request', variant: 'warning' });
        }
      } else if (evt.type === 'workflow.run_updated') {
        queryClient.invalidateQueries({ queryKey: ['workflows'] });
      }
    };

    const recoverMissed = async () => {
      try {
        const { data } = await apiClient.get<{ events: OpenApiRealtimeEvent[] }>('/events/missed', {
          params: lastSeenTimestampRef.current ? { since: lastSeenTimestampRef.current } : undefined,
        });
        for (const ev of data.events ?? []) {
          handleEvent(ev);
        }
      } catch {
        // Ignore transient recovery failures while backend starts
      }
    };

    const connect = () => {
      if (closed) return;
      const wsBase = env.wsBaseUrl.replace(/\/$/, '');
      const url = `${wsBase}/ws/events?token=${encodeURIComponent(session.accessToken)}`;
      ws = new WebSocket(url);

      ws.onopen = () => {
        recoverMissed();
      };

      ws.onmessage = (msg) => {
        try {
          const parsed = JSON.parse(String(msg.data)) as OpenApiRealtimeEvent;
          handleEvent(parsed);
        } catch {
          // Ignore non-JSON heartbeat frames
        }
      };

      ws.onclose = () => {
        if (!closed) {
          reconnectTimer = window.setTimeout(connect, 4000);
        }
      };
    };

    connect();
    return () => {
      closed = true;
      if (reconnectTimer) window.clearTimeout(reconnectTimer);
      ws?.close();
    };
  }, [session?.accessToken, queryClient, addToast]);
}
