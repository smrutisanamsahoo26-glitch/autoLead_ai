export interface PaginatedResponse<T> {
  count: number;
  next: string | null;
  previous: string | null;
  results: T[];
}

export interface DealershipSummary {
  id: string;
  name: string;
  slug: string;
  city: string;
  currency: string;
}

export interface UserProfile {
  id: string;
  email: string;
  full_name: string;
  role: "SUPER_ADMIN" | "DEALERSHIP_ADMIN" | "SALES_MANAGER" | "SALES_AGENT" | "AI_OPERATOR";
  dealership: DealershipSummary | null;
  is_active: boolean;
  created_at: string;
}

export interface LoginResponse {
  access: string;
  refresh: string;
  user: UserProfile;
}

export interface Customer {
  id: string;
  dealership: string;
  full_name: string;
  phone: string;
  email: string;
  preferred_language: string;
  city: string;
  created_at: string;
}

export interface Conversation {
  id: string;
  dealership: string;
  customer: string;
  customer_name: string;
  assigned_to: string | null;
  channel: string;
  mode: "ai_active" | "pending_approval" | "human_handover" | "closed";
  detected_language: string;
  last_message_at: string | null;
  created_at: string;
}

export interface Message {
  id: string;
  conversation: string;
  sender_type: "customer" | "ai" | "salesperson" | "system";
  content: string;
  status: string;
  created_at: string;
}

export interface Lead {
  id: string;
  customer: string;
  customer_name: string;
  conversation: string | null;
  assigned_to: string | null;
  status: string;
  intent_label: string;
  buying_intent_score: string;
  budget_min: string | null;
  budget_max: string | null;
  preferred_body_type: string;
  preferred_fuel_type: string;
  preferred_transmission: string;
  preferred_models: string[];
  timeline: string;
  created_at: string;
}

export interface LeadEvent {
  id: string;
  lead: string;
  event_type: string;
  payload: Record<string, unknown>;
  created_at: string;
}

export interface InventoryVehicle {
  id: string;
  vin: string;
  make: string;
  model: string;
  variant: string;
  year: number;
  body_type: string;
  fuel_type: string;
  transmission: string;
  color: string;
  listed_price: string;
  status: string;
}

export interface WorkflowExecution {
  workflow_id: string;
  id: string;
  task_id: string;
  workflow_type: string;
  status: string;
  current_node: string;
  retry_count: number;
  max_retries: number;
  error_type: string;
  error_message: string;
  created_at: string;
}

export interface HumanReview {
  id: string;
  reason: string;
  drafted_response: string;
  final_response: string;
  status: string;
  reviewer: string | null;
  reviewed_at: string | null;
  created_at: string;
}

export interface EvaluationRun {
  id: string;
  dataset_name: string;
  dataset_version: string;
  provider: string;
  model_name: string;
  status: string;
  is_baseline: boolean;
  regression_detected: boolean;
  regression_details: { regressions?: Array<{ metric: string; baseline: number; current: number; delta: number }> };
  metrics: Record<string, Record<string, unknown>>;
  total_cases: number;
  passed_cases: number;
  created_at: string;
}

export interface LeaderboardRow {
  run_id: string;
  dataset: string;
  provider: string;
  model_name: string;
  prompt_version: string;
  is_baseline: boolean;
  regression_detected: boolean;
  accuracy: number;
  macro_f1: number;
  field_level_accuracy: number;
  policy_compliance_rate: number;
  p95_latency_ms: number;
  cost_per_task_usd: string;
}

export interface SecurityEvent {
  id: string;
  event_type: string;
  severity: string;
  risk_score: string;
  blocked: boolean;
  redacted_excerpt: string;
  matched_rules: string[];
  created_at: string;
}

export interface SecurityPolicy {
  id: string;
  name: string;
  max_input_length: number;
  max_model_calls_per_run: number;
  block_on_injection: boolean;
  mask_pii_in_logs: boolean;
  require_human_approval_for_discounts: boolean;
  require_grounding_validation: boolean;
}

export interface AuditLog {
  id: string;
  action: string;
  resource_type: string;
  resource_id: string;
  trace_id: string;
  created_at: string;
}

export interface DashboardSummary {
  dealership_id: string;
  total_customers: number;
  available_inventory: number;
  conversations: { total: number; ai_active: number; pending_approval: number; human_handover: number };
  leads: { total: number; high_intent: number };
  pending_human_reviews: number;
}

export interface DashboardConversions {
  total_leads: number;
  won_leads: number;
  lost_leads: number;
  qualified_leads: number;
  conversion_rate_percent: number;
  avg_buying_intent_score: number;
}

export interface MonitoringOverview {
  agent_runs: { total: number; blocked: number; human_handovers: number; handover_rate: number };
  model_calls: { total: number; total_cost_usd: string; avg_latency_ms: number };
  security_events: { total: number; blocked: number };
}

export interface MonitoringModelRow {
  provider: string;
  model_name: string;
  call_count: number;
  avg_latency_ms: number;
  total_prompt_tokens: number;
  total_completion_tokens: number;
  total_cost_usd: string;
}

export interface MonitoringWorkers {
  queue_depth: number;
  total_retries: number;
  dead_letter_unresolved: number;
  by_status: Array<{ status: string; count: number }>;
}

export interface MonitoringAgentRun {
  id: string;
  conversation_id: string;
  trace_id: string;
  status: string;
  requires_human_review: boolean;
  total_latency_ms: number;
  node_trace: string[];
  created_at: string;
}

export interface CopilotQueryLog {
  id: string;
  question: string;
  path_used: string;
  tool_or_query_name: string;
  answer: string;
  data_used: Record<string, unknown>;
  date_range: Record<string, unknown>;
  query_metadata: Record<string, unknown>;
  limitations: string;
  chart_data: Array<{ label: string; value: number }>;
  created_at: string;
}
