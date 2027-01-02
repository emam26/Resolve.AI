"""Local Linux measurement of manifest-aligned cached embedding runtime, not Vercel packaging."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from importlib import metadata
import json
import os
from pathlib import Path
import sys
import time

from .full_quality_benchmark import model_digest

def manifest_versions(path):
    from packaging.requirements import Requirement
    versions = {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        requirement = Requirement(line)
        if requirement.marker and not requirement.marker.evaluate():
            continue
        version = metadata.version(requirement.name)
        if version not in requirement.specifier:
            raise ValueError(f"manifest mismatch: {requirement.name} {version}")
        versions[requirement.name] = version
    return versions

def probe(model_dir, manifest, workers=4, count=40):
    if sys.platform != "linux":
        raise ValueError("run on Linux to use Linux peak RSS units")
    if not 1 <= workers <= 8 or not workers <= count <= 200:
        raise ValueError("require 1–8 workers and workers–200 samples")
    import resource
    versions = manifest_versions(manifest)
    fingerprint = model_digest(model_dir)
    os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", CUDA_VISIBLE_DEVICES="")
    start = time.perf_counter()
    from .semantic import SentenceTransformerEmbeddingProvider
    model = SentenceTransformerEmbeddingProvider(model_name=str(Path(model_dir).resolve()), local_files_only=True)
    query = "What is the return request window?"
    model.embed([query])
    cold_ms = (time.perf_counter() - start) * 1000
    def measure(_):
        started = time.perf_counter()
        vector = model.embed([query])
        if len(vector) != 1 or len(vector[0]) != 384:
            raise ValueError("unexpected embedding dimensions")
        return (time.perf_counter() - started) * 1000
    results = {}
    for concurrency in sorted({1, workers}):
        started = time.perf_counter()
        with ThreadPoolExecutor(max_workers=concurrency) as pool:
            samples = sorted(pool.map(measure, range(count)))
        import math
        results[str(concurrency)] = {
            "samples": count, "p50_ms": samples[math.ceil(count*.5)-1],
            "p95_ms": samples[math.ceil(count*.95)-1],
            "elapsed_ms": (time.perf_counter()-started)*1000,
            "cumulative_process_peak_rss_mib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024,
        }
    if model_digest(model_dir) != fingerprint:
        raise ValueError("model snapshot changed during probe")
    files = [p for p in Path(model_dir).rglob("*") if p.is_file()]
    return {"scope": "local Linux CPU shared-model microbenchmark; no HTTP, no hosted sizing or deployment",
            "manifest_versions": versions, "torch_version": metadata.version("torch"),
            "model_sha256": fingerprint, "model_logical_bytes": sum(p.stat().st_size for p in files),
            "first_embedding_ms": cold_ms, "concurrency": results,
            "python": sys.version.split()[0], "release_approval": False}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, default=Path("backend/requirements.txt"))
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = probe(args.model_dir, args.manifest, args.workers, args.count)
    args.output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print("Wrote local runtime measurements; not hosted deployment evidence.")

if __name__ == "__main__":
    main()
