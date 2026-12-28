#!/usr/bin/env python3
"""Aggregate the regression corpus into the cost ledger (exit criterion #3).

Reads evidence/corpus_regression/manifest.json + negatives.json and writes
cost_ledger.json: measured wall time and cost per delivered minute on the
current machine, per segment and in total. Nothing is estimated except the USD
rate, which is the documented reference rate (CPU-hour) and is labelled.
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence" / "corpus_regression"
manifest = json.loads((EV / "manifest.json").read_text())
negatives = json.loads((EV / "negatives.json").read_text())

segments = []
for domain, record in sorted(manifest.items()):
    ledger = record.get("ledger") or {}
    video = record.get("video") or {}
    segments.append({
        "domain": domain,
        "language": record["plan"]["language"],
        "scene_pack": record["plan"]["scene_pack"]["id"],
        "video_seconds": video.get("video_duration_s"),
        "av_diff_s": video.get("av_diff_s"),
        "video_bitrate_bps": video.get("video_bitrate"),
        "captions": record["captions"]["count"],
        "caption_confidence_min": min(record["captions"]["language_confidences"] or [0]),
        "scenes": [{"id": s["id"], "timing_method": s["timing_method"]} for s in record["scenes"]],
        "gates_total": record["gates"]["total"],
        "gates_failed": record["gates"]["failed"],
        "workflow_seconds": ledger.get("total_seconds"),
        "estimated_cost_usd": ledger.get("estimated_cost_usd"),
        "negative_control": negatives.get(domain),
    })

delivered_seconds = sum(s["video_seconds"] or 0 for s in segments)
workflow_seconds = sum(s["workflow_seconds"] or 0 for s in segments)
cost_usd = sum(s["estimated_cost_usd"] or 0 for s in segments)
per_minute_seconds = workflow_seconds / (delivered_seconds / 60)
per_minute_cost = cost_usd / (delivered_seconds / 60)

out = {
    "reference_rate": {
        "cpu_cost_usd_per_hour": 0.122,
        "source": "documented reference rate (2 vCPU / 4.1 GiB, no GPU); "
                  "only the USD figure is a reference rate, seconds are measured",
    },
    "segments": segments,
    "totals": {
        "segments": len(segments),
        "delivered_seconds": round(delivered_seconds, 3),
        "delivered_minutes": round(delivered_seconds / 60, 3),
        "workflow_seconds": round(workflow_seconds, 3),
        "workflow_minutes": round(workflow_seconds / 60, 3),
        "estimated_cost_usd": round(cost_usd, 6),
    },
    "per_delivered_minute": {
        "workflow_seconds": round(per_minute_seconds, 2),
        "estimated_cost_usd": round(per_minute_cost, 6),
    },
    "all_gates_green": all(not s["gates_failed"] and s["gates_failed"] == [] for s in segments),
    "negative_controls_caught": sum(1 for s in segments
                                    if (s["negative_control"] or {}).get("valid") is False),
    "negative_controls_total": len(segments),
}
(EV / "cost_ledger.json").write_text(json.dumps(out, indent=2, ensure_ascii=False))
print(json.dumps({k: out[k] for k in ("totals", "per_delivered_minute",
                                     "all_gates_green", "negative_controls_caught")},
                 indent=2, ensure_ascii=False))
