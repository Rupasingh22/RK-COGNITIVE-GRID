import type { ReactNode } from 'react';

interface CardProps {
  children: ReactNode;
  className?: string;
}

export function Card({ children, className = '' }: CardProps) {
  return (
    <div
      className={`rounded-2xl border border-slate-800/80 bg-obsidian-850/90 p-5 shadow-panel backdrop-blur-sm ${className}`}
    >
      {children}
    </div>
  );
}
