import { useEffect, useMemo, useState } from 'react';
import {
  Bot,
  Cpu,
  Database,
  LayoutDashboard,
  Layers,
  Network,
  Radio,
  Search,
  Settings,
  ShieldCheck,
  Workflow,
  X,
} from 'lucide-react';
import type { NavSectionId } from '../../types/api';

interface CommandItem {
  id: NavSectionId;
  label: string;
  hint: string;
  icon: typeof LayoutDashboard;
}

const COMMANDS: CommandItem[] = [
  { id: 'overview', label: 'Foundation Overview', hint: 'System health & KPIs', icon: LayoutDashboard },
  { id: 'pipelines', label: 'Data Ingestion', hint: 'Upload & process documents', icon: Workflow },
  { id: 'distributed', label: 'Distributed Engine', hint: 'Celery queues & workers', icon: Cpu },
  { id: 'graph', label: 'Knowledge Graph', hint: 'Entities, relations & Neo4j', icon: Network },
  { id: 'knowledge', label: 'Search & Discovery', hint: 'Keyword, Semantic & Hybrid RRF', icon: Database },
  { id: 'agents', label: 'RAG & Reasoning', hint: 'Evidence-grounded Q&A', icon: Bot },
  { id: 'multimodal', label: 'Multimodal Engine', hint: 'Image, OCR, Audio & Video', icon: Layers },
  { id: 'realtime', label: 'Real-Time Events', hint: 'Event stream, outbox & alerts', icon: Radio },
  { id: 'evaluations', label: 'AI Evaluation', hint: 'Datasets, metrics & regressions', icon: ShieldCheck },
  { id: 'settings', label: 'System Config', hint: 'Providers & runtime profile', icon: Settings },
];

interface CommandPaletteProps {
  open: boolean;
  onClose: () => void;
  onSelect: (section: NavSectionId) => void;
}

export function CommandPalette({ open, onClose, onSelect }: CommandPaletteProps) {
  const [query, setQuery] = useState('');

  useEffect(() => {
    if (!open) setQuery('');
  }, [open]);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && open) {
        onClose();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [open, onClose]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return COMMANDS;
    return COMMANDS.filter(
      (c) => c.label.toLowerCase().includes(q) || c.hint.toLowerCase().includes(q),
    );
  }, [query]);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-start justify-center bg-black/70 px-4 pt-24 backdrop-blur-sm"
      role="dialog"
      aria-modal="true"
      aria-label="Global command palette"
      onClick={onClose}
    >
      <div
        className="w-full max-w-lg overflow-hidden rounded-2xl border border-slate-700/80 bg-obsidian-900 shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center gap-3 border-b border-slate-800 px-4 py-3">
          <Search className="h-4 w-4 text-cyan-400" />
          <input
            autoFocus
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Jump to workspace..."
            className="flex-1 bg-transparent text-sm text-slate-100 placeholder-slate-500 focus:outline-none"
          />
          <button
            type="button"
            onClick={onClose}
            aria-label="Close command palette"
            className="rounded-lg p-1 text-slate-400 hover:bg-slate-800 hover:text-white"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="max-h-80 overflow-y-auto p-2">
          {filtered.length === 0 ? (
            <p className="py-8 text-center text-xs text-slate-500">No matching workspaces.</p>
          ) : (
            filtered.map((item) => {
              const Icon = item.icon;
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => {
                    onSelect(item.id);
                    onClose();
                  }}
                  className="flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-left transition hover:bg-obsidian-800 focus:bg-obsidian-800 focus:outline-none"
                >
                  <Icon className="h-4 w-4 text-cyan-300" />
                  <div className="flex-1">
                    <p className="text-sm font-medium text-slate-100">{item.label}</p>
                    <p className="text-[11px] text-slate-500">{item.hint}</p>
                  </div>
                </button>
              );
            })
          )}
        </div>
      </div>
    </div>
  );
}
