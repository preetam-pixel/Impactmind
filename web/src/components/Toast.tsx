import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from 'react';
import { IconAlert, IconCheckCircle, IconX } from './icons';

type ToastTone = 'success' | 'error' | 'info';

interface ToastItem {
  id: number;
  message: string;
  tone: ToastTone;
}

interface ToastApi {
  notify: (message: string, tone?: ToastTone) => void;
}

const ToastContext = createContext<ToastApi | null>(null);

const noop: ToastApi = { notify: () => undefined };

/** Read the toast API. Returns a no-op when no provider is mounted (e.g. isolated tests). */
export function useToast(): ToastApi {
  return useContext(ToastContext) ?? noop;
}

const toneStyles: Record<ToastTone, string> = {
  success: 'border-[#BBF7D0] bg-surface text-ink',
  error: 'border-[#FECACA] bg-surface text-[#991B1B]',
  info: 'border-[#C7D7FA] bg-surface text-ink',
};

function ToastIcon({ tone }: { tone: ToastTone }) {
  if (tone === 'success') return <IconCheckCircle className="h-4 w-4 text-risk-low" />;
  if (tone === 'error') return <IconAlert className="h-4 w-4 text-risk-high" />;
  return <span className="h-2 w-2 rounded-full bg-accent" aria-hidden="true" />;
}

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<ToastItem[]>([]);
  const counter = useRef(0);
  const timers = useRef(new Map<number, ReturnType<typeof setTimeout>>());

  const dismiss = useCallback((id: number) => {
    setToasts((current) => current.filter((toast) => toast.id !== id));
    const timer = timers.current.get(id);
    if (timer) {
      clearTimeout(timer);
      timers.current.delete(id);
    }
  }, []);

  const notify = useCallback(
    (message: string, tone: ToastTone = 'success') => {
      counter.current += 1;
      const id = counter.current;
      setToasts((current) => [...current.slice(-3), { id, message, tone }]);
      const timer = setTimeout(() => dismiss(id), 4500);
      timers.current.set(id, timer);
    },
    [dismiss],
  );

  useEffect(() => {
    const pending = timers.current;
    return () => {
      pending.forEach((timer) => clearTimeout(timer));
      pending.clear();
    };
  }, []);

  return (
    <ToastContext.Provider value={{ notify }}>
      {children}
      <div
        aria-live="polite"
        aria-atomic="false"
        className="pointer-events-none fixed bottom-4 right-4 z-[70] flex w-[calc(100vw-2rem)] max-w-sm flex-col gap-2"
      >
        {toasts.map((toast) => (
          <div
            key={toast.id}
            className={`pointer-events-auto flex animate-rise items-start gap-2.5 rounded-[12px] border px-3.5 py-3 text-[13px] shadow-elevated ${toneStyles[toast.tone]}`}
          >
            <span className="mt-0.5 shrink-0">
              <ToastIcon tone={toast.tone} />
            </span>
            <p className="min-w-0 flex-1 leading-relaxed">{toast.message}</p>
            <button
              type="button"
              onClick={() => dismiss(toast.id)}
              aria-label="Dismiss notification"
              className="rounded p-0.5 text-muted transition-colors hover:text-ink focus-visible:ring-2 focus-visible:ring-accent/40"
            >
              <IconX className="h-3.5 w-3.5" />
            </button>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}
