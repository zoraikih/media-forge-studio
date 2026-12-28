import { useRef, useState } from "react";
import { formatBytes } from "../api/client";
import type { Asset, Job, Project } from "../api/types";
import JobDetail from "../components/JobDetail";
import StatusBadge from "../components/StatusBadge";

export default function ProjectDetail({
  projectId, project, assets, jobs, selectedJobId,
  onSelectJob, onBack, onUpload, onCreateJob, onRefresh, onPlanWorkflow,
}: {
  projectId: string;
  project: Project | null;
  assets: Asset[];
  jobs: Job[];
  selectedJobId: string | null;
  onSelectJob: (id: string) => void;
  onBack: () => void;
  onUpload: (file: File, onProgress: (fraction: number) => void) => Promise<void>;
  onCreateJob: (kind: string, assetId: string, params: Record<string, unknown>) => Promise<void>;
  onRefresh: () => void;
  onPlanWorkflow?: (prompt: string, assetId: string) => Promise<void>;
}) {
  const [dragging, setDragging] = useState(false);
  const [progress, setProgress] = useState<number | null>(null);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [kind, setKind] = useState("probe");
  const [assetId, setAssetId] = useState("");
  const [codec, setCodec] = useState("aac");
  const [bitrate, setBitrate] = useState(192);
  const [jobError, setJobError] = useState<string | null>(null);
  const [prompt, setPrompt] = useState("");
  const [planError, setPlanError] = useState<string | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);

  const submitPlan = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!onPlanWorkflow) return;
    setPlanError(null);
    try {
      const targetAsset = assets[0]?.id;
      if (!targetAsset) throw new Error("Upload a narration asset first");
      await onPlanWorkflow(prompt, targetAsset);
    } catch (err) {
      setPlanError(err instanceof Error ? err.message : "Planning failed");
    }
  };

  const upload = async (file: File) => {
    setProgress(0);
    setUploadError(null);
    try {
      await onUpload(file, setProgress);
    } catch (err) {
      setUploadError(err instanceof Error ? err.message : "Upload failed");
    } finally {
      setProgress(null);
    }
  };

  const submitJob = async (event: React.FormEvent) => {
    event.preventDefault();
    setJobError(null);
    try {
      const targetAsset = assetId || assets[0]?.id;
      if (!targetAsset) throw new Error("Upload an asset first");
      await onCreateJob(
        kind,
        targetAsset,
        kind === "extract_audio" ? { codec, bitrate_kbps: Number(bitrate) } : {},
      );
    } catch (err) {
      setJobError(err instanceof Error ? err.message : "Could not create job");
    }
  };

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <button className="link-button" onClick={onBack}>← All projects</button>
          <h2 className="page-title">{project?.name ?? "Project"}</h2>
          <p className="muted mono">{projectId}</p>
        </div>
        <button className="button" onClick={onRefresh}>Refresh</button>
      </div>

      <section
        className={`dropzone ${dragging ? "dragging" : ""}`}
        onDragOver={(event) => { event.preventDefault(); setDragging(true); }}
        onDragLeave={() => setDragging(false)}
        onDrop={(event) => {
          event.preventDefault();
          setDragging(false);
          const file = event.dataTransfer.files?.[0];
          if (file) void upload(file);
        }}
        onClick={() => fileInput.current?.click()}
        role="button"
        tabIndex={0}
        aria-label="Upload media asset"
      >
        <input
          ref={fileInput}
          type="file"
          accept=".mp4,.mov,.webm,.mp3,.wav,.aac,.flac,.png,.jpg,.jpeg,.webp,.srt,.vtt,.json,.txt"
          hidden
          onChange={(event) => {
            const file = event.target.files?.[0];
            if (file) void upload(file);
            event.target.value = "";
          }}
        />
        <strong>Drop media here or tap to upload</strong>
        <p className="muted">MP4, WebM, MP3, WAV, PNG, SRT, JSON — validated by content, not just extension</p>
        {progress !== null && (
          <div className="progress" role="progressbar" aria-valuenow={Math.round(progress * 100)} aria-valuemin={0} aria-valuemax={100}>
            <div className="progress-bar" style={{ width: `${Math.round(progress * 100)}%` }} />
          </div>
        )}
        {uploadError && <div className="banner banner-error">{uploadError}</div>}
      </section>

      <div className="split">
        <section className="card">
          <div className="card-head">
            <h3 className="card-title">Assets</h3>
            <span className="muted">{assets.length}</span>
          </div>
          {assets.length === 0 ? (
            <p className="muted">No assets yet. Upload a video, audio file, image or subtitle file.</p>
          ) : (
            <ul className="asset-list">
              {assets.map((asset) => {
                const duration = (asset.metadata as { duration_s?: number }).duration_s;
                return (
                  <li key={asset.id} className="asset-item">
                    <div className="asset-icon" aria-hidden="true">{asset.kind.slice(0, 1).toUpperCase()}</div>
                    <div className="asset-body">
                      <strong className="asset-name">{asset.original_name}</strong>
                      <p className="muted">
                        {asset.kind} · {formatBytes(asset.size_bytes)}
                        {duration ? ` · ${duration.toFixed(2)} s` : ""} · {asset.status}
                      </p>
                    </div>
                    <a className="button small" href={`/api/v1/assets/${asset.id}/download`}>Download</a>
                  </li>
                );
              })}
            </ul>
          )}
        </section>

        <section className="card">
          <h3 className="card-title">New job</h3>
          <form className="form" onSubmit={submitJob}>
            <label className="field">
              <span>Operation</span>
              <select value={kind} onChange={(event) => setKind(event.target.value)}>
                <option value="probe">Probe metadata (ffprobe)</option>
                <option value="extract_audio">Extract audio (ffmpeg)</option>
              </select>
            </label>
            <label className="field">
              <span>Input asset</span>
              <select value={assetId || assets[0]?.id || ""} onChange={(event) => setAssetId(event.target.value)}>
                {assets.map((asset) => (
                  <option key={asset.id} value={asset.id}>{asset.original_name}</option>
                ))}
              </select>
            </label>
            {kind === "extract_audio" && (
              <div className="field-row">
                <label className="field">
                  <span>Codec</span>
                  <select value={codec} onChange={(event) => setCodec(event.target.value)}>
                    <option value="aac">AAC (.m4a)</option>
                    <option value="mp3">MP3</option>
                    <option value="wav">WAV (PCM)</option>
                  </select>
                </label>
                <label className="field">
                  <span>Bitrate (kb/s)</span>
                  <input type="number" min={64} max={320} step={32} value={bitrate}
                    onChange={(event) => setBitrate(Number(event.target.value))} />
                </label>
              </div>
            )}
            {jobError && <div className="banner banner-error">{jobError}</div>}
            <button className="button primary" type="submit" disabled={assets.length === 0}>
              Create job
            </button>
          </form>
        </section>
      </div>

      {onPlanWorkflow && (
        <section className="card">
          <h3 className="card-title">Plan a video (natural language)</h3>
          <form className="form" onSubmit={submitPlan}>
            <label className="field">
              <span>Request</span>
              <textarea
                rows={3}
                value={prompt}
                onChange={(event) => setPrompt(event.target.value)}
                placeholder="Create a 30-second Arabic educational video about the water cycle with captions and a 3D intro."
              />
            </label>
            <p className="muted">
              The planner proposes the workflow for review; nothing executes before approval.
              Requests outside the registered scene packs are refused.
            </p>
            {planError && <div className="banner banner-error">{planError}</div>}
            <button className="button primary" type="submit" disabled={assets.length === 0 || !prompt.trim()}>
              Plan workflow
            </button>
          </form>
        </section>
      )}

      <section className="card">
        <div className="card-head">
          <h3 className="card-title">Jobs</h3>
          <span className="muted">{jobs.length}</span>
        </div>
        {jobs.length === 0 ? (
          <p className="muted">No jobs yet. Jobs are validated by ffprobe before they count as complete.</p>
        ) : (
          <ul className="list">
            {jobs.map((job) => (
              <li key={job.id} className="list-item">
                <button className={`job-row ${selectedJobId === job.id ? "selected" : ""}`} onClick={() => onSelectJob(job.id)}>
                  <span className="mono">{job.kind}</span>
                  <StatusBadge state={job.state} />
                  <span className="muted">{new Date(job.created_at).toLocaleTimeString()}</span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>

      {selectedJobId && <JobDetail jobId={selectedJobId} />}
    </div>
  );
}
