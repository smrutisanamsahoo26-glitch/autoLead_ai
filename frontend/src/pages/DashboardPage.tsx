import { useQuery } from "@tanstack/react-query";
import { Bar, BarChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "../api/client";
import { DataState, PageHeader, StatCard, StatusBadge } from "../components/ui/Common";
import type {
  DashboardConversions,
  DashboardSummary,
  MonitoringAgentRun,
  MonitoringOverview,
} from "../types/api";

export function DashboardPage() {
  const summaryQ = useQuery({
    queryKey: ["dashboard", "summary"],
    queryFn: () => api.get<DashboardSummary>("/dashboard/summary/"),
  });
  const convQ = useQuery({
    queryKey: ["dashboard", "conversions"],
    queryFn: () => api.get<DashboardConversions>("/dashboard/conversions/"),
  });
  const overviewQ = useQuery({
    queryKey: ["monitoring", "overview"],
    queryFn: () => api.get<MonitoringOverview>("/monitoring/overview/"),
    retry: false,
  });
  const runsQ = useQuery({
    queryKey: ["monitoring", "agent-runs"],
    queryFn: () => api.get<{ results: MonitoringAgentRun[] }>("/monitoring/agent-runs/"),
    retry: false,
  });

  const summary = summaryQ.data;
  const conversions = convQ.data;
  const overview = overviewQ.data;
  const runs = runsQ.data?.results || [];

  const totalRuns = overview?.agent_runs.total || 0;
  const blockedRuns = overview?.agent_runs.blocked || 0;
  const successRate =
    totalRuns > 0 ? `${(((totalRuns - blockedRuns) / totalRuns) * 100).toFixed(1)}%` : "—";

  const chartData = summary
    ? [
        { name: "AI Active", value: summary.conversations.ai_active },
        { name: "Pending Approval", value: summary.conversations.pending_approval },
        { name: "Human Handover", value: summary.conversations.human_handover },
      ]
    : [];

  return (
    <div>
      <PageHeader
        title="Dealership Dashboard"
        subtitle="Live operational KPIs, conversion funnel, and AI agent activity"
      />

      <DataState
        isLoading={summaryQ.isLoading || convQ.isLoading}
        error={(summaryQ.error || convQ.error) as Error | null}
      >
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
          <StatCard label="Total Leads" value={summary?.leads.total ?? 0} />
          <StatCard label="Hot Leads" value={summary?.leads.high_intent ?? 0} hint="Score >= 0.70" />
          <StatCard
            label="Conversion Rate"
            value={`${conversions?.conversion_rate_percent ?? 0}%`}
            hint={`${conversions?.won_leads ?? 0} won`}
          />
          <StatCard
            label="Active Conversations"
            value={summary?.conversations.total ?? 0}
            hint={`${summary?.conversations.ai_active ?? 0} AI active`}
          />
          <StatCard label="Pending Approvals" value={summary?.pending_human_reviews ?? 0} />
          <StatCard label="AI Agent Success Rate" value={successRate} />
          <StatCard
            label="Model Expenditure"
            value={`$${overview?.model_calls.total_cost_usd ?? "0.00"}`}
            hint={`${overview?.model_calls.total ?? 0} model calls`}
          />
          <StatCard label="Available Inventory" value={summary?.available_inventory ?? 0} />
        </div>

        <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-2">
          <div className="rounded-xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
            <h2 className="mb-4 text-sm font-semibold text-slate-900 dark:text-white">
              Conversation Mode Distribution
            </h2>
            <div className="h-64">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={chartData}>
                  <XAxis dataKey="name" stroke="#94a3b8" fontSize={12} />
                  <YAxis stroke="#94a3b8" fontSize={12} />
                  <Tooltip />
                  <Bar dataKey="value" fill="#4f46e5" radius={[6, 6, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>

          <div className="rounded-xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
            <h2 className="mb-4 text-sm font-semibold text-slate-900 dark:text-white">
              Recent AI Activity
            </h2>
            {runs.length === 0 ? (
              <p className="text-sm text-slate-500">No recent agent runs recorded yet.</p>
            ) : (
              <div className="space-y-3">
                {runs.slice(0, 5).map((r) => (
                  <div
                    key={r.id}
                    className="flex items-center justify-between rounded-lg border border-slate-100 p-3 dark:border-slate-800"
                  >
                    <div>
                      <p className="text-xs font-mono text-slate-500">{r.trace_id}</p>
                      <p className="text-xs text-slate-600 dark:text-slate-300">
                        {r.total_latency_ms} ms
                      </p>
                    </div>
                    <StatusBadge status={r.status} />
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </DataState>
    </div>
  );
}
