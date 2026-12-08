import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Bar, BarChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "../api/client";
import { DataState, PageHeader, StatusBadge } from "../components/ui/Common";
import { useToast } from "../context/ToastContext";
import type { CopilotQueryLog, PaginatedResponse } from "../types/api";

export function DealerCopilotPage() {
  const qc = useQueryClient();
  const { addToast } = useToast();
  const [question, setQuestion] = useState("");
  const [latest, setLatest] = useState<CopilotQueryLog | null>(null);

  const historyQ = useQuery({
    queryKey: ["copilot", "history"],
    queryFn: () => api.get<PaginatedResponse<CopilotQueryLog>>("/copilot/history/"),
  });

  const askMut = useMutation({
    mutationFn: (q: string) => api.post<CopilotQueryLog>("/copilot/query/", { question: q }),
    onSuccess: (res) => {
      setLatest(res);
      setQuestion("");
      void qc.invalidateQueries({ queryKey: ["copilot", "history"] });
    },
    onError: (err: Error) => addToast("error", err.message),
  });

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (!question.trim()) return;
    askMut.mutate(question.trim());
  };

  return (
    <div>
      <PageHeader
        title="DealerCopilot"
        subtitle="Ask natural-language business intelligence questions grounded in verified PostgreSQL data"
      />

      <form onSubmit={handleSubmit} className="mb-6 flex gap-2">
        <input
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          placeholder="e.g., How many leads did we receive this month?"
          className="flex-1 rounded-xl border border-slate-300 bg-white px-4 py-2.5 text-sm dark:border-slate-700 dark:bg-slate-900"
        />
        <button
          type="submit"
          disabled={askMut.isPending}
          className="rounded-xl bg-indigo-600 px-5 py-2.5 text-sm font-semibold text-white hover:bg-indigo-500 disabled:opacity-50"
        >
          {askMut.isPending ? "Analyzing..." : "Ask Copilot"}
        </button>
      </form>

      {latest && (
        <div className="mb-6 rounded-xl border border-indigo-200 bg-white p-5 dark:border-indigo-900/50 dark:bg-slate-900">
          <div className="mb-2 flex items-center justify-between">
            <span className="text-xs font-semibold uppercase text-indigo-600">
              {latest.tool_or_query_name}
            </span>
            <StatusBadge status={latest.path_used} />
          </div>
          <p className="text-base font-medium">{latest.answer}</p>
          {latest.limitations && (
            <p className="mt-2 text-xs text-slate-500">Limitations: {latest.limitations}</p>
          )}
          {latest.chart_data?.length > 0 && (
            <div className="mt-4 h-52">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={latest.chart_data}>
                  <XAxis dataKey="label" stroke="#94a3b8" fontSize={12} />
                  <YAxis stroke="#94a3b8" fontSize={12} />
                  <Tooltip />
                  <Bar dataKey="value" fill="#4f46e5" radius={[6, 6, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>
      )}

      <DataState
        isLoading={historyQ.isLoading}
        error={historyQ.error as Error | null}
        isEmpty={!historyQ.data?.results.length}
        emptyMessage="No Copilot queries yet."
      >
        <div className="space-y-3 rounded-xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
          <h2 className="text-sm font-semibold">Query History</h2>
          {historyQ.data?.results.map((item) => (
            <div
              key={item.id}
              className="border-b border-slate-100 pb-3 text-sm last:border-0 dark:border-slate-800"
            >
              <div className="flex items-center justify-between">
                <p className="font-medium">{item.question}</p>
                <StatusBadge status={item.path_used} />
              </div>
              <p className="mt-1 text-xs text-slate-500">{item.answer}</p>
            </div>
          ))}
        </div>
      </DataState>
    </div>
  );
}
