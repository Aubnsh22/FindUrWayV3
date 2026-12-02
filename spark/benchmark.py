"""Run: python -m spark.benchmark [row_count]. Output is measured, not precomputed."""
import sys
import os
from time import perf_counter
from pyspark.sql import SparkSession
from spark.jobs_batch import synthetic_jobs, normalize_jobs, aggregate_skill_demand, category_summary


def main(size: int):
    os.environ["PYSPARK_PYTHON"] = sys.executable
    os.environ["SPARK_LOCAL_IP"] = "127.0.0.1"
    spark = SparkSession.builder.master("local[2]").appName("findurwayv3-benchmark").getOrCreate()
    spark.sparkContext.setLogLevel("ERROR")
    started = perf_counter()
    jobs = normalize_jobs(synthetic_jobs(spark, size))
    demand = aggregate_skill_demand(jobs)
    result = category_summary(jobs, demand).collect()
    elapsed = perf_counter() - started
    print({"synthetic_rows": size, "summary": [r.asDict() for r in result], "elapsed_seconds": round(elapsed, 2)})
    spark.stop()


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 100_000)
