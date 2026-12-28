import StatusBadge, { stateLabel } from "../components/StatusBadge";
import type { Engine, Health, Meta, Project } from "../api/types";
import { formatBytes } from "../api/client";

export default function Dashboard({
  loading, health, meta, engines, projects, onOpenProject, onRefresh,
}: {
  loading: boolean;
  health: Health | null;
  meta: Meta | null;
  engines: Engine[];
  projects: Project[];
  onOpenProject: (id: string) => void;
  onRefresh: () => void;
}) {
  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h2 className="page-title">Command Center</h2>
          <p className="muted">System status, engine health and recent production projects.</p>
        </div>
        <button className="button" onClick={onRefresh}>Refresh</button>
      </div>

      {loading && <p className="muted">Loading…</p>}

      <div className="stat-grid">
        <div className="stat-card">
          <span className="stat-label">API</span>
          <span className="stat-value">{health ? stateLabel(health.status) : "offline"}</span>
        </div>
        <div className="stat-card">
          <span className="stat-label">Projects</span>
          <span className="stat-value">{projects.length}</span>
        </div>
        <div className="stat-card">
          <span className="stat-label">Engines</span>
          <span className="stat-value">{meta?.engines ?? engines.length}</span>
        </div>
        <div className="stat-card">
          <span className="stat-label">Quota / project</span>
          <span className="stat-value small">{meta ? formatBytes(meta.project_quota_bytes) : "—"}</span>
        </div>
      </div>

      <section className="card">
        <div className="card-head">
          <h3 className="card-title">Engine health</h3>
          <span className="muted">real checks, not status labels</span>
        </div>
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr><th>Engine</th><th>Version</th><th>Status</th><th>Detail</th></tr>
            </thead>
            <tbody>
              {engines.map((engine) => (
                <tr key={engine.id}>
                  <td>{engine.name}</td>
                  <td className="mono">{engine.version}</td>
                  <td><StatusBadge state={engine.health?.status ?? "unknown"} /></td>
                  <td className="muted">{engine.health?.detail}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className="card">
        <div className="card-head">
          <h3 className="card-title">Recent projects</h3>
        </div>
        {projects.length === 0 ? (
          <p className="muted">No projects yet. Create one to upload assets and run jobs.</p>
        ) : (
          <ul className="list">
            {projects.slice(0, 6).map((project) => (
              <li key={project.id} className="list-item">
                <div>
                  <strong>{project.name}</strong>
                  <p className="muted">{project.description ?? "No description"}</p>
                </div>
                <div className="list-meta">
                  <span>{project.asset_count} assets</span>
                  <span>{project.job_count} jobs</span>
                  <button className="button small" onClick={() => onOpenProject(project.id)}>Open</button>
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
