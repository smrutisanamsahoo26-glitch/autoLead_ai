import { useQuery } from "@tanstack/react-query";
import { Bar, BarChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "../api/client";
import { DataState, PageHeader, StatCard, StatusBadge } from "../components/ui/Common";
import type {
  MonitoringAgentRun,
  MonitoringModelRow,
  MonitoringOverview,
  MonitoringWorkers,
} from "../types/api";

export function AgentOpsPage() {
  const overviewQ = useQuery({
    queryKey: ["monitoring", "overview"],
    queryFn: () => api.get<MonitoringOverview>("/monitoring/overview/"),
  });
  const workersQ = useQuery({
    queryKey: ["monitoring", "workers"],
    queryFn: () => api.get<MonitoringWorkers>("/monitoring/workers/"),
  });
  const modelsQ = useQuery({
    queryKey: ["monitoring", "models"],
    queryFn: () => api.get<{ results: MonitoringModelRow[] }>("/monitoring/models/"),
  });
  const runsQ = useQuery({
    queryKey: ["monitoring", "agent-runs"],
    queryFn: () => api.get<{ results: MonitoringAgentRun[] }>("/monitoring/agent-runs/"),
  });

  const workers = workersQ.data;
  const models = modelsQ.data?.results || [];
  const runs = runsQ.data?.results || [];

  return (
    <div>
      <PageHeader
        title="AgentOps Monitoring"
        subtitle="Worker queues, retries, node traces, latency, and token cost telemetry"
      />

      <DataState
        isLoading={overviewQ.isLoading || workersQ.isLoading}
        error={(overviewQ.error || workersQ.error) as Error | null}
      >
        <div className="mb-6 grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <StatCard label="Queue Depth" value={workers?.queue_depth ?? 0} />
          <StatCard label="Total Retries" value={workers?.total_retries ?? 0} />
          <StatCard label="Unresolved DLQ" value={workers?.dead_letter_unresolved ?? 0} />
          <StatCard
            label="Avg Model Latency"
            value={`${overviewQ.data?.model_calls.avg_latency_ms ?? 0} ms`}
          />
        </div>

        <div className="mb-6 grid grid-cols-1 gap-6 lg:grid-cols-2">
          <div className="rounded-xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
            <h2 className="mb-4 text-sm font-semibold">Tokens Consumed by Model</h2>
            <div className="h-56">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={models}>
                  <XAxis dataKey="model_name" stroke="#94a3b8" fontSize={12} />
                  <YAxis stroke="#94a3b8" fontSize={12} />
                  <Tooltip />
                  <Bar dataKey="total_prompt_tokens" fill="#4f46e5" name="Prompt Tokens" />
                  <Bar dataKey="total_completion_tokens" fill="#10b981" name="Completion Tokens" />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>

          <div className="rounded-xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
            <h2 className="mb-4 text-sm font-semibold">Recent Agent Execution Traces</h2>
            <div className="space-y-3">
              {runs.slice(0, 6).map((r) => (
                <div
                  key={r.id}
                  className="rounded-lg border border-slate-100 p-3 text-xs dark:border-slate-800"
                >
                  <div className="flex items-center justify-between">
                    <span className="font-mono text-slate-500">{r.trace_id}</span>
                    <StatusBadge status={r.status} />
                  </div>
                  <p className="mt-1 text-slate-600 dark:text-slate-300">
                    Nodes: {r.node_trace.join(" → ") || "pending"}
                  </p>
                </div>
              ))}
            </div>
          </div>
        </div>
      </DataState>
    </div>
  );
}
