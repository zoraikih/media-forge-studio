import { useState } from "react";
import type { Engine, Skill } from "../api/types";
import StatusBadge from "../components/StatusBadge";

const GROUPS = ["video", "audio", "image", "subtitle", "editing", "3d", "scientific", "qa", "processing"];

export default function Skills({
  skills, engines, onCreate, onToggle,
}: {
  skills: Skill[];
  engines: Engine[];
  onCreate: (skill: {
    name: string; group: string; version: string;
    description?: string; engine?: string | null; metadata?: Record<string, unknown>;
  }) => Promise<void>;
  onToggle: (skill: Skill) => Promise<void>;
}) {
  const [group, setGroup] = useState("");
  const [name, setName] = useState("");
  const [skillGroup, setSkillGroup] = useState("video");
  const [version, setVersion] = useState("1.0.0");
  const [engine, setEngine] = useState("");
  const [error, setError] = useState<string | null>(null);

  const filtered = group ? skills.filter((skill) => skill.group === group) : skills;

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    setError(null);
    try {
      await onCreate({ name, group: skillGroup, version, engine: engine || null });
      setName("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not create skill");
    }
  };

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h2 className="page-title">Skills Registry</h2>
          <p className="muted">
            Skills are validated metadata that guide production — they never execute. Execution belongs to engine adapters.
          </p>
        </div>
      </div>

      <div className="split wide">
        <section className="card">
          <div className="card-head">
            <h3 className="card-title">Registered skills</h3>
            <select value={group} onChange={(event) => setGroup(event.target.value)} aria-label="Filter by group">
              <option value="">All groups</option>
              {GROUPS.map((item) => <option key={item} value={item}>{item}</option>)}
            </select>
          </div>
          {filtered.length === 0 ? (
            <p className="muted">No skills in this group.</p>
          ) : (
            <ul className="list">
              {filtered.map((skill) => (
                <li key={skill.id} className="list-item">
                  <div>
                    <strong>{skill.name}</strong>
                    <p className="muted">{skill.description ?? "No description"}</p>
                    <p className="muted mono">v{skill.version} · {skill.group} · engine: {skill.engine ?? "—"} · {skill.source}</p>
                  </div>
                  <div className="list-meta">
                    <StatusBadge state={skill.enabled ? "ok" : "unknown"} />
                    <button className="button small" onClick={() => onToggle(skill)}>
                      {skill.enabled ? "Disable" : "Enable"}
                    </button>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className="card">
          <h3 className="card-title">Register a skill</h3>
          <form className="form" onSubmit={submit}>
            <label className="field">
              <span>Name</span>
              <input value={name} onChange={(event) => setName(event.target.value)} placeholder="audio-normalize" required />
            </label>
            <div className="field-row">
              <label className="field">
                <span>Group</span>
                <select value={skillGroup} onChange={(event) => setSkillGroup(event.target.value)}>
                  {GROUPS.map((item) => <option key={item} value={item}>{item}</option>)}
                </select>
              </label>
              <label className="field">
                <span>Version</span>
                <input value={version} onChange={(event) => setVersion(event.target.value)} required />
              </label>
            </div>
            <label className="field">
              <span>Engine</span>
              <select value={engine} onChange={(event) => setEngine(event.target.value)}>
                <option value="">No engine (guidance only)</option>
                {engines.map((item) => <option key={item.id} value={item.name}>{item.name}</option>)}
              </select>
            </label>
            {error && <div className="banner banner-error">{error}</div>}
            <button className="button primary" type="submit" disabled={!name.trim()}>Register skill</button>
          </form>
        </section>
      </div>
    </div>
  );
}
