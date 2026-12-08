import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../api/client";
import { DataState, PageHeader, PaginationBar, StatusBadge } from "../components/ui/Common";
import type { InventoryVehicle, PaginatedResponse } from "../types/api";

export function InventoryPage() {
  const [page, setPage] = useState(1);
  const [q, setQ] = useState("");
  const [bodyType, setBodyType] = useState("");

  const query = useQuery({
    queryKey: ["inventory", page, q, bodyType],
    queryFn: () =>
      api.get<PaginatedResponse<InventoryVehicle>>(
        `/inventory/search/?page=${page}&q=${encodeURIComponent(q)}${
          bodyType ? `&body_type=${encodeURIComponent(bodyType)}` : ""
        }`
      ),
  });

  return (
    <div>
      <PageHeader title="Inventory" subtitle="Verified PostgreSQL dealership vehicle catalog" />

      <div className="mb-4 flex flex-wrap gap-3">
        <input
          value={q}
          onChange={(e) => {
            setQ(e.target.value);
            setPage(1);
          }}
          placeholder="Search make, model, variant, or VIN..."
          className="w-full max-w-sm rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-900"
        />
        <select
          value={bodyType}
          onChange={(e) => {
            setBodyType(e.target.value);
            setPage(1);
          }}
          className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-900"
        >
          <option value="">All Body Types</option>
          <option value="SUV">SUV</option>
          <option value="Sedan">Sedan</option>
          <option value="Hatchback">Hatchback</option>
          <option value="MPV">MPV</option>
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
                <th className="px-4 py-3">Vehicle</th>
                <th className="px-4 py-3">VIN</th>
                <th className="px-4 py-3">Specs</th>
                <th className="px-4 py-3">Listed Price</th>
                <th className="px-4 py-3">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
              {query.data?.results.map((v) => (
                <tr key={v.id}>
                  <td className="px-4 py-3 font-medium">
                    {v.year} {v.make} {v.model} {v.variant}
                  </td>
                  <td className="px-4 py-3 font-mono text-xs">{v.vin}</td>
                  <td className="px-4 py-3 text-xs text-slate-500">
                    {v.body_type} · {v.fuel_type} · {v.transmission}
                  </td>
                  <td className="px-4 py-3 font-semibold">₹{v.listed_price}</td>
                  <td className="px-4 py-3">
                    <StatusBadge status={v.status} />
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
