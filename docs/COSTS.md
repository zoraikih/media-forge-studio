# MEDIA FORGE — Phase 2 Cost Implications

**No infrastructure, subscription or paid API was purchased or committed in
Phase 2.** All figures are planning estimates from public list prices checked on
27 December 2026 and are not quotes.

## Baseline deployment (from D-01, recommended Option A/hybrid)

| Item | Estimate | Notes |
|------|----------|-------|
| Compute, 4 vCPU / 8 GB VM | $48–74 / month | DigitalOcean Basic 4/8 $48; Hetzner CPX-class around $74 |
| Separate execution worker | +$48–74 / month if on its own VM | Phase 2 worker runs on the same host in the demo; hybrid topology allows splitting |
| Backups | 20–30% of compute | $9.60–14.40 on a $48 droplet (weekly/daily) |
| Object storage, 100 GB | $1.70–2.65 / month | R2 $0.0185/GB (10 GB free), S3 ~$0.023–0.0265/GB |
| Domain / TLS | $1–2 / month | estimate |
| Managed PostgreSQL (optional) | $15–30 / month | estimate; self-hosted PostgreSQL is $0 software |
| Remotion license | $0 if ≤3 people; $100/month minimum (Automators) if >3 | Company license required above 3 people |

Indicative self-hosted total: ~$60–92/month without a company license, or
~$160–192/month with the Automators minimum. A hybrid topology adds the worker
cost but keeps rendering independent of the control plane.

## Workload-driven costs measured in Phase 2

- **Storage:** the demo deliverable is 26.9 s / 818 KB (~0.81 MB), a Three.js
  3 s scene 0.05–2.4 MB, a Remotion narrated video ~30 MB per hour at demo
  settings. At 100 GB of deliverables, object storage is ~$1.85–2.65/month;
  versioning/replication for backups roughly doubles that.
- **Compute time:** a 23.4 s Arabic narration takes ~52 s of 1080p Remotion
  render on software WebGL, ~13 s WhisperX base on CPU, ~7 s concat and ~1.4 s
  validation. Rendering dominates; a GPU or larger worker pool is the main
  scaling cost, not storage.
- **AI planner:** the platform LLM (glm-4-plus) is used for planning; a plan is
  about 500 tokens (prompt + response) per workflow. This is platform usage,
  not a purchase; if a paid provider is configured later, budget tokens per
  plan. The template planner works with zero AI cost.
- **PostgreSQL:** self-hosted software is free; managed Postgres adds
  $15–30/month. Backup storage for `pg_dump` is negligible relative to media.

## Cost controls in the implementation

- Quotas: 500 MiB per upload, 5 GiB per project (configurable).
- Retention: default 0 (keep forever); configurable retention with dry-run and
  approval-gated deletion.
- Content-addressed storage deduplicates identical uploads.
- Timeouts and per-job workdir cleanup prevent runaway compute and orphan files.
- Remotion runs only inside explicit workflow jobs; no background rendering.

## Recommendations

1. Keep the single VM + worker topology until render demand is measured.
2. Confirm the Remotion license tier for the operating entity before production.
3. Decide self-hosted vs managed PostgreSQL when deployment is approved.
4. Enable retention and lifecycle policies after the retention period is agreed.
5. Do not enable GPU workers until the render queue shows sustained demand.
