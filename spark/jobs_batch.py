"""Spark DataFrame transformations for historical or synthetic job batches."""
from pyspark.sql import DataFrame, SparkSession, functions as F, types as T

JOB_SCHEMA = T.StructType([
    T.StructField("job_id", T.StringType(), False),
    T.StructField("source", T.StringType(), False),
    T.StructField("title", T.StringType(), True),
    T.StructField("category", T.StringType(), True),
    T.StructField("location", T.StringType(), True),
    T.StructField("company", T.StringType(), True),
    T.StructField("salary_min", T.DoubleType(), True),
    T.StructField("salary_max", T.DoubleType(), True),
    T.StructField("skills", T.ArrayType(T.StringType()), True),
])


def normalize_jobs(jobs: DataFrame) -> DataFrame:
    return (
        jobs.filter(F.col("job_id").isNotNull() & F.col("title").isNotNull())
        .dropDuplicates(["source", "job_id"])
        .withColumn("category", F.coalesce(F.col("category"), F.lit("Other")))
        .withColumn("location", F.coalesce(F.col("location"), F.lit("Unknown")))
        .withColumn("skills", F.coalesce(F.col("skills"), F.array().cast("array<string>")))
        .filter((F.col("salary_min").isNull() | (F.col("salary_min") >= 0)) &
                (F.col("salary_max").isNull() | (F.col("salary_max") >= F.coalesce(F.col("salary_min"), F.lit(0)))))
    )


def aggregate_skill_demand(jobs: DataFrame) -> DataFrame:
    exploded = jobs.select("job_id", "category", F.explode("skills").alias("skill"))
    normalized = exploded.withColumn("skill", F.lower(F.trim("skill"))).filter(F.col("skill") != "")
    return normalized.dropDuplicates(["job_id", "skill"]).groupBy("category", "skill").agg(F.count("*").alias("job_count"))


def salary_by_category(jobs: DataFrame) -> DataFrame:
    return jobs.filter(F.col("salary_min").isNotNull() & F.col("salary_max").isNotNull()).groupBy("category").agg(
        F.count("*").alias("salary_observations"),
        F.round(F.avg((F.col("salary_min") + F.col("salary_max")) / 2), 2).alias("avg_salary_midpoint"),
    )


def category_summary(jobs: DataFrame, demand: DataFrame) -> DataFrame:
    counts = jobs.groupBy("category").agg(F.count("*").alias("job_count"))
    skills = demand.groupBy("category").agg(F.count("skill").alias("distinct_skills"))
    return counts.join(skills, "category", "left").fillna({"distinct_skills": 0})


def synthetic_jobs(spark: SparkSession, size: int) -> DataFrame:
    """Generate labeled synthetic data without collecting rows to the driver."""
    base = spark.range(size)
    return base.select(
        F.concat(F.lit("fixture:"), F.col("id")).alias("job_id"),
        F.lit("fixture").alias("source"),
        F.when(F.col("id") % 2 == 0, "Data Engineer").otherwise("Frontend Developer").alias("title"),
        F.when(F.col("id") % 2 == 0, "Data Engineering").otherwise("Software Engineering").alias("category"),
        F.lit("Casablanca").alias("location"), F.lit("Synthetic Employer").alias("company"),
        F.lit(10000.0).alias("salary_min"), F.lit(20000.0).alias("salary_max"),
        F.when(F.col("id") % 2 == 0, F.array(F.lit("Python"), F.lit("Spark")))
         .otherwise(F.array(F.lit("React"), F.lit("TypeScript"))).alias("skills"),
    )
