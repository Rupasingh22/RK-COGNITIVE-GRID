import { useCallback, useEffect, useRef, useState } from 'react';
import {
  Activity,
  Bell,
  CheckCheck,
  Radio,
  RefreshCw,
  ShieldAlert,
} from 'lucide-react';
import { Badge } from '../components/ui/Badge';
import { Button } from '../components/ui/Button';
import { Card } from '../components/ui/Card';
import {
  API_BASE_URL,
  fetchDeadLetters,
  fetchEventHistory,
  fetchEventOutbox,
  fetchEventStats,
  fetchEventSubscriptions,
  fetchNotifications,
  markAllNotificationsRead,
  markNotificationRead,
  publishEventOutbox,
  retryDomainEvent,
  updateEventSubscriptions,
} from '../lib/api';
import type {
  DeadLetterItem,
  DomainEventItem,
  EventNotificationItem,
  EventStatsResponse,
  EventSubscriptionItem,
  OutboxEventItem,
} from '../types/api';

type TabId = 'stream' | 'notifications' | 'reliability' | 'subscriptions';

const CATEGORIES = [
  'ingestion',
  'processing',
  'distributed',
  'knowledge_graph',
  'search',
  'rag',
  'multimodal',
];

export function RealTimeIntelligencePage() {
  const [tab, setTab] = useState<TabId>('stream');
  const [wsConnected, setWsConnected] = useState(false);
  const [stats, setStats] = useState<EventStatsResponse | null>(null);
  const [events, setEvents] = useState<DomainEventItem[]>([]);
  const [outbox, setOutbox] = useState<OutboxEventItem[]>([]);
  const [deadLetters, setDeadLetters] = useState<DeadLetterItem[]>([]);
  const [notifications, setNotifications] = useState<EventNotificationItem[]>([]);
  const [subs, setSubs] = useState<EventSubscriptionItem | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const seenIdsRef = useRef<Set<string>>(new Set());

  const loadAll = useCallback(async () => {
    setError(null);
    try {
      const [st, hist, obx, dlq, notifs, sub] = await Promise.all([
        fetchEventStats(),
        fetchEventHistory(),
        fetchEventOutbox(),
        fetchDeadLetters(),
        fetchNotifications(),
        fetchEventSubscriptions(),
      ]);
      setStats(st);
      setEvents(hist);
      setOutbox(obx);
      setDeadLetters(dlq);
      setNotifications(notifs);
      setSubs(sub);
      seenIdsRef.current = new Set(hist.map((e) => e.event_id));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load real-time event data.');
    }
  }, []);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  // Real workspace-scoped WebSocket with graceful fallback to HTTP refresh
  useEffect(() => {
    const wsUrl = API_BASE_URL.replace(/^http/, 'ws') + '/api/v1/events/ws';
    let ws: WebSocket | null = null;
    try {
      ws = new WebSocket(wsUrl);
      ws.onopen = () => setWsConnected(true);
      ws.onclose = () => setWsConnected(false);
      ws.onerror = () => setWsConnected(false);
      ws.onmessage = (evt) => {
        try {
          const data = JSON.parse(evt.data) as Partial<DomainEventItem> & { type?: string };
          if (data.type === 'heartbeat' || !data.event_id) return;
          if (seenIdsRef.current.has(data.event_id)) return;
          seenIdsRef.current.add(data.event_id);
          setEvents((prev) => [
            {
              event_id: data.event_id!,
              sequence_number: data.sequence_number ?? Date.now(),
              event_type: data.event_type ?? 'unknown',
              event_version: data.event_version ?? '1.0',
              aggregate_type: data.aggregate_type ?? 'unknown',
              aggregate_id: data.aggregate_id ?? '',
              correlation_id: data.correlation_id ?? null,
              payload_json: (data as { payload?: Record<string, unknown> }).payload ?? {},
              processing_status: 'published',
              occurred_at: data.occurred_at ?? new Date().toISOString(),
              published_at: new Date().toISOString(),
            },
            ...prev.slice(0, 49),
          ]);
        } catch {
          // ignore malformed frames
        }
      };
    } catch {
      setWsConnected(false);
    }
    return () => {
      if (ws) ws.close();
    };
  }, []);

  const handlePublishOutbox = async () => {
    try {
      const res = await publishEventOutbox();
      setNotice(`Outbox flush: ${res.published} published, ${res.failed} failed.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Outbox publish failed.');
    }
  };

  const handleRetryEvent = async (eventId: string) => {
    try {
      await retryDomainEvent(eventId);
      setNotice(`Retried event ${eventId}.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Retry failed.');
    }
  };

  const handleMarkRead = async (id: string) => {
    await markNotificationRead(id);
    await loadAll();
  };

  const handleMarkAllRead = async () => {
    await markAllNotificationsRead();
    await loadAll();
  };

  const toggleCategory = async (cat: string) => {
    if (!subs) return;
    const current = new Set(subs.enabled_categories_json);
    if (current.has(cat)) current.delete(cat);
    else current.add(cat);
    const updated = await updateEventSubscriptions({
      enabled_categories_json: Array.from(current),
      enabled_event_types_json: subs.enabled_event_types_json,
      notifications_enabled: subs.notifications_enabled,
      websocket_enabled: subs.websocket_enabled,
    });
    setSubs(updated);
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2 rounded-xl border border-slate-800 bg-obsidian-900 p-1">
          {([
            ['stream', 'Event Stream', Activity],
            ['notifications', 'Notifications', Bell],
            ['reliability', 'Outbox & DLQ', ShieldAlert],
            ['subscriptions', 'Subscriptions', Radio],
          ] as const).map(([id, label, Icon]) => (
            <button
              key={id}
              type="button"
              onClick={() => setTab(id)}
              className={`flex items-center gap-2 rounded-lg px-3.5 py-2 text-xs font-medium transition ${
                tab === id
                  ? 'border border-cyan-500/30 bg-gradient-to-r from-blue-600/30 to-cyan-500/20 text-cyan-200'
                  : 'text-slate-400 hover:text-white'
              }`}
            >
              <Icon className="h-3.5 w-3.5" />
              {label}
            </button>
          ))}
        </div>

        <div className="flex items-center gap-2">
          <Badge tone={wsConnected ? 'emerald' : 'amber'}>
            WS: {wsConnected ? 'Live' : 'Polling Fallback'}
          </Badge>
          <Button variant="secondary" onClick={loadAll}>
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh
          </Button>
        </div>
      </div>

      {error ? (
        <div className="rounded-xl border border-rose-500/40 bg-rose-950/30 px-4 py-3 text-sm text-rose-200">
          {error}
        </div>
      ) : null}
      {notice ? (
        <div className="rounded-xl border border-cyan-500/30 bg-cyan-950/25 px-4 py-3 text-sm text-cyan-200">
          {notice}
        </div>
      ) : null}

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-5">
        <Card>
          <p className="text-xs uppercase tracking-wider text-slate-400">Total Events</p>
          <p className="mt-2 text-2xl font-semibold text-white">{stats?.total_events ?? 0}</p>
        </Card>
        <Card>
          <p className="text-xs uppercase tracking-wider text-slate-400">Published</p>
          <p className="mt-2 text-2xl font-semibold text-emerald-300">
            {stats?.published_events ?? 0}
          </p>
        </Card>
        <Card>
          <p className="text-xs uppercase tracking-wider text-slate-400">Pending Outbox</p>
          <p className="mt-2 text-2xl font-semibold text-amber-300">{stats?.pending_outbox ?? 0}</p>
        </Card>
        <Card>
          <p className="text-xs uppercase tracking-wider text-slate-400">Dead Letters</p>
          <p className="mt-2 text-2xl font-semibold text-rose-300">
            {stats?.dead_letter_count ?? 0}
          </p>
        </Card>
        <Card>
          <p className="text-xs uppercase tracking-wider text-slate-400">Unread Alerts</p>
          <p className="mt-2 text-2xl font-semibold text-cyan-300">
            {stats?.unread_notifications ?? 0}
          </p>
        </Card>
      </div>

      {tab === 'stream' ? (
        <Card>
          <h3 className="text-sm font-semibold text-white">Live Domain Event Stream</h3>
          <div className="mt-3 divide-y divide-slate-800 text-xs">
            {events.length === 0 ? (
              <p className="py-8 text-center text-slate-500">
                No domain events recorded yet. Operations across phases will publish events here.
              </p>
            ) : (
              events.map((ev) => (
                <div key={ev.event_id} className="flex flex-wrap items-center justify-between gap-2 py-3">
                  <div>
                    <p className="font-mono text-cyan-300">{ev.event_type}</p>
                    <p className="text-slate-500">
                      {ev.aggregate_type}: {ev.aggregate_id} • corr:{' '}
                      {ev.correlation_id?.slice(0, 12) ?? '—'}
                    </p>
                  </div>
                  <div className="flex items-center gap-2">
                    <Badge tone={ev.processing_status === 'dead_letter' ? 'rose' : 'emerald'}>
                      {ev.processing_status}
                    </Badge>
                  </div>
                </div>
              ))
            )}
          </div>
        </Card>
      ) : null}

      {tab === 'notifications' ? (
        <Card>
          <div className="flex items-center justify-between pb-3">
            <h3 className="text-sm font-semibold text-white">Activity Notifications</h3>
            <Button variant="secondary" onClick={handleMarkAllRead}>
              <CheckCheck className="h-3.5 w-3.5" />
              Mark All Read
            </Button>
          </div>
          <div className="divide-y divide-slate-800 text-xs">
            {notifications.length === 0 ? (
              <p className="py-8 text-center text-slate-500">No notifications yet.</p>
            ) : (
              notifications.map((n) => (
                <div key={n.id} className="flex items-center justify-between gap-3 py-3">
                  <div>
                    <p className={`font-medium ${n.is_read ? 'text-slate-400' : 'text-white'}`}>
                      {n.title}
                    </p>
                    <p className="text-slate-500">{n.message}</p>
                  </div>
                  <div className="flex items-center gap-2">
                    <Badge tone={n.severity === 'error' ? 'rose' : n.severity === 'warning' ? 'amber' : 'cyan'}>
                      {n.category}
                    </Badge>
                    {!n.is_read ? (
                      <Button variant="ghost" onClick={() => handleMarkRead(n.id)}>
                        Mark Read
                      </Button>
                    ) : null}
                  </div>
                </div>
              ))
            )}
          </div>
        </Card>
      ) : null}

      {tab === 'reliability' ? (
        <div className="grid gap-6 lg:grid-cols-2">
          <Card>
            <div className="flex items-center justify-between pb-3">
              <h3 className="text-sm font-semibold text-white">Transactional Outbox</h3>
              <Button variant="secondary" onClick={handlePublishOutbox}>
                Flush Pending
              </Button>
            </div>
            <div className="divide-y divide-slate-800 text-xs">
              {outbox.length === 0 ? (
                <p className="py-6 text-slate-500">Outbox is empty.</p>
              ) : (
                outbox.map((o) => (
                  <div key={o.id} className="flex items-center justify-between py-2.5">
                    <div>
                      <p className="font-mono text-slate-200">{o.event_type}</p>
                      <p className="text-slate-500">
                        attempts: {o.attempt_count}/{o.max_attempts}
                      </p>
                    </div>
                    <Badge tone={o.status === 'published' ? 'emerald' : o.status === 'failed' ? 'rose' : 'amber'}>
                      {o.status}
                    </Badge>
                  </div>
                ))
              )}
            </div>
          </Card>

          <Card>
            <h3 className="text-sm font-semibold text-white">Dead-Letter Queue</h3>
            <div className="mt-3 divide-y divide-slate-800 text-xs">
              {deadLetters.length === 0 ? (
                <p className="py-6 text-slate-500">No dead-lettered events.</p>
              ) : (
                deadLetters.map((d) => (
                  <div key={d.id} className="flex items-center justify-between gap-2 py-2.5">
                    <div>
                      <p className="font-mono text-rose-300">{d.event_type}</p>
                      <p className="text-slate-500">{d.error_message}</p>
                    </div>
                    <Button variant="ghost" onClick={() => handleRetryEvent(d.event_id)}>
                      Retry
                    </Button>
                  </div>
                ))
              )}
            </div>
          </Card>
        </div>
      ) : null}

      {tab === 'subscriptions' ? (
        <Card>
          <h3 className="text-sm font-semibold text-white">Workspace Event Subscriptions</h3>
          <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-3 text-xs">
            {CATEGORIES.map((cat) => {
              const enabled = subs?.enabled_categories_json.includes(cat) ?? false;
              return (
                <button
                  key={cat}
                  type="button"
                  onClick={() => toggleCategory(cat)}
                  className={`flex items-center justify-between rounded-xl border px-4 py-3 transition ${
                    enabled
                      ? 'border-cyan-500/40 bg-cyan-500/10 text-cyan-200'
                      : 'border-slate-800 bg-obsidian-950 text-slate-400'
                  }`}
                >
                  <span className="capitalize">{cat.replace('_', ' ')}</span>
                  <Badge tone={enabled ? 'emerald' : 'slate'}>{enabled ? 'On' : 'Off'}</Badge>
                </button>
              );
            })}
          </div>
        </Card>
      ) : null}
    </div>
  );
}
