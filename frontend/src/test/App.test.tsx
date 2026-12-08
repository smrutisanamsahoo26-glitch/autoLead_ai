import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../App";
import { tokenStorage } from "../api/client";
import { AuthProvider } from "../context/AuthContext";
import { ThemeProvider } from "../context/ThemeContext";
import { ToastProvider } from "../context/ToastContext";

function renderApp(initialPath = "/") {
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <ThemeProvider>
      <ToastProvider>
        <QueryClientProvider client={qc}>
          <MemoryRouter initialEntries={[initialPath]}>
            <AuthProvider>
              <AppRoutes />
            </AuthProvider>
          </MemoryRouter>
        </QueryClientProvider>
      </ToastProvider>
    </ThemeProvider>
  );
}

describe("AutoLead AI React Dashboard", () => {
  beforeEach(() => {
    localStorage.clear();
    vi.restoreAllMocks();
  });

  it("redirects unauthenticated users to /login", async () => {
    renderApp("/");
    await waitFor(() => {
      expect(screen.getByText(/Sign in to your dealership workspace/i)).toBeInTheDocument();
    });
  });

  it("handles login success and renders dashboard KPIs", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/auth/login/")) {
        return new Response(
          JSON.stringify({
            access: "acc-1",
            refresh: "ref-1",
            user: {
              id: "u1",
              email: "owner1@demo.autolead.invalid",
              full_name: "Demo Admin",
              role: "DEALERSHIP_ADMIN",
              dealership: { id: "d1", name: "Apex Motors", slug: "apex", city: "Delhi", currency: "INR" },
              is_active: true,
              created_at: "2026-12-08T00:00:00Z",
            },
          }),
          { status: 200 }
        );
      }
      if (url.endsWith("/dashboard/summary/")) {
        return new Response(
          JSON.stringify({
            dealership_id: "d1",
            total_customers: 30,
            available_inventory: 50,
            conversations: { total: 30, ai_active: 24, pending_approval: 6, human_handover: 0 },
            leads: { total: 30, high_intent: 12 },
            pending_human_reviews: 6,
          }),
          { status: 200 }
        );
      }
      if (url.endsWith("/dashboard/conversions/")) {
        return new Response(
          JSON.stringify({
            total_leads: 30,
            won_leads: 6,
            lost_leads: 2,
            qualified_leads: 10,
            conversion_rate_percent: 20.0,
            avg_buying_intent_score: 0.72,
          }),
          { status: 200 }
        );
      }
      if (url.endsWith("/monitoring/overview/")) {
        return new Response(
          JSON.stringify({
            agent_runs: { total: 10, blocked: 1, human_handovers: 2, handover_rate: 0.2 },
            model_calls: { total: 25, total_cost_usd: "0.0450", avg_latency_ms: 120 },
            security_events: { total: 1, blocked: 1 },
          }),
          { status: 200 }
        );
      }
      return new Response(JSON.stringify({ results: [] }), { status: 200 });
    });
    vi.stubGlobal("fetch", fetchMock);

    renderApp("/login");
    fireEvent.change(screen.getByLabelText(/Email/i), {
      target: { value: "owner1@demo.autolead.invalid" },
    });
    fireEvent.change(screen.getByLabelText(/Password/i), {
      target: { value: "DemoPass123!" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Sign in/i }));

    await waitFor(() => {
      expect(screen.getByText("Dealership Dashboard")).toBeInTheDocument();
      expect(screen.getByText("20%")).toBeInTheDocument();
      expect(screen.getByText("$0.0450")).toBeInTheDocument();
      expect(screen.getByLabelText("Open navigation")).toBeInTheDocument();
    });
  });

  it("displays API error state when dashboard fetch fails", async () => {
    tokenStorage.setTokens("acc-1", "ref-1");
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith("/auth/me/")) {
          return new Response(
            JSON.stringify({
              id: "u1",
              email: "owner1@demo.autolead.invalid",
              full_name: "Demo Admin",
              role: "DEALERSHIP_ADMIN",
              dealership: { id: "d1", name: "Apex Motors", slug: "apex", city: "Delhi", currency: "INR" },
              is_active: true,
              created_at: "2026-12-08T00:00:00Z",
            }),
            { status: 200 }
          );
        }
        return new Response(
          JSON.stringify({ error: { code: "server_error", message: "Backend unavailable" } }),
          { status: 500 }
        );
      })
    );

    renderApp("/");
    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent("Backend unavailable");
    });
  });

  it("handles HumanLoop edit and approve interaction", async () => {
    tokenStorage.setTokens("acc-1", "ref-1");
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/auth/me/")) {
        return new Response(
          JSON.stringify({
            id: "u1",
            email: "mgr@demo.autolead.invalid",
            full_name: "Manager",
            role: "SALES_MANAGER",
            dealership: { id: "d1", name: "Apex Motors", slug: "apex", city: "Delhi", currency: "INR" },
            is_active: true,
            created_at: "2026-12-08T00:00:00Z",
          }),
          { status: 200 }
        );
      }
      if (url.endsWith("/reviews/pending/")) {
        return new Response(
          JSON.stringify({
            count: 1,
            results: [
              {
                id: "rev-1",
                reason: "discount_requested",
                drafted_response: "Draft offer",
                final_response: "",
                status: "pending",
                reviewer: null,
                reviewed_at: null,
                created_at: "2026-12-08T00:00:00Z",
              },
            ],
          }),
          { status: 200 }
        );
      }
      if (url.endsWith("/reviews/rev-1/edit/") && init?.method === "POST") {
        return new Response(JSON.stringify({ id: "rev-1", status: "edited_approved" }), {
          status: 200,
        });
      }
      return new Response(JSON.stringify({ results: [] }), { status: 200 });
    });
    vi.stubGlobal("fetch", fetchMock);

    renderApp("/approvals");
    await waitFor(() => {
      expect(screen.getByText(/Reason: discount_requested/i)).toBeInTheDocument();
    });

    const textarea = screen.getByLabelText("Response draft for rev-1");
    fireEvent.change(textarea, { target: { value: "Approved ₹25,000 loyalty offer." } });
    fireEvent.click(screen.getByRole("button", { name: /Save Edit & Approve/i }));

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining("/reviews/rev-1/edit/"),
        expect.objectContaining({
          method: "POST",
          body: JSON.stringify({ final_response: "Approved ₹25,000 loyalty offer." }),
        })
      );
    });
  });
});
