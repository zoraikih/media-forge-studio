/** API contracts mirrored from backend/app/schemas/__init__.py. */

export type JobState =
  | "queued" | "preparing" | "running" | "validating"
  | "completed" | "failed" | "cancelled";

export type WorkflowState =
  | "proposed" | "approved" | "rejected" | "executing"
  | "completed" | "failed" | "cancelled";

export interface Health {
  status: string;
  version: string;
  database: string;
  timestamp: string;
}

export interface Meta {
  api_version: string;
  app_version: string;
  auth_mode: string;
  upload_max_bytes: number;
  project_quota_bytes: number;
  job_runner_enabled: boolean;
  engines: number;
  skills: number;
}

export interface Project {
  id: string;
  name: string;
  description: string | null;
  created_at: string;
  updated_at: string;
  asset_count: number;
  job_count: number;
  workflow_count: number;
}

export interface Asset {
  id: string;
  project_id: string;
  original_name: string;
  content_type: string;
  size_bytes: number;
  checksum_sha256: string;
  kind: string;
  role: string;
  status: string;
  metadata: Record<string, unknown>;
  created_at: string;
  download_url: string | null;
}

export interface JobOutput {
  id: number;
  job_id: string;
  asset_id: string;
  label: string;
  created_at: string;
}

export interface Job {
  id: string;
  project_id: string;
  asset_id: string | null;
  workflow_id?: string | null;
  node_id?: string | null;
  kind: string;
  state: JobState;
  params: Record<string, unknown>;
  result: Record<string, unknown>;
  error_code: string | null;
  error_message: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  updated_at: string;
  outputs: JobOutput[];
}

export interface EngineHealth {
  status: "ok" | "degraded" | "error" | "unknown";
  detail: string;
}

export interface Engine {
  id: string;
  name: string;
  adapter: string;
  version: string;
  capabilities: Record<string, unknown>;
  enabled: boolean;
  description: string | null;
  health: EngineHealth | null;
  checked_at: string | null;
}

export interface Skill {
  id: string;
  name: string;
  group: string;
  version: string;
  description: string | null;
  engine: string | null;
  source: string;
  metadata: Record<string, unknown>;
  enabled: boolean;
  created_at: string;
  updated_at: string;
}

export interface Workflow {
  id: string;
  project_id: string;
  title: string;
  prompt: string;
  template: string;
  source: string;
  model: string | null;
  plan: {
    version?: number;
    template?: string;
    scenes?: Array<{ id: string; kind: string; label: string; start?: number; end?: number }>;
    scene_pack?: { id: string; version: string } | null;
    nodes?: Array<{ id: string; op: string; engine: string; depends_on: string[] }>;
    planner?: { source?: string; model?: string | null };
  };
  nodes: Record<string, { state: string; job_id: string | null; outputs: string[]; job_state?: string }>;
  state: WorkflowState;
  error_code: string | null;
  error_message: string | null;
  created_at: string;
  approved_at: string | null;
  executed_at: string | null;
  finished_at: string | null;
  result: Record<string, unknown>;
}
