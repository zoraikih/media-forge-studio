/** Thin API client over fetch. Never hardcodes credentials: the studio token
 * arrives via ?token=... (or localStorage) and is attached per request. */

import type { Asset, Engine, Health, Job, Meta, Project, Skill, Workflow } from "./types";

const API_BASE = "/api/v1";
const TOKEN_KEY = "mediaforge.token";

let currentToken: string | null = null;

export function setToken(token: string | null): void {
  currentToken = token;
  if (token) localStorage.setItem(TOKEN_KEY, token);
  else localStorage.removeItem(TOKEN_KEY);
}

export function restoreToken(): string | null {
  if (!currentToken) currentToken = localStorage.getItem(TOKEN_KEY);
  return currentToken;
}

function headers(json = true): HeadersInit {
  const base: Record<string, string> = {};
  if (currentToken) base["X-API-Key"] = currentToken;
  if (json) base["Content-Type"] = "application/json";
  return base;
}

async function unwrap<T>(response: Response): Promise<T> {
  if (!response.ok) {
    let message = `HTTP ${response.status}`;
    let code = "http_error";
    try {
      const body = await response.json();
      const error = body?.error;
      if (error?.message) message = error.message;
      if (error?.code) code = error.code;
      const details = error?.details;
      if (Array.isArray(details) && details.length) message += `: ${details.join("; ")}`;
    } catch { /* non-JSON error body */ }
    const err = new Error(message) as Error & { code?: string; status?: number };
    err.code = code;
    err.status = response.status;
    throw err;
  }
  return (await response.json()) as T;
}

export const TERMINAL_STATES = ["completed", "failed", "cancelled"];

export function formatTime(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString(undefined, {
    year: "numeric", month: "short", day: "2-digit",
    hour: "2-digit", minute: "2-digit", second: "2-digit",
  });
}

export function formatBytes(bytes: number | null | undefined): string {
  if (bytes === null || bytes === undefined) return "—";
  if (bytes < 1024) return `${bytes} B`;
  const units = ["KB", "MB", "GB", "TB"];
  let value = bytes / 1024;
  let unit = 0;
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024;
    unit += 1;
  }
  return `${value.toFixed(value >= 10 ? 0 : 1)} ${units[unit]}`;
}

export const api = {
  async health(): Promise<Health> {
    const response = await fetch(`${API_BASE}/health`, { headers: headers(false) });
    return unwrap<Health>(response);
  },
  async meta(): Promise<Meta> {
    const response = await fetch(`${API_BASE}/meta`, { headers: headers(false) });
    return unwrap<Meta>(response);
  },
  async engines(): Promise<Engine[]> {
    const response = await fetch(`${API_BASE}/engines`, { headers: headers(false) });
    return unwrap<Engine[]>(response);
  },
  async projects(): Promise<Project[]> {
    const response = await fetch(`${API_BASE}/projects`, { headers: headers() });
    return unwrap<Project[]>(response);
  },
  async createProject(name: string, description?: string): Promise<Project> {
    const response = await fetch(`${API_BASE}/projects`, {
      method: "POST", headers: headers(),
      body: JSON.stringify({ name, description: description ?? null }),
    });
    return unwrap<Project>(response);
  },
  async project(id: string): Promise<Project> {
    const response = await fetch(`${API_BASE}/projects/${id}`, { headers: headers() });
    return unwrap<Project>(response);
  },
  async assets(projectId: string): Promise<Asset[]> {
    const response = await fetch(`${API_BASE}/projects/${projectId}/assets`, { headers: headers() });
    return unwrap<Asset[]>(response);
  },
  async jobs(projectId: string): Promise<Job[]> {
    const response = await fetch(`${API_BASE}/projects/${projectId}/jobs`, { headers: headers() });
    return unwrap<Job[]>(response);
  },
  async getJob(jobId: string): Promise<Job> {
    const response = await fetch(`${API_BASE}/jobs/${jobId}`, { headers: headers() });
    return unwrap<Job>(response);
  },
  async createJob(projectId: string, kind: string, assetId: string,
                  params: Record<string, unknown> = {}): Promise<Job> {
    const response = await fetch(`${API_BASE}/projects/${projectId}/jobs`, {
      method: "POST", headers: headers(),
      body: JSON.stringify({ kind, asset_id: assetId, params }),
    });
    return unwrap<Job>(response);
  },
  async uploadAsset(projectId: string, file: File,
                    onProgress?: (fraction: number) => void): Promise<Asset> {
    return new Promise<Asset>((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      xhr.open("POST", `${API_BASE}/projects/${projectId}/assets`);
      if (currentToken) xhr.setRequestHeader("X-API-Key", currentToken);
      xhr.upload.onprogress = (event) => {
        if (event.lengthComputable && onProgress) onProgress(event.loaded / event.total);
      };
      xhr.onload = () => {
        if (xhr.status >= 200 && xhr.status < 300) {
          try {
            resolve(JSON.parse(xhr.responseText) as Asset);
          } catch (error) {
            reject(error instanceof Error ? error : new Error("upload failed"));
          }
        } else {
          let message = `HTTP ${xhr.status}`;
          try {
            const body = JSON.parse(xhr.responseText);
            if (body?.error?.message) message = body.error.message;
          } catch { /* ignore */ }
          reject(new Error(message));
        }
      };
      xhr.onerror = () => reject(new Error("Upload failed"));
      const form = new FormData();
      form.append("file", file, file.name);
      xhr.send(form);
    });
  },
  async planWorkflow(projectId: string, prompt: string, assetId: string,
                     useAi = true): Promise<Workflow> {
    const response = await fetch(`${API_BASE}/projects/${projectId}/workflows/plan`, {
      method: "POST", headers: headers(),
      body: JSON.stringify({ prompt, asset_id: assetId, use_ai: useAi }),
    });
    return unwrap<Workflow>(response);
  },
  async workflow(id: string): Promise<Workflow> {
    const response = await fetch(`${API_BASE}/workflows/${id}`, { headers: headers() });
    return unwrap<Workflow>(response);
  },
  async approveWorkflow(id: string): Promise<Workflow> {
    const response = await fetch(`${API_BASE}/workflows/${id}/approve`, {
      method: "POST", headers: headers(false),
    });
    return unwrap<Workflow>(response);
  },
  async executeWorkflow(id: string): Promise<Workflow> {
    const response = await fetch(`${API_BASE}/workflows/${id}/execute`, {
      method: "POST", headers: headers(false),
    });
    return unwrap<Workflow>(response);
  },
  async skills(): Promise<Skill[]> {
    const response = await fetch(`${API_BASE}/skills`, { headers: headers() });
    return unwrap<Skill[]>(response);
  },
  async createSkill(skill: {
    name: string; group: string; version: string;
    description?: string; engine?: string | null; metadata?: Record<string, unknown>;
  }): Promise<Skill> {
    const response = await fetch(`${API_BASE}/skills`, {
      method: "POST", headers: headers(),
      body: JSON.stringify({ ...skill, source: "user" }),
    });
    return unwrap<Skill>(response);
  },
  async setSkillEnabled(id: string, enabled: boolean): Promise<Skill> {
    const response = await fetch(`${API_BASE}/skills/${id}`, {
      method: "PATCH", headers: headers(),
      body: JSON.stringify({ enabled }),
    });
    return unwrap<Skill>(response);
  },
  eventsUrl(jobId: string): string {
    const token = currentToken ? `?token=${encodeURIComponent(currentToken)}` : "";
    return `${API_BASE}/jobs/${jobId}/events${token}`;
  },
};

export default api;
