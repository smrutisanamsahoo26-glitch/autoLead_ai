import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import { DataState, PageHeader, StatusBadge } from "../components/ui/Common";
import { useToast } from "../context/ToastContext";
import type { EvaluationRun, LeaderboardRow, PaginatedResponse } from "../types/api";

export function EvaluationsPage() {
  const qc = useQueryClient();
  const { addToast } = useToast();

  const runsQ = useQuery({
    queryKey: ["evaluations", "runs"],
    queryFn: () => api.get<PaginatedResponse<EvaluationRun>>("/evaluations/runs/"),
  });
  const lbQ = useQuery({
    queryKey: ["evaluations", "leaderboard"],
    queryFn: () => api.get<{ results: LeaderboardRow[] }>("/evaluations/leaderboard/"),
  });

  const triggerMut = useMutation({
    mutationFn: () =>
      api.post<EvaluationRun>("/evaluations/runs/", {
        provider: "fake",
        model_name: "fake-deterministic-v1",
        limit: 40,
      }),
    onSuccess: () => {
      addToast("success", "Evaluation benchmark run completed.");
      void qc.invalidateQueries({ queryKey: ["evaluations"] });
    },
    onError: (err: Error) => addToast("error", err.message),
  });

  return (
    <div>
      <PageHeader
        title="Evaluation Dashboard"
        subtitle="Synthetic benchmark runs, model leaderboard, and regression detection"
        action={
          <button
            type="button"
            disabled={triggerMut.isPending}
            onClick={() => triggerMut.mutate()}
            className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-500 disabled:opacity-50"
          >
            {triggerMut.isPending ? "Running..." : "Run Benchmark"}
          </button>
        }
      />

      <DataState
        isLoading={runsQ.isLoading || lbQ.isLoading}
        error={(runsQ.error || lbQ.error) as Error | null}
        isEmpty={!runsQ.data?.results.length}
      >
        <div className="mb-6 overflow-x-auto rounded-xl border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-slate-200 text-xs uppercase text-slate-500 dark:border-slate-800">
              <tr>
                <th className="px-4 py-3">Dataset</th>
                <th className="px-4 py-3">Provider / Model</th>
                <th className="px-4 py-3">Passed</th>
                <th className="px-4 py-3">Baseline</th>
                <th className="px-4 py-3">Regression</th>
                <th className="px-4 py-3">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
              {runsQ.data?.results.map((run) => (
                <tr key={run.id}>
                  <td className="px-4 py-3 font-medium">
                    {run.dataset_name}@{run.dataset_version}
                  </td>
                  <td className="px-4 py-3">
                    {run.provider}/{run.model_name}
                  </td>
                  <td className="px-4 py-3">
                    {run.passed_cases} / {run.total_cases}
                  </td>
                  <td className="px-4 py-3">{run.is_baseline ? "Yes" : "No"}</td>
                  <td className="px-4 py-3">
                    <StatusBadge status={run.regression_detected ? "FAILED" : "COMPLETED"} />
                  </td>
                  <td className="px-4 py-3">
                    <StatusBadge status={run.status} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </DataState>
    </div>
  );
}
