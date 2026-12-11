import { useEffect, useRef, useState, type FormEvent } from 'react';
import { apiClient } from '../api/client';
import type { AIChatMessage, AIExplanation } from '../types/api';
import { Badge, Button, ErrorNote, fieldClass, formatDate, Panel } from './ui';

const MAX_CHAT_MESSAGES = 20;

const QUICK_PROMPTS = [
  'Why is the risk score at this level?',
  'Which tests should I run first?',
  'What is the downstream blast radius?',
] as const;

function messageOf(error: unknown, fallback: string): string {
  if (error instanceof Error) return error.message;
  return fallback;
}

export function AiExplanationPanel({ analysisId }: { analysisId: string }) {
  const [explanation, setExplanation] = useState<AIExplanation | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [messages, setMessages] = useState<AIChatMessage[]>([]);
  const [draft, setDraft] = useState('');
  const [chatModel, setChatModel] = useState<string | null>(null);
  const [chatLoading, setChatLoading] = useState(false);
  const [chatError, setChatError] = useState<string | null>(null);

  const activeAnalysisIdRef = useRef(analysisId);
  activeAnalysisIdRef.current = analysisId;
  const explainAbortRef = useRef<AbortController | null>(null);
  const chatAbortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    explainAbortRef.current?.abort();
    chatAbortRef.current?.abort();
    explainAbortRef.current = null;
    chatAbortRef.current = null;

    setExplanation(null);
    setLoading(false);
    setMessages([]);
    setChatModel(null);
    setChatLoading(false);
    setError(null);
    setChatError(null);

    Promise.allSettled([
      apiClient.getAiExplanation(analysisId, controller.signal),
      apiClient.getAiChatHistory(analysisId, controller.signal),
    ]).then(([expResult, chatResult]) => {
      if (controller.signal.aborted || activeAnalysisIdRef.current !== analysisId) return;
      if (expResult.status === 'fulfilled' && expResult.value) {
        setExplanation(expResult.value);
      }
      if (chatResult.status === 'fulfilled' && chatResult.value) {
        setMessages(chatResult.value.messages);
        setChatModel(chatResult.value.model);
      }
    });

    return () => {
      controller.abort();
      explainAbortRef.current?.abort();
      chatAbortRef.current?.abort();
    };
  }, [analysisId]);

  async function generate() {
    explainAbortRef.current?.abort();
    const controller = new AbortController();
    explainAbortRef.current = controller;
    const requestAnalysisId = analysisId;

    setLoading(true);
    setError(null);
    try {
      const result = await apiClient.generateAiExplanation(requestAnalysisId, controller.signal);
      if (controller.signal.aborted || activeAnalysisIdRef.current !== requestAnalysisId) return;
      setExplanation(result);
    } catch (reason: unknown) {
      if (controller.signal.aborted || activeAnalysisIdRef.current !== requestAnalysisId) return;
      setError(messageOf(reason, 'Could not generate the AI explanation.'));
    } finally {
      if (!controller.signal.aborted && activeAnalysisIdRef.current === requestAnalysisId) {
        setLoading(false);
      }
    }
  }

  async function sendQuestion(question: string, options?: { fromInput?: boolean }) {
    const fromInput = options?.fromInput ?? false;
    const trimmed = question.trim();
    if (!trimmed || chatLoading) return;

    chatAbortRef.current?.abort();
    const controller = new AbortController();
    chatAbortRef.current = controller;
    const requestAnalysisId = analysisId;

    const previousMessages = messages;
    const nextHistory: AIChatMessage[] = [...previousMessages, { role: 'user', content: trimmed }];
    const outgoing = nextHistory.slice(-MAX_CHAT_MESSAGES);

    setMessages(nextHistory);
    if (fromInput) {
      setDraft('');
    }
    setChatLoading(true);
    setChatError(null);
    try {
      const response = await apiClient.chatAboutAnalysis(
        requestAnalysisId,
        { messages: outgoing },
        controller.signal,
      );
      if (controller.signal.aborted || activeAnalysisIdRef.current !== requestAnalysisId) return;
      setMessages([...nextHistory, { role: 'assistant', content: response.reply }]);
      setChatModel(response.model);
    } catch (reason: unknown) {
      if (controller.signal.aborted || activeAnalysisIdRef.current !== requestAnalysisId) return;
      setMessages(previousMessages);
      if (fromInput) {
        setDraft((current) => current || trimmed);
      }
      setChatError(messageOf(reason, 'Could not get a chat reply from the AI provider.'));
    } finally {
      if (!controller.signal.aborted && activeAnalysisIdRef.current === requestAnalysisId) {
        setChatLoading(false);
      }
    }
  }

  async function clearChat() {
    chatAbortRef.current?.abort();
    const requestAnalysisId = analysisId;
    setMessages([]);
    setChatModel(null);
    setChatLoading(false);
    setChatError(null);
    try {
      await apiClient.clearAiChatHistory(requestAnalysisId);
    } catch {
      // Non-fatal: local state is already cleared.
    }
  }

  function onChatSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void sendQuestion(draft, { fromInput: true });
  }

  const sections = explanation
    ? [
        ['Summary', explanation.summary],
        ['Risk reasoning', explanation.risk_reasoning],
        ['Impact reasoning', explanation.impact_reasoning],
        ['Test guidance', explanation.test_guidance],
      ].filter((entry): entry is [string, string] => entry[1].length > 0)
    : [];

  return (
    <Panel
      title="Engineering review brief &amp; grounded Q&amp;A"
      subtitle="Structured advisory analysis grounded in this stored result. Never modifies the deterministic score."
      actions={
        explanation ? (
          <Button variant="secondary" size="sm" onClick={generate} disabled={loading}>
            {loading ? 'Regenerating…' : 'Regenerate'}
          </Button>
        ) : null
      }
    >
      <div className="grid gap-6 lg:grid-cols-2">
        <div>
          {loading ? (
            <p role="status" className="text-sm text-muted">
              Writing the engineering brief…
            </p>
          ) : error ? (
            <ErrorNote message={error} onRetry={generate} />
          ) : explanation ? (
            <div className="space-y-4">
              {sections.map(([heading, text]) => (
                <div key={heading} className="border-l-2 border-pastel-lavender pl-3.5">
                  <p className="text-xs font-semibold text-ink">{heading}</p>
                  <p className="mt-1 text-sm leading-relaxed text-ink/85">{text}</p>
                </div>
              ))}
              <div className="flex flex-wrap items-center gap-2 border-t border-line pt-3 text-xs text-muted">
                <Badge tone="lavender">{explanation.model}</Badge>
                <span>Generated {formatDate(explanation.generated_at)}</span>
              </div>
            </div>
          ) : (
            <div className="flex flex-col items-start gap-3 rounded-[12px] border border-dashed border-line-strong bg-raised p-4">
              <p className="text-sm leading-relaxed text-muted">
                Generate a concise engineering review summarizing why the risk score landed here,
                affected downstream modules, and what to verify first.
              </p>
              <Button size="sm" onClick={generate}>
                Generate AI explanation
              </Button>
            </div>
          )}
        </div>

        <div className="flex flex-col border-t border-line pt-5 lg:border-l lg:border-t-0 lg:pl-6 lg:pt-0">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <p className="text-xs font-semibold text-ink">Technical Q&amp;A</p>
              <p className="text-xs text-muted">
                Inspect changed symbols, dependency paths, and test coverage gaps.
              </p>
            </div>
            <div className="flex items-center gap-2">
              {chatModel ? <Badge tone="lavender">{chatModel}</Badge> : null}
              {messages.length > 0 ? (
                <Button variant="ghost" size="sm" onClick={() => void clearChat()}>
                  Clear chat
                </Button>
              ) : null}
            </div>
          </div>

          {messages.length === 0 ? (
            <div className="mt-3 flex flex-wrap gap-2">
              {QUICK_PROMPTS.map((prompt) => (
                <button
                  key={prompt}
                  type="button"
                  disabled={chatLoading}
                  onClick={() => void sendQuestion(prompt)}
                  className="rounded-full border border-line bg-raised px-3 py-1 text-xs font-medium text-ink transition-colors hover:border-accent hover:text-accent focus-visible:ring-2 focus-visible:ring-accent/40 disabled:opacity-50"
                >
                  {prompt}
                </button>
              ))}
            </div>
          ) : (
            <div className="mt-3 max-h-72 space-y-2.5 overflow-y-auto pr-1">
              {messages.map((msg, idx) => (
                <div
                  key={`${msg.role}-${idx}`}
                  className={`rounded-[12px] border px-3.5 py-2.5 text-sm leading-relaxed ${
                    msg.role === 'user'
                      ? 'border-[#C7D7FA] bg-[#EEF3FE] text-ink'
                      : 'border-line bg-raised text-ink'
                  }`}
                >
                  <p className="mb-1 text-[11px] font-semibold text-muted">
                    {msg.role === 'user' ? 'Question' : 'Grounded answer'}
                  </p>
                  <p className="whitespace-pre-wrap">{msg.content}</p>
                </div>
              ))}
              {chatLoading ? (
                <p role="status" className="text-xs text-muted">
                  Analysing result…
                </p>
              ) : null}
            </div>
          )}

          {chatError ? (
            <div className="mt-3">
              <ErrorNote message={chatError} />
            </div>
          ) : null}

          <form onSubmit={onChatSubmit} className="mt-3 flex gap-2">
            <input
              aria-label="Ask AI about this analysis"
              type="text"
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
              placeholder="Ask about risk factors, impacted symbols, or tests…"
              disabled={chatLoading}
              className={fieldClass}
            />
            <Button type="submit" size="md" disabled={chatLoading || !draft.trim()}>
              {chatLoading ? 'Sending…' : 'Send'}
            </Button>
          </form>
        </div>
      </div>
    </Panel>
  );
}
