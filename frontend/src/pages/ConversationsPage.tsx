import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { api } from "../api/client";
import { DataState, PageHeader, StatusBadge } from "../components/ui/Common";
import { useAuth } from "../context/AuthContext";
import { useToast } from "../context/ToastContext";
import type {
  Conversation,
  Lead,
  Message,
  MonitoringAgentRun,
  PaginatedResponse,
} from "../types/api";

export function ConversationsPage() {
  const qc = useQueryClient();
  const { user } = useAuth();
  const { addToast } = useToast();
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [newMessage, setNewMessage] = useState("");

  const convsQ = useQuery({
    queryKey: ["conversations"],
    queryFn: () => api.get<PaginatedResponse<Conversation>>("/conversations/"),
  });

  const activeConv =
    convsQ.data?.results.find((c) => c.id === selectedId) || convsQ.data?.results[0] || null;

  const msgsQ = useQuery({
    queryKey: ["conversation-messages", activeConv?.id],
    enabled: Boolean(activeConv?.id),
    queryFn: () =>
      api.get<PaginatedResponse<Message>>(`/conversations/${activeConv!.id}/messages/`),
  });

  const leadsQ = useQuery({
    queryKey: ["conversation-lead", activeConv?.customer_name],
    enabled: Boolean(activeConv?.customer_name),
    queryFn: () =>
      api.get<PaginatedResponse<Lead>>(
        `/leads/?search=${encodeURIComponent(activeConv!.customer_name)}`
      ),
  });

  const runsQ = useQuery({
    queryKey: ["monitoring", "agent-runs"],
    queryFn: () => api.get<{ results: MonitoringAgentRun[] }>("/monitoring/agent-runs/"),
    retry: false,
  });

  const sendMut = useMutation({
    mutationFn: (content: string) =>
      api.post<Message>(`/conversations/${activeConv!.id}/messages/`, {
        sender_type: "customer",
        idempotency_key: `ui-${Date.now()}`,
        content,
      }),
    onSuccess: () => {
      setNewMessage("");
      addToast("success", "Message added.");
      void qc.invalidateQueries({ queryKey: ["conversation-messages", activeConv?.id] });
    },
    onError: (err: Error) => addToast("error", err.message),
  });

  const runAgentMut = useMutation({
    mutationFn: (msgId: string) =>
      api.post(`/agents/conversations/${activeConv!.id}/run/`, { message_id: msgId }),
    onSuccess: () => {
      addToast("success", "AutoLead AI workflow queued.");
      void qc.invalidateQueries({ queryKey: ["monitoring", "agent-runs"] });
    },
    onError: (err: Error) => addToast("error", err.message),
  });

  const takeoverMut = useMutation({
    mutationFn: () =>
      api.post(`/conversations/${activeConv!.id}/assign/`, { assigned_to_id: user?.id }),
    onSuccess: () => {
      addToast("success", "Conversation assigned to you.");
      void qc.invalidateQueries({ queryKey: ["conversations"] });
    },
    onError: (err: Error) => addToast("error", err.message),
  });

  const lead = leadsQ.data?.results[0];
  const latestRun = runsQ.data?.results.find((r) => r.conversation_id === activeConv?.id);

  const handleSend = (e: FormEvent) => {
    e.preventDefault();
    if (!newMessage.trim()) return;
    sendMut.mutate(newMessage.trim());
  };

  return (
    <div>
      <PageHeader
        title="Conversations"
        subtitle="Customer timeline, extracted lead intelligence, and human takeover"
      />

      <DataState
        isLoading={convsQ.isLoading}
        error={convsQ.error as Error | null}
        isEmpty={!convsQ.data?.results.length}
      >
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
          <div className="space-y-2 lg:col-span-4">
            {convsQ.data?.results.map((c) => (
              <button
                key={c.id}
                type="button"
                onClick={() => setSelectedId(c.id)}
                className={`w-full rounded-xl border p-3 text-left transition ${
                  activeConv?.id === c.id
                    ? "border-indigo-600 bg-indigo-50/50 dark:bg-indigo-950/30"
                    : "border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900"
                }`}
              >
                <div className="flex items-center justify-between">
                  <span className="font-semibold text-sm">{c.customer_name}</span>
                  <StatusBadge status={c.mode} />
                </div>
                <p className="mt-1 text-xs text-slate-500">
                  {c.channel} · {c.detected_language}
                </p>
              </button>
            ))}
          </div>

          <div className="space-y-4 lg:col-span-8">
            {activeConv && (
              <>
                <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
                  <div>
                    <h2 className="font-semibold">{activeConv.customer_name}</h2>
                    <p className="text-xs text-slate-500">
                      Language: {activeConv.detected_language} · Mode: {activeConv.mode}
                    </p>
                  </div>
                  <div className="flex gap-2">
                    {msgsQ.data?.results[0] && (
                      <button
                        type="button"
                        onClick={() =>
                          runAgentMut.mutate(
                            msgsQ.data!.results[msgsQ.data!.results.length - 1].id
                          )
                        }
                        className="rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white"
                      >
                        Run AI Agent
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => takeoverMut.mutate()}
                      className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-semibold dark:border-slate-700"
                    >
                      Human Takeover
                    </button>
                  </div>
                </div>

                {lead && (
                  <div className="grid grid-cols-2 gap-3 rounded-xl border border-slate-200 bg-white p-4 text-xs dark:border-slate-800 dark:bg-slate-900 sm:grid-cols-4">
                    <div>
                      <span className="text-slate-500">Intent</span>
                      <p className="font-semibold">{lead.intent_label || "—"}</p>
                    </div>
                    <div>
                      <span className="text-slate-500">Score</span>
                      <p className="font-semibold">{lead.buying_intent_score}</p>
                    </div>
                    <div>
                      <span className="text-slate-500">Budget Max</span>
                      <p className="font-semibold">{lead.budget_max || "—"}</p>
                    </div>
                    <div>
                      <span className="text-slate-500">AI Run Status</span>
                      <p className="font-semibold">{latestRun?.status || "—"}</p>
                    </div>
                  </div>
                )}

                <div className="space-y-3 rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
                  {msgsQ.data?.results.map((m) => (
                    <div
                      key={m.id}
                      className={`rounded-lg p-3 text-sm ${
                        m.sender_type === "customer"
                          ? "bg-slate-100 dark:bg-slate-800"
                          : "bg-indigo-50 dark:bg-indigo-950/40"
                      }`}
                    >
                      <div className="mb-1 flex items-center justify-between text-xs text-slate-500">
                        <span className="font-semibold uppercase">{m.sender_type}</span>
                        <StatusBadge status={m.status} />
                      </div>
                      <p>{m.content}</p>
                    </div>
                  ))}

                  <form onSubmit={handleSend} className="mt-4 flex gap-2">
                    <input
                      value={newMessage}
                      onChange={(e) => setNewMessage(e.target.value)}
                      placeholder="Simulate customer message..."
                      className="flex-1 rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-800"
                    />
                    <button
                      type="submit"
                      className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-semibold text-white"
                    >
                      Send
                    </button>
                  </form>
                </div>
              </>
            )}
          </div>
        </div>
      </DataState>
    </div>
  );
}
