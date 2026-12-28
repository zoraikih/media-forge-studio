import { useCallback, useEffect, useState } from "react";
import api, { formatBytes, restoreToken, setToken } from "./api/client";
import type { Asset, Engine, Health, Job, Meta, Project, Skill, Workflow } from "./api/types";
import Dashboard from "./pages/Dashboard";
import ProjectDetail from "./pages/ProjectDetail";
import Projects from "./pages/Projects";
import Skills from "./pages/Skills";
import StatusBadge, { stateLabel } from "./components/StatusBadge";

type Route =
  | { name: "command" }
  | { name: "projects" }
  | { name: "project"; id: string }
  | { name: "skills" }
  | { name: "workflow"; id: string };

function parseRoute(): Route {
  const hash = window.location.hash.replace(/^#\/?/, "");
  const parts = hash.split("/").filter(Boolean);
  if (parts[0] === "projects" && parts[1]) return { name: "project", id: parts[1] };
  if (parts[0] === "projects") return { name: "projects" };
  if (parts[0] === "skills") return { name: "skills" };
  if (parts[0] === "workflows" && parts[1]) return { name: "workflow", id: parts[1] };
  return { name: "command" };
}

function navigate(hash: string): void {
  window.location.hash = hash;
}

export default function App() {
  const [route, setRoute] = useState<Route>(parseRoute);
  const [health, setHealth] = useState<Health | null>(null);
  const [meta, setMeta] = useState<Meta | null>(null);
  const [engines, setEngines] = useState<Engine[]>([]);
  const [projects, setProjects] = useState<Project[]>([]);
  const [skills, setSkills] = useState<Skill[]>([]);
  const [project, setProject] = useState<Project | null>(null);
  const [assets, setAssets] = useState<Asset[]>([]);
  const [jobs, setJobs] = useState<Job[]>([]);
  const [selectedJobId, setSelectedJobId] = useState<string | null>(null);
  const [workflow, setWorkflow] = useState<Workflow | null>(null);
  const [loading, setLoading] = useState(true);
  const [banner, setBanner] = useState<string | null>(null);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const token = params.get("token");
    if (token) setToken(token);
    else restoreToken();
    const onHash = () => setRoute(parseRoute());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  const refreshSystem = useCallback(async () => {
    setLoading(true);
    try {
      const [healthData, metaData, engineList, projectList, skillList] = await Promise.all([
        api.health(), api.meta(), api.engines(), api.projects(), api.skills(),
      ]);
      setHealth(healthData);
      setMeta(metaData);
      setEngines(engineList);
      setProjects(projectList);
      setSkills(skillList);
      setBanner(null);
    } catch (error) {
      setBanner(error instanceof Error ? error.message : "Failed to reach the API");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { void refreshSystem(); }, [refreshSystem]);

  const refreshProject = useCallback(async (projectId: string) => {
    try {
      const [projectData, assetList, jobList] = await Promise.all([
        api.project(projectId), api.assets(projectId), api.jobs(projectId),
      ]);
      setProject(projectData);
      setAssets(assetList);
      setJobs(jobList);
    } catch (error) {
      setBanner(error instanceof Error ? error.message : "Failed to load project");
    }
  }, []);

  useEffect(() => {
    if (route.name === "project") { void refreshProject(route.id); setSelectedJobId(null); }
    if (route.name === "workflow") { api.workflow(route.id).then(setWorkflow).catch(() => setWorkflow(null)); }
    if (route.name === "command" || route.name === "projects" || route.name === "skills") {
      void refreshSystem();
    }
  }, [route, refreshProject, refreshSystem]);

  useEffect(() => {
    const active = jobs.some((job) => !["completed", "failed", "cancelled"].includes(job.state));
    if (!active || route.name !== "project") return;
    const timer = window.setInterval(() => { void refreshProject(route.id); }, 2000);
    return () => window.clearInterval(timer);
  }, [jobs, route, refreshProject]);

  const createProject = async (name: string, description?: string) => {
    const created = await api.createProject(name, description);
    await refreshSystem();
    navigate(`#/projects/${created.id}`);
  };

  const upload = async (projectId: string, file: File, onProgress: (fraction: number) => void) => {
    await api.uploadAsset(projectId, file, onProgress);
    await refreshProject(projectId);
  };

  const createJob = async (projectId: string, kind: string, assetId: string,
                           params: Record<string, unknown>) => {
    const job = await api.createJob(projectId, kind, assetId, params);
    setSelectedJobId(job.id);
    await refreshProject(projectId);
  };

  const planWorkflow = async (projectId: string, prompt: string, assetId: string) => {
    const workflow = await api.planWorkflow(projectId, prompt, assetId, true);
    navigate(`#/workflows/${workflow.id}`);
  };

  const approveAndExecute = async (workflowId: string) => {
    await api.approveWorkflow(workflowId);
    const executing = await api.executeWorkflow(workflowId);
    setWorkflow(executing);
  };

  return (
    <div className="app-shell">
      <header className="topbar">
        <button className="brand" onClick={() => navigate("#/command")}>
          MEDIA <span>FORGE</span>
        </button>
        <nav className="nav">
          <button
            className={`nav-link ${route.name === "command" ? "active" : ""}`}
            onClick={() => navigate("#/command")}
          >Command</button>
          <button
            className={`nav-link ${route.name === "projects" || route.name === "project" ? "active" : ""}`}
            onClick={() => navigate("#/projects")}
          >Projects</button>
          <button
            className={`nav-link ${route.name === "skills" ? "active" : ""}`}
            onClick={() => navigate("#/skills")}
          >Skills</button>
        </nav>
        <div className="topbar-meta">
          <span className={`badge badge-${health?.status ?? "unknown"}`}>
            {stateLabel(health?.status ?? "unknown")}
          </span>
          <span className="muted mono">v{health?.version ?? "—"}</span>
        </div>
      </header>

      {banner && <div className="banner banner-error">{banner}</div>}

      <main className="content">
        {route.name === "command" && (
          <Dashboard
            loading={loading}
            health={health}
            meta={meta}
            engines={engines}
            projects={projects}
            onOpenProject={(id) => navigate(`#/projects/${id}`)}
            onRefresh={() => void refreshSystem()}
          />
        )}
        {route.name === "projects" && (
          <Projects
            projects={projects}
            loading={loading}
            onCreate={createProject}
            onOpen={(id) => navigate(`#/projects/${id}`)}
            onRefresh={() => void refreshSystem()}
          />
        )}
        {route.name === "project" && (
          <ProjectDetail
            projectId={route.id}
            project={project}
            assets={assets}
            jobs={jobs}
            selectedJobId={selectedJobId}
            onSelectJob={(id) => setSelectedJobId(id)}
            onBack={() => navigate("#/projects")}
            onUpload={(file, onProgress) => upload(route.id, file, onProgress)}
            onCreateJob={(kind, assetId, params) => createJob(route.id, kind, assetId, params)}
            onRefresh={() => void refreshProject(route.id)}
            onPlanWorkflow={(prompt, assetId) => planWorkflow(route.id, prompt, assetId)}
          />
        )}
        {route.name === "skills" && (
          <Skills
            skills={skills}
            engines={engines}
            onCreate={async (skill) => {
              await api.createSkill(skill);
              await refreshSystem();
            }}
            onToggle={async (skill) => {
              await api.setSkillEnabled(skill.id, !skill.enabled);
              await refreshSystem();
            }}
          />
        )}
        {route.name === "workflow" && workflow && (
          <section className="stack" aria-label="Workflow detail">
            <div className="page-head">
              <div>
                <h2 className="page-title">{workflow.title}</h2>
                <p className="muted mono">{workflow.id}</p>
              </div>
              <StatusBadge state={workflow.state} />
            </div>
            <div className="card">
              <div className="card-head">
                <h3 className="card-title">Plan</h3>
                <span className="muted">
                  {workflow.source}{workflow.model ? ` · ${workflow.model}` : ""}
                  {workflow.plan?.scene_pack ? ` · pack ${workflow.plan.scene_pack.id}` : ""}
                </span>
              </div>
              <p className="muted">{workflow.prompt}</p>
              <ul className="asset-list">
                {(workflow.plan?.scenes ?? []).map((scene) => (
                  <li key={scene.id} className="asset-item">
                    <div className="asset-body">
                      <strong className="asset-name">{scene.label} ({scene.kind})</strong>
                      <p className="muted mono">{scene.start ?? "—"}s → {scene.end ?? "—"}s</p>
                    </div>
                  </li>
                ))}
              </ul>
              {workflow.state === "proposed" && (
                <button className="button" onClick={() => void approveAndExecute(workflow.id)}>
                  Approve and execute
                </button>
              )}
            </div>
            <div className="card">
              <div className="card-head">
                <h3 className="card-title">Nodes</h3>
              </div>
              <ul className="asset-list">
                {Object.entries(workflow.nodes).map(([nodeId, node]) => (
                  <li key={nodeId} className="asset-item">
                    <div className="asset-body">
                      <strong className="asset-name">{nodeId}</strong>
                    </div>
                    <StatusBadge state={node.job_state ?? node.state} />
                  </li>
                ))}
              </ul>
            </div>
            {workflow.result && Object.keys(workflow.result).length > 0 && (
              <div className="card">
                <div className="card-head">
                  <h3 className="card-title">Result</h3>
                </div>
                {(() => {
                  const ledger = (workflow.result?.ledger ?? null) as Record<string, unknown> | null;
                  if (!ledger) return null;
                  return (
                    <p className="muted">
                      Ledger: {String(ledger.total_seconds ?? "—")}s compute ·
                      estimated ${String(ledger.estimated_cost_usd ?? "—")}
                    </p>
                  );
                })()}
                <details className="details">
                  <summary>Deliverables</summary>
                  <pre className="mono">{JSON.stringify(workflow.result, null, 2).slice(0, 1500)}</pre>
                </details>
              </div>
            )}
          </section>
        )}
        {route.name === "workflow" && !workflow && (
          <p className="muted">Loading workflow…</p>
        )}
      </main>

      <footer className="footer">
        <span className="muted">MEDIA FORGE · one studio, natural-language control, real outputs</span>
        <span className="muted mono">
          {meta ? `${meta.engines} engines · ${meta.skills} skills · quota ${formatBytes(meta.project_quota_bytes)}` : ""}
        </span>
      </footer>
    </div>
  );
}
