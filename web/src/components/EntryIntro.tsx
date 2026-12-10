import { useEffect, useState } from 'react';

const STORAGE_KEY = 'impactmind_entry_intro_seen';

function shouldSkipIntro(): boolean {
  if (typeof window === 'undefined') return true;
  if (typeof navigator !== 'undefined' && /jsdom/i.test(navigator.userAgent)) return true;
  if (window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches) return true;
  try {
    return sessionStorage.getItem(STORAGE_KEY) === '1';
  } catch {
    return false;
  }
}

/** Brief Soft Modern SVG trace reveal shown once per browser session on site entry. */
export function EntryIntro() {
  const [phase, setPhase] = useState<'active' | 'fading' | 'done'>(() =>
    shouldSkipIntro() ? 'done' : 'active',
  );

  useEffect(() => {
    if (phase === 'done') return;
    try {
      sessionStorage.setItem(STORAGE_KEY, '1');
    } catch {
      // Ignore private-browsing storage restrictions.
    }
    const fadeTimer = setTimeout(() => setPhase('fading'), 620);
    const doneTimer = setTimeout(() => setPhase('done'), 940);
    return () => {
      clearTimeout(fadeTimer);
      clearTimeout(doneTimer);
    };
  }, [phase]);

  if (phase === 'done') return null;

  return (
    <div
      aria-hidden="true"
      onClick={() => setPhase('done')}
      className={`fixed inset-0 z-[90] grid cursor-pointer place-items-center bg-canvas transition-opacity duration-300 ${
        phase === 'fading' ? 'pointer-events-none opacity-0' : 'opacity-100'
      }`}
    >
      <div className="relative flex flex-col items-center gap-4">
        <div className="absolute -inset-8 animate-halo-pulse rounded-full bg-accent/10 blur-2xl" />
        <div className="relative grid h-20 w-20 place-items-center rounded-[22px] border border-line bg-surface shadow-elevated animate-scale-in">
          <svg viewBox="0 0 32 32" className="h-11 w-11">
            <path
              d="M10.5 12.5v7"
              fill="none"
              stroke="#8EB8F5"
              strokeWidth="2"
              strokeLinecap="round"
              strokeDasharray="48"
              className="animate-draw-line"
            />
            <path
              d="M12.9 10.4c3.4 0 4.2 5.6 6.2 5.6"
              fill="none"
              stroke="#B6A6F5"
              strokeWidth="2"
              strokeLinecap="round"
              strokeDasharray="48"
              className="animate-draw-line"
              style={{ animationDelay: '120ms' }}
            />
            <circle
              cx="10.5"
              cy="10"
              r="2.4"
              fill="none"
              stroke="#557DEB"
              strokeWidth="1.9"
              className="animate-scale-in"
            />
            <circle
              cx="10.5"
              cy="22"
              r="2.4"
              fill="none"
              stroke="#91D9BD"
              strokeWidth="1.9"
              className="animate-scale-in"
              style={{ animationDelay: '90ms' }}
            />
            <circle
              cx="21.5"
              cy="16"
              r="2.8"
              fill="#557DEB"
              className="animate-scale-in"
              style={{ animationDelay: '180ms' }}
            />
          </svg>
        </div>
        <div className="relative text-center animate-rise" style={{ animationDelay: '110ms' }}>
          <p className="text-sm font-semibold tracking-[0.12em] text-ink">IMPACTMIND</p>
          <p className="mt-1 text-xs text-muted">Developer intelligence</p>
        </div>
      </div>
    </div>
  );
}
