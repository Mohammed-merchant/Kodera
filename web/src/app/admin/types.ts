// Shapes of admin endpoints that return plain JSON objects (not typed in the OpenAPI schema).

export type AgentConfig = {
  template?: string;
  agent_name?: string;
  business_name?: string;
  greeting?: string;
  instructions?: string;
  languages?: ("en" | "hi" | "gu")[];
  actions?: string[];
  transfer_number?: string;
  faqs?: { q: string; a: string }[];
  [k: string]: unknown;
};
export type AgentVersion = { id: number; version: number; config: AgentConfig; status: string; note: string; created_at: string };
export type AgentData = { live: AgentVersion | null; versions: AgentVersion[] };
export type Limits = {
  plan: { key: string; included_minutes: number; max_concurrent_calls: number };
  override: { included_minutes: number | null; max_concurrent_calls: number | null; soft_warning_pct: number; hard_block: boolean };
  effective: { included_minutes: number; max_concurrent_calls: number; soft_warning_pct: number; hard_block: boolean };
  minutes_this_month: number;
};
export type TemplateInfo = { key: string; name: string; description: string; versions: { version: number; status: string; default_greeting: string; sample_instructions: string }[] };

export const ACTIONS = [
  { value: "book_appointment", label: "Book appointments" },
  { value: "take_message", label: "Take a message" },
  { value: "capture_lead", label: "Capture leads" },
  { value: "transfer_to_human", label: "Transfer to a person" },
] as const;
export const LANGUAGES = [
  { value: "en", label: "English" },
  { value: "hi", label: "Hindi" },
  { value: "gu", label: "Gujarati" },
] as const;
