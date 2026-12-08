import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import { AuthProvider, ProtectedRoute } from "./context/AuthContext";
import { ThemeProvider } from "./context/ThemeContext";
import { ToastProvider } from "./context/ToastContext";
import { AgentOpsPage } from "./pages/AgentOpsPage";
import { ApprovalsPage } from "./pages/ApprovalsPage";
import { ConversationsPage } from "./pages/ConversationsPage";
import { CustomersPage } from "./pages/CustomersPage";
import { DashboardPage } from "./pages/DashboardPage";
import { DealerCopilotPage } from "./pages/DealerCopilotPage";
import { EvaluationsPage } from "./pages/EvaluationsPage";
import { InventoryPage } from "./pages/InventoryPage";
import { LeadsPage } from "./pages/LeadsPage";
import { LoginPage } from "./pages/LoginPage";
import { ModelIntelligencePage } from "./pages/ModelIntelligencePage";
import { SecurityAuditPage } from "./pages/SecurityAuditPage";
import { SettingsPage } from "./pages/SettingsPage";
import { WorkflowsPage } from "./pages/WorkflowsPage";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 15_000,
      retry: 1,
    },
  },
});

function ProtectedShell({ children }: { children: React.ReactNode }) {
  return (
    <ProtectedRoute>
      <Layout>{children}</Layout>
    </ProtectedRoute>
  );
}

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/" element={<ProtectedShell><DashboardPage /></ProtectedShell>} />
      <Route path="/customers" element={<ProtectedShell><CustomersPage /></ProtectedShell>} />
      <Route path="/conversations" element={<ProtectedShell><ConversationsPage /></ProtectedShell>} />
      <Route path="/leads" element={<ProtectedShell><LeadsPage /></ProtectedShell>} />
      <Route path="/inventory" element={<ProtectedShell><InventoryPage /></ProtectedShell>} />
      <Route path="/workflows" element={<ProtectedShell><WorkflowsPage /></ProtectedShell>} />
      <Route path="/approvals" element={<ProtectedShell><ApprovalsPage /></ProtectedShell>} />
      <Route path="/models" element={<ProtectedShell><ModelIntelligencePage /></ProtectedShell>} />
      <Route path="/evaluations" element={<ProtectedShell><EvaluationsPage /></ProtectedShell>} />
      <Route path="/security" element={<ProtectedShell><SecurityAuditPage /></ProtectedShell>} />
      <Route path="/agentops" element={<ProtectedShell><AgentOpsPage /></ProtectedShell>} />
      <Route path="/copilot" element={<ProtectedShell><DealerCopilotPage /></ProtectedShell>} />
      <Route path="/settings" element={<ProtectedShell><SettingsPage /></ProtectedShell>} />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}

export default function App() {
  return (
    <ThemeProvider>
      <ToastProvider>
        <QueryClientProvider client={queryClient}>
          <BrowserRouter>
            <AuthProvider>
              <AppRoutes />
            </AuthProvider>
          </BrowserRouter>
        </QueryClientProvider>
      </ToastProvider>
    </ThemeProvider>
  );
}
