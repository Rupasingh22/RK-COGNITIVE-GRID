type DotTone = 'emerald' | 'amber' | 'rose' | 'cyan';

const DOT_CLASSES: Record<DotTone, string> = {
  emerald: 'bg-emerald-400 shadow-[0_0_8px_rgba(52,211,153,0.7)]',
  amber: 'bg-amber-400 shadow-[0_0_8px_rgba(251,191,36,0.7)]',
  rose: 'bg-rose-400 shadow-[0_0_8px_rgba(251,113,133,0.7)]',
  cyan: 'bg-cyan-400 shadow-[0_0_8px_rgba(34,211,238,0.7)]',
};

interface StatusDotProps {
  tone: DotTone;
  pulse?: boolean;
}

export function StatusDot({ tone, pulse = false }: StatusDotProps) {
  return (
    <span className="relative inline-flex h-2.5 w-2.5 shrink-0">
      {pulse ? (
        <span
          className={`absolute inline-flex h-full w-full animate-ping rounded-full opacity-50 ${DOT_CLASSES[tone]}`}
        />
      ) : null}
      <span className={`relative inline-flex h-2.5 w-2.5 rounded-full ${DOT_CLASSES[tone]}`} />
    </span>
  );
}
