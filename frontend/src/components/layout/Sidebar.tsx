import {
  Activity,
  Bot,
  Cpu,
  Database,
  LayoutDashboard,
  Layers,
  Network,
  Radio,
  Settings,
  ShieldCheck,
  Workflow,
  X,
} from 'lucide-react';
import type { ComponentType } from 'react';
import type { NavSectionId } from '../../types/api';

interface NavItem {
  id: NavSectionId;
  label: string;
  phase: string;
  icon: ComponentType<{ className?: string }>;
}

const NAV_ITEMS: NavItem[] = [
  { id: 'overview', label: 'Foundation Overview', phase: 'Active', icon: LayoutDashboard },
  { id: 'knowledge', label: 'Knowledge Base', phase: 'Active', icon: Database },
  { id: 'graph', label: 'Knowledge Graph', phase: 'Active', icon: Network },
  { id: 'pipelines', label: 'Data Ingestion', phase: 'Active', icon: Workflow },
  { id: 'distributed', label: 'Distributed Engine', phase: 'Active', icon: Cpu },
  { id: 'agents', label: 'RAG & Reasoning', phase: 'Active', icon: Bot },
  { id: 'multimodal', label: 'Multimodal Engine', phase: 'Active', icon: Layers },
  { id: 'realtime', label: 'Real-Time Events', phase: 'Active', icon: Radio },
  { id: 'evaluations', label: 'AI Evaluation', phase: 'Active', icon: ShieldCheck },
  { id: 'settings', label: 'System Config', phase: 'Active', icon: Settings },
];

interface SidebarProps {
  activeSection: NavSectionId;
  onSelect: (id: NavSectionId) => void;
  mobileOpen: boolean;
  onCloseMobile: () => void;
}

export function Sidebar({
  activeSection,
  onSelect,
  mobileOpen,
  onCloseMobile,
}: SidebarProps) {
  return (
    <>
      {mobileOpen ? (
        <button
          type="button"
          aria-label="Close navigation menu"
          className="fixed inset-0 z-30 bg-black/60 backdrop-blur-sm lg:hidden"
          onClick={onCloseMobile}
        />
      ) : null}

      <aside
        className={`fixed inset-y-0 left-0 z-40 flex w-72 flex-col border-r border-slate-800/80 bg-obsidian-900/95 backdrop-blur-xl transition-transform duration-200 lg:static lg:translate-x-0 ${
          mobileOpen ? 'translate-x-0' : '-translate-x-full'
        }`}
      >
        <div className="flex h-16 items-center justify-between border-b border-slate-800/80 px-5">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-blue-500 via-violet-500 to-cyan-400 text-white shadow-lg shadow-blue-900/40">
              <Activity className="h-5 w-5" />
            </div>
            <div>
              <p className="text-sm font-semibold tracking-wide text-slate-100">
                RK-COGNITIVE-GRID
              </p>
              <p className="text-[11px] font-medium uppercase tracking-widest text-cyan-400/90">
                Enterprise Platform
              </p>
            </div>
          </div>

          <button
            type="button"
            aria-label="Close sidebar"
            className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-white lg:hidden"
            onClick={onCloseMobile}
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <nav className="flex-1 space-y-1.5 overflow-y-auto px-3 py-5">
          <p className="px-3 pb-2 text-[11px] font-semibold uppercase tracking-widest text-slate-500">
            Platform Modules
          </p>
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const isActive = activeSection === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => {
                  onSelect(item.id);
                  onCloseMobile();
                }}
                className={`group flex w-full items-center justify-between rounded-xl px-3 py-2.5 text-left text-sm transition-all ${
                  isActive
                    ? 'border border-blue-500/30 bg-gradient-to-r from-blue-600/20 via-violet-600/15 to-cyan-500/10 text-white shadow-sm'
                    : 'border border-transparent text-slate-400 hover:bg-obsidian-800/80 hover:text-slate-100'
                }`}
              >
                <span className="flex items-center gap-3">
                  <Icon
                    className={`h-4 w-4 ${
                      isActive ? 'text-cyan-300' : 'text-slate-500 group-hover:text-slate-300'
                    }`}
                  />
                  <span className="font-medium">{item.label}</span>
                </span>
                <span
                  className={`rounded-md px-1.5 py-0.5 text-[10px] font-medium ${
                    isActive
                      ? 'bg-cyan-500/15 text-cyan-300'
                      : 'bg-slate-800/80 text-slate-500'
                  }`}
                >
                  {item.phase}
                </span>
              </button>
            );
          })}
        </nav>

        <div className="border-t border-slate-800/80 p-4">
          <div className="rounded-xl border border-slate-800 bg-obsidian-850/90 p-3">
            <p className="text-xs font-medium text-slate-300">Environment Profile</p>
            <p className="mt-1 text-[11px] leading-relaxed text-slate-500">
              Lightweight CPU mode active. AI models, Spark, Kafka, and Qdrant are deferred.
            </p>
          </div>
        </div>
      </aside>
    </>
  );
}
