import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import { DataState, PageHeader, StatusBadge } from "../components/ui/Common";
import { useToast } from "../context/ToastContext";
import type { PaginatedResponse, WorkflowExecution } from "../types/api";

export function WorkflowsPage() {
  const qc = useQueryClient();
  const { addToast } = useToast();

  const query = useQuery({
    queryKey: ["workflows"],
    queryFn: () => api.get<PaginatedResponse<WorkflowExecution>>("/workflows/"),
  });

  const cancelMut = useMutation({
    mutationFn: (id: string) => api.post(`/workflows/${id}/cancel/`),
    onSuccess: () => {
      addToast("info", "Workflow cancelled.");
      void qc.invalidateQueries({ queryKey: ["workflows"] });
    },
    onError: (err: Error) => addToast("error", err.message),
  });

  return (
    <div>
      <PageHeader
        title="Agent Workflow Monitor"
        subtitle="Celery + LangGraph asynchronous execution states and recovery"
      />

      <DataState
        isLoading={query.isLoading}
        error={query.error as Error | null}
        isEmpty={!query.data?.results.length}
      >
        <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-slate-200 text-xs uppercase text-slate-500 dark:border-slate-800">
              <tr>
                <th className="px-4 py-3">Workflow</th>
                <th className="px-4 py-3">Node</th>
                <th className="px-4 py-3">Retries</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
              {query.data?.results.map((wf) => (
                <tr key={wf.id}>
                  <td className="px-4 py-3">
                    <p className="font-medium">{wf.workflow_type}</p>
                    <p className="font-mono text-xs text-slate-500">{wf.id}</p>
                  </td>
                  <td className="px-4 py-3 text-xs">{wf.current_node || "—"}</td>
                  <td className="px-4 py-3 text-xs">
                    {wf.retry_count} / {wf.max_retries}
                  </td>
                  <td className="px-4 py-3">
                    <StatusBadge status={wf.status} />
                  </td>
                  <td className="px-4 py-3">
                    {["QUEUED", "RETRYING", "WAITING_FOR_HUMAN"].includes(wf.status) && (
                      <button
                        type="button"
                        onClick={() => cancelMut.mutate(wf.id)}
                        className="rounded-lg border border-rose-300 px-2.5 py-1 text-xs font-medium text-rose-600 hover:bg-rose-50 dark:border-rose-800 dark:text-rose-400"
                      >
                        Cancel
                      </button>
                    )}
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
