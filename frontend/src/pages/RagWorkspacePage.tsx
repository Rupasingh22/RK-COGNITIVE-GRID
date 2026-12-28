import { useCallback, useEffect, useState } from 'react';
import {
  AlertTriangle,
  Bot,
  MessageSquarePlus,
  Send,
  Trash2,
} from 'lucide-react';
import { Badge } from '../components/ui/Badge';
import { Button } from '../components/ui/Button';
import { Card } from '../components/ui/Card';
import {
  askRagQuestion,
  createRagConversation,
  deleteRagConversation,
  fetchRagAnalytics,
  fetchRagConfig,
  fetchRagConversations,
  fetchRagMessages,
} from '../lib/api';
import type {
  RagAnalyticsResponse,
  RagAskResponse,
  RagConfigResponse,
  RagConversationItem,
  RagMessageItem,
  SearchMode,
} from '../types/api';

function statusTone(status: string): 'emerald' | 'amber' | 'rose' | 'cyan' {
  if (status === 'answered') return 'emerald';
  if (status === 'partially_answered' || status === 'conflicting_evidence') return 'amber';
  if (status === 'failed' || status === 'provider_unavailable') return 'rose';
  return 'cyan';
}

export function RagWorkspacePage() {
  const [conversations, setConversations] = useState<RagConversationItem[]>([]);
  const [activeConvId, setActiveConvId] = useState<string | null>(null);
  const [messages, setMessages] = useState<RagMessageItem[]>([]);
  const [latestResponse, setLatestResponse] = useState<RagAskResponse | null>(null);
  const [config, setConfig] = useState<RagConfigResponse | null>(null);
  const [analytics, setAnalytics] = useState<RagAnalyticsResponse | null>(null);

  const [question, setQuestion] = useState('');
  const [strategy, setStrategy] = useState<SearchMode>('hybrid');
  const [includeGraph, setIncludeGraph] = useState(true);
  const [asking, setAsking] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadMeta = useCallback(async () => {
    try {
      const [convRes, cfg, ana] = await Promise.all([
        fetchRagConversations(),
        fetchRagConfig(),
        fetchRagAnalytics(),
      ]);
      setConversations(convRes.items);
      setConfig(cfg);
      setAnalytics(ana);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load RAG workspace metadata.');
    }
  }, []);

  useEffect(() => {
    void loadMeta();
  }, [loadMeta]);

  const selectConversation = async (id: string) => {
    setActiveConvId(id);
    setError(null);
    try {
      const msgs = await fetchRagMessages(id);
      setMessages(msgs);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load conversation messages.');
    }
  };

  const handleNewConversation = async () => {
    setError(null);
    try {
      const conv = await createRagConversation('New Reasoning Session');
      setConversations((prev) => [conv, ...prev]);
      setActiveConvId(conv.id);
      setMessages([]);
      setLatestResponse(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to create conversation.');
    }
  };

  const handleDeleteConversation = async (id: string) => {
    try {
      await deleteRagConversation(id);
      setConversations((prev) => prev.filter((c) => c.id !== id));
      if (activeConvId === id) {
        setActiveConvId(null);
        setMessages([]);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to delete conversation.');
    }
  };

  const handleAsk = async (e: React.FormEvent) => {
    e.preventDefault();
    const cleaned = question.trim();
    if (!cleaned) return;
    setAsking(true);
    setError(null);
    try {
      let convId = activeConvId;
      if (!convId) {
        const created = await createRagConversation(cleaned.slice(0, 60));
        convId = created.id;
        setActiveConvId(convId);
        setConversations((prev) => [created, ...prev]);
      }

      const res = await askRagQuestion({
        question: cleaned,
        conversation_id: convId,
        retrieval_strategy: strategy,
        top_k: 10,
        include_graph_expansion: includeGraph,
      });
      setLatestResponse(res);
      setQuestion('');
      const msgs = await fetchRagMessages(convId);
      setMessages(msgs);
      void loadMeta();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'RAG request failed.');
    } finally {
      setAsking(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Card>
          <p className="text-xs uppercase tracking-wider text-slate-400">Active LLM</p>
          <p className="mt-1.5 text-sm font-semibold text-white">
            {config?.llm_provider ?? 'none'} ({config?.llm_model_name ?? 'unconfigured'})
          </p>
          <p className="mt-1 text-[11px] text-slate-500">
            Prompt v{config?.prompt_version ?? '1.0.0'}
          </p>
        </Card>
        <Card>
          <p className="text-xs uppercase tracking-wider text-slate-400">Executions</p>
          <p className="mt-1.5 text-2xl font-semibold text-cyan-300">
            {analytics?.total_executions ?? 0}
          </p>
        </Card>
        <Card>
          <p className="text-xs uppercase tracking-wider text-slate-400">Citations Issued</p>
          <p className="mt-1.5 text-2xl font-semibold text-emerald-300">
            {analytics?.total_citations ?? 0}
          </p>
        </Card>
        <Card>
          <p className="text-xs uppercase tracking-wider text-slate-400">Avg Latency</p>
          <p className="mt-1.5 text-sm font-semibold text-violet-300">
            Ret: {analytics?.avg_retrieval_duration_ms ?? 0}ms • Gen:{' '}
            {analytics?.avg_generation_duration_ms ?? 0}ms
          </p>
        </Card>
      </div>

      {error ? (
        <div className="rounded-xl border border-rose-500/40 bg-rose-950/30 px-4 py-3 text-sm text-rose-200">
          {error}
        </div>
      ) : null}

      <div className="grid gap-6 xl:grid-cols-4">
        {/* Conversations */}
        <Card className="xl:col-span-1">
          <div className="flex items-center justify-between pb-3">
            <h3 className="text-sm font-semibold text-white">Conversations</h3>
            <Button variant="secondary" onClick={handleNewConversation}>
              <MessageSquarePlus className="h-3.5 w-3.5" />
            </Button>
          </div>
          <div className="max-h-[460px] space-y-1.5 overflow-y-auto">
            {conversations.length === 0 ? (
              <p className="py-6 text-center text-xs text-slate-500">
                No conversations yet. Ask a question to start.
              </p>
            ) : (
              conversations.map((conv) => (
                <div
                  key={conv.id}
                  className={`flex items-center justify-between rounded-lg px-2.5 py-2 text-xs transition ${
                    activeConvId === conv.id
                      ? 'border border-cyan-500/30 bg-cyan-500/10 text-cyan-200'
                      : 'text-slate-400 hover:bg-obsidian-850 hover:text-white'
                  }`}
                >
                  <button
                    type="button"
                    onClick={() => selectConversation(conv.id)}
                    className="flex-1 truncate text-left"
                  >
                    {conv.title}
                  </button>
                  <button
                    type="button"
                    onClick={() => handleDeleteConversation(conv.id)}
                    className="ml-2 text-slate-500 hover:text-rose-400"
                    aria-label="Delete conversation"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              ))
            )}
          </div>
        </Card>

        {/* Main Chat */}
        <Card className="flex flex-col xl:col-span-2">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-3">
            <div className="flex items-center gap-2 text-sm font-semibold text-white">
              <Bot className="h-4 w-4 text-cyan-300" />
              Evidence-Grounded Assistant
            </div>
            <div className="flex items-center gap-2 text-xs">
              <select
                value={strategy}
                onChange={(e) => setStrategy(e.target.value as SearchMode)}
                className="rounded-lg border border-slate-700 bg-obsidian-950 px-2.5 py-1 text-xs text-slate-100"
              >
                <option value="hybrid">Hybrid RRF</option>
                <option value="semantic">Semantic</option>
                <option value="keyword">Keyword</option>
              </select>
              <label className="flex items-center gap-1 text-slate-400">
                <input
                  type="checkbox"
                  checked={includeGraph}
                  onChange={(e) => setIncludeGraph(e.target.checked)}
                />
                KG
              </label>
            </div>
          </div>

          <div className="my-4 h-[360px] space-y-3 overflow-y-auto pr-1">
            {messages.length === 0 ? (
              <div className="py-24 text-center text-xs text-slate-500">
                Ask a natural-language question about your workspace documents.
                <br />
                Answers strictly cite retrieved evidence and report when evidence is insufficient.
              </div>
            ) : (
              messages.map((m) => (
                <div
                  key={m.id}
                  className={`rounded-xl px-4 py-3 text-xs leading-relaxed ${
                    m.role === 'user'
                      ? 'ml-10 border border-blue-500/30 bg-blue-950/30 text-blue-100'
                      : 'mr-6 border border-slate-800 bg-obsidian-950 text-slate-200'
                  }`}
                >
                  <div className="mb-1 flex items-center justify-between text-[10px] uppercase tracking-wider text-slate-500">
                    <span>{m.role}</span>
                    {m.role === 'assistant' && m.metadata_json?.answer_status ? (
                      <Badge tone={statusTone(String(m.metadata_json.answer_status))}>
                        {String(m.metadata_json.answer_status)}
                      </Badge>
                    ) : null}
                  </div>
                  <p className="whitespace-pre-wrap">{m.content}</p>
                </div>
              ))
            )}
          </div>

          <form onSubmit={handleAsk} className="flex gap-2 border-t border-slate-800 pt-3">
            <input
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              placeholder="Ask a question grounded in your documents..."
              className="flex-1 rounded-xl border border-slate-700 bg-obsidian-950 px-3.5 py-2.5 text-sm text-slate-100 placeholder-slate-500 focus:border-cyan-500 focus:outline-none"
            />
            <Button variant="primary" type="submit" disabled={asking}>
              <Send className="h-3.5 w-3.5" />
              {asking ? 'Thinking...' : 'Ask'}
            </Button>
          </form>
        </Card>

        {/* Evidence & Citations Inspector */}
        <Card className="xl:col-span-1">
          <h3 className="text-sm font-semibold text-white">Evidence & Citations</h3>
          {latestResponse ? (
            <div className="mt-3 space-y-3 text-xs">
              <div className="flex flex-wrap gap-1.5">
                <Badge tone={statusTone(latestResponse.answer_status)}>
                  {latestResponse.answer_status}
                </Badge>
                <Badge tone="blue">Strength: {latestResponse.evidence_strength}</Badge>
              </div>

              {latestResponse.conflicts.length > 0 ? (
                <div className="rounded-lg border border-amber-500/40 bg-amber-950/30 p-2.5 text-[11px] text-amber-200">
                  <div className="flex items-center gap-1 font-medium">
                    <AlertTriangle className="h-3 w-3" />
                    Conflict Detected
                  </div>
                  <p className="mt-1">{latestResponse.conflicts[0].description}</p>
                </div>
              ) : null}

              <div className="max-h-[340px] space-y-2 overflow-y-auto">
                {latestResponse.citations.length === 0 ? (
                  <p className="text-slate-500">No citations attached.</p>
                ) : (
                  latestResponse.citations.map((c) => (
                    <div
                      key={c.citation_id}
                      className="rounded-lg border border-slate-800 bg-obsidian-950 p-2.5"
                    >
                      <div className="flex items-center justify-between">
                        <span className="font-mono font-semibold text-cyan-300">
                          [{c.citation_id}]
                        </span>
                        <span className="font-mono text-[10px] text-slate-500">
                          {c.retrieval_score.toFixed(3)}
                        </span>
                      </div>
                      <p className="mt-1 font-medium text-slate-200">{c.document_title}</p>
                      <p className="mt-1 text-[11px] text-slate-400">{c.excerpt}</p>
                      <p className="mt-1 text-[10px] text-slate-500">
                        {c.page_number ? `Page ${c.page_number} • ` : ''}
                        {c.chunk_id}
                      </p>
                    </div>
                  ))
                )}
              </div>
            </div>
          ) : (
            <p className="mt-3 text-xs text-slate-500">
              Ask a question to inspect retrieved citations, conflicts, and evidence strength.
            </p>
          )}
        </Card>
      </div>
    </div>
  );
}
