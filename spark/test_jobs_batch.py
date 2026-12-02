from pyspark.sql import SparkSession
import os
import sys
from spark.jobs_batch import JOB_SCHEMA, normalize_jobs, aggregate_skill_demand, salary_by_category, category_summary


def test_batch_transformations():
    os.environ["PYSPARK_PYTHON"] = sys.executable
    os.environ["SPARK_LOCAL_IP"] = "127.0.0.1"
    spark = SparkSession.builder.master("local[1]").appName("findurwayv3-test").getOrCreate()
    try:
        rows = [
            ("a", "fixture", "Data Engineer", "Data Engineering", "Rabat", "A", 100.0, 200.0, ["Python", "Spark", "Python"]),
            ("a", "fixture", "Data Engineer", "Data Engineering", "Rabat", "A", 100.0, 200.0, ["Python"]),
            ("b", "fixture", "Frontend Developer", "Software Engineering", "Rabat", "B", None, None, ["React"]),
            ("c", "fixture", "Bad Salary", "Data Engineering", "Rabat", "C", 300.0, 100.0, ["SQL"]),
        ]
        jobs = normalize_jobs(spark.createDataFrame(rows, JOB_SCHEMA))
        assert jobs.count() == 2
        demand = aggregate_skill_demand(jobs)
        assert {(r.skill, r.job_count) for r in demand.collect()} == {("python", 1), ("spark", 1), ("react", 1)}
        assert salary_by_category(jobs).collect()[0].avg_salary_midpoint == 150.0
        assert sum(r.job_count for r in category_summary(jobs, demand).collect()) == 2
    finally:
        spark.stop()
