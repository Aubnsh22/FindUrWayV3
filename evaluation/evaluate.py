"""Evaluate exact V2 fallback from preserved Git history against V3 rankers."""
import json
import math
import subprocess
import sys
import types
from pathlib import Path
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.services import nlp_service
from app.services.bm25 import bm25_scores
from app.services.matching_service import match_profile_to_jobs


def load_v2_matcher():
    source = subprocess.check_output(
        ["git", "show", "a906ba9:backend/app/services/matching_service.py"], cwd=ROOT, text=True, encoding="utf-8"
    )
    module = types.ModuleType("v2_matching_snapshot")
    exec(compile(source, "v2_matching_snapshot", "exec"), module.__dict__)
    module.get_model = lambda: None
    return module.match_profile_to_jobs


def metrics(ranking: list[str], relevant: set[str], k: int = 3) -> dict:
    top = ranking[:k]
    hits = [1 if item in relevant else 0 for item in top]
    ideal = sum(1 / math.log2(index + 2) for index in range(min(len(relevant), k)))
    dcg = sum(hit / math.log2(index + 2) for index, hit in enumerate(hits))
    first = next((index + 1 for index, item in enumerate(ranking) if item in relevant), None)
    return {"precision_at_3": sum(hits) / k, "recall_at_3": sum(hits) / len(relevant),
            "mrr": 1 / first if first else 0, "ndcg_at_3": dcg / ideal if ideal else 0}


def evaluate(use_semantic: bool = False):
    data = json.loads((ROOT / "evaluation" / "labeled_jobs.json").read_text(encoding="utf-8"))
    jobs = data["jobs"]
    if use_semantic:
        nlp_service.load_model("all-MiniLM-L6-v2")
    legacy = load_v2_matcher()
    variants = ["v2_fallback", "bm25", "hybrid"]
    if nlp_service.get_model() is not None:
        variants.append("semantic")
    totals = {variant: [] for variant in variants}
    latencies = {variant: [] for variant in variants}
    for query in data["queries"]:
        profile = query["text"]
        relevant = set(query["relevant"])
        documents = [f"{job['title']} {job['description']} {job['category']}" for job in jobs]
        for variant in variants:
            started = perf_counter()
            if variant == "v2_fallback":
                ranked = [result.job_id for result in legacy(profile, jobs)]
            elif variant == "bm25":
                scores = bm25_scores(profile, documents)
                ranked = [job["job_id"] for _, job in sorted(zip(scores, jobs), key=lambda x: x[0], reverse=True)]
            elif variant == "semantic":
                profile_vec = nlp_service.generate_embedding(profile)
                job_vecs = nlp_service.generate_embeddings_batch(documents)
                scores = nlp_service.compute_similarity_batch(profile_vec, job_vecs)
                ranked = [job["job_id"] for _, job in sorted(zip(scores, jobs), key=lambda x: x[0], reverse=True)]
            else:
                ranked = [result.job_id for result in match_profile_to_jobs(profile, jobs)]
            latencies[variant].append((perf_counter() - started) * 1000)
            totals[variant].append(metrics(ranked, relevant))
    output = {}
    for variant, values in totals.items():
        output[variant] = {key: round(sum(row[key] for row in values) / len(values), 3) for key in values[0]}
        output[variant]["mean_latency_ms"] = round(sum(latencies[variant]) / len(latencies[variant]), 2)
    print(json.dumps({"queries": len(data["queries"]), "jobs": len(jobs), "semantic_model_loaded": nlp_service.get_model() is not None,
                      "results": output}, indent=2))


if __name__ == "__main__":
    evaluate("--semantic" in sys.argv)
