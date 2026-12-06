export type TimeRange = '1h' | '6h' | '24h' | '7d' | '30d';

export interface PaginatedResponse<T> {
  items: T[];
  total: number;
  page: number;
  pageSize: number;
  totalPages: number;
}

export interface ApiError {
  code: string;
  message: string;
  details?: Record<string, unknown>;
  requestId?: string;
}

export type RiskLevel = 'low' | 'medium' | 'high' | 'critical';
export type OperationType = 'read' | 'write' | 'destructive';

export interface NotificationItem {
  id: string;
  title: string;
  message: string;
  severity: 'info' | 'warning' | 'error' | 'success';
  timestamp: string;
  read: boolean;
  link?: string;
}
