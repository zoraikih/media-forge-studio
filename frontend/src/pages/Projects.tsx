import { useState } from "react";
import type { Project } from "../api/types";

export default function Projects({
  projects, loading, onCreate, onOpen, onRefresh,
}: {
  projects: Project[];
  loading: boolean;
  onCreate: (name: string, description?: string) => Promise<void>;
  onOpen: (id: string) => void;
  onRefresh: () => void;
}) {
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await onCreate(name, description || undefined);
      setName("");
      setDescription("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not create project");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h2 className="page-title">Projects</h2>
          <p className="muted">Create a project, then upload assets and dispatch jobs.</p>
        </div>
        <button className="button" onClick={onRefresh}>Refresh</button>
      </div>

      <form className="card form" onSubmit={submit}>
        <h3 className="card-title">New project</h3>
        <label className="field">
          <span>Name</span>
          <input
            value={name}
            onChange={(event) => setName(event.target.value)}
            placeholder="Water cycle explainer"
            required
            maxLength={200}
          />
        </label>
        <label className="field">
          <span>Description</span>
          <textarea
            value={description}
            onChange={(event) => setDescription(event.target.value)}
            placeholder="60 s educational video, English narration, Arabic subtitles"
            maxLength={2000}
          />
        </label>
        {error && <div className="banner banner-error">{error}</div>}
        <button className="button primary" type="submit" disabled={busy || !name.trim()}>
          {busy ? "Creating…" : "Create project"}
        </button>
      </form>

      <section className="card">
        <div className="card-head">
          <h3 className="card-title">All projects</h3>
          <span className="muted">{loading ? "loading…" : `${projects.length} total`}</span>
        </div>
        {projects.length === 0 ? (
          <p className="muted">No projects yet.</p>
        ) : (
          <ul className="list">
            {projects.map((project) => (
              <li key={project.id} className="list-item">
                <div>
                  <strong>{project.name}</strong>
                  <p className="muted">{project.description ?? "No description"}</p>
                </div>
                <div className="list-meta">
                  <span>{project.asset_count} assets</span>
                  <span>{project.job_count} jobs</span>
                  <button className="button small" onClick={() => onOpen(project.id)}>Open</button>
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
