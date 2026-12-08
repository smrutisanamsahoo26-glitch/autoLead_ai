import { useQuery } from "@tanstack/react-query";
import { Bar, BarChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "../api/client";
import { DataState, PageHeader } from "../components/ui/Common";
import type { LeaderboardRow, MonitoringModelRow } from "../types/api";

export function ModelIntelligencePage() {
  const modelsQ = useQuery({
    queryKey: ["monitoring", "models"],
    queryFn: () => api.get<{ results: MonitoringModelRow[] }>("/monitoring/models/"),
  });
  const lbQ = useQuery({
    queryKey: ["evaluations", "leaderboard"],
    queryFn: () => api.get<{ results: LeaderboardRow[] }>("/evaluations/leaderboard/"),
  });

  const models = modelsQ.data?.results || [];
  const leaderboard = lbQ.data?.results || [];

  return (
    <div>
      <PageHeader
        title="Model Intelligence"
        subtitle="Provider latency, token usage, cost, and benchmark classification/extraction accuracy"
      />

      <DataState
        isLoading={modelsQ.isLoading || lbQ.isLoading}
        error={(modelsQ.error || lbQ.error) as Error | null}
      >
        <div className="mb-6 rounded-xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
          <h2 className="mb-4 text-sm font-semibold">Average Latency (ms) by Model</h2>
          <div className="h-60">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={models}>
                <XAxis dataKey="model_name" stroke="#94a3b8" fontSize={12} />
                <YAxis stroke="#94a3b8" fontSize={12} />
                <Tooltip />
                <Bar dataKey="avg_latency_ms" fill="#4f46e5" radius={[6, 6, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="mb-6 overflow-x-auto rounded-xl border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-slate-200 text-xs uppercase text-slate-500 dark:border-slate-800">
              <tr>
                <th className="px-4 py-3">Provider / Model</th>
                <th className="px-4 py-3">Calls</th>
                <th className="px-4 py-3">Avg Latency</th>
                <th className="px-4 py-3">Prompt / Comp Tokens</th>
                <th className="px-4 py-3">Total Cost</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
              {models.map((m) => (
                <tr key={`${m.provider}-${m.model_name}`}>
                  <td className="px-4 py-3 font-medium">
                    {m.provider} / {m.model_name}
                  </td>
                  <td className="px-4 py-3">{m.call_count}</td>
                  <td className="px-4 py-3">{m.avg_latency_ms} ms</td>
                  <td className="px-4 py-3">
                    {m.total_prompt_tokens || 0} / {m.total_completion_tokens || 0}
                  </td>
                  <td className="px-4 py-3 font-semibold">${m.total_cost_usd}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
          <h2 className="border-b border-slate-200 px-4 py-3 text-sm font-semibold dark:border-slate-800">
            Benchmark Accuracy & Extraction Comparison
          </h2>
          <table className="w-full text-left text-sm">
            <thead className="border-b border-slate-200 text-xs uppercase text-slate-500 dark:border-slate-800">
              <tr>
                <th className="px-4 py-3">Model</th>
                <th className="px-4 py-3">Accuracy</th>
                <th className="px-4 py-3">Macro F1</th>
                <th className="px-4 py-3">Extraction</th>
                <th className="px-4 py-3">Policy Compliance</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
              {leaderboard.map((row) => (
                <tr key={row.run_id}>
                  <td className="px-4 py-3 font-medium">
                    {row.provider}/{row.model_name}
                  </td>
                  <td className="px-4 py-3">{row.accuracy}</td>
                  <td className="px-4 py-3">{row.macro_f1}</td>
                  <td className="px-4 py-3">{row.field_level_accuracy}</td>
                  <td className="px-4 py-3">{row.policy_compliance_rate}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </DataState>
    </div>
  );
}
