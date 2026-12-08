import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../api/client";
import { DataState, PageHeader, PaginationBar, StatusBadge } from "../components/ui/Common";
import { useToast } from "../context/ToastContext";
import type { Lead, PaginatedResponse } from "../types/api";

export function LeadsPage() {
  const qc = useQueryClient();
  const { addToast } = useToast();
  const [page, setPage] = useState(1);
  const [statusFilter, setStatusFilter] = useState("");

  const query = useQuery({
    queryKey: ["leads", page, statusFilter],
    queryFn: () =>
      api.get<PaginatedResponse<Lead>>(
        `/leads/?page=${page}${statusFilter ? `&status=${statusFilter}` : ""}`
      ),
  });

  const updateMut = useMutation({
    mutationFn: ({ id, status }: { id: string; status: string }) =>
      api.patch<Lead>(`/leads/${id}/`, { status }),
    onSuccess: () => {
      addToast("success", "Lead stage updated.");
      void qc.invalidateQueries({ queryKey: ["leads"] });
    },
    onError: (err: Error) => addToast("error", err.message),
  });

  return (
    <div>
      <PageHeader title="Lead Management" subtitle="Structured buying intent and pipeline stages" />

      <div className="mb-4">
        <select
          value={statusFilter}
          onChange={(e) => {
            setStatusFilter(e.target.value);
            setPage(1);
          }}
          className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-900"
        >
          <option value="">All Stages</option>
          <option value="new">New</option>
          <option value="qualified">Qualified</option>
          <option value="test_drive_scheduled">Test Drive Scheduled</option>
          <option value="negotiation">Negotiation</option>
          <option value="won">Won</option>
          <option value="lost">Lost</option>
        </select>
      </div>

      <DataState
        isLoading={query.isLoading}
        error={query.error as Error | null}
        isEmpty={!query.data?.results.length}
      >
        <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-slate-200 text-xs uppercase text-slate-500 dark:border-slate-800">
              <tr>
                <th className="px-4 py-3">Customer</th>
                <th className="px-4 py-3">Intent</th>
                <th className="px-4 py-3">Score</th>
                <th className="px-4 py-3">Preferences</th>
                <th className="px-4 py-3">Stage</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
              {query.data?.results.map((lead) => (
                <tr key={lead.id}>
                  <td className="px-4 py-3 font-medium">{lead.customer_name}</td>
                  <td className="px-4 py-3">{lead.intent_label || "—"}</td>
                  <td className="px-4 py-3">{lead.buying_intent_score}</td>
                  <td className="px-4 py-3 text-xs text-slate-500">
                    {[lead.preferred_body_type, lead.preferred_fuel_type, lead.budget_max]
                      .filter(Boolean)
                      .join(" · ") || "—"}
                  </td>
                  <td className="px-4 py-3">
                    <div className="flex items-center gap-2">
                      <StatusBadge status={lead.status} />
                      <select
                        aria-label={`Change status for ${lead.customer_name}`}
                        value={lead.status}
                        onChange={(e) =>
                          updateMut.mutate({ id: lead.id, status: e.target.value })
                        }
                        className="rounded border border-slate-300 px-2 py-1 text-xs dark:border-slate-700 dark:bg-slate-800"
                      >
                        <option value="new">new</option>
                        <option value="qualified">qualified</option>
                        <option value="test_drive_scheduled">test_drive_scheduled</option>
                        <option value="negotiation">negotiation</option>
                        <option value="won">won</option>
                        <option value="lost">lost</option>
                      </select>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <PaginationBar page={page} totalCount={query.data?.count || 0} onPageChange={setPage} />
      </DataState>
    </div>
  );
}
