from __future__ import annotations

import argparse

from pyspark.sql import SparkSession
from pyspark.sql import functions as F


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default="s3a://taxi-lake/gold/demand_forecast/")
    parser.add_argument("--output", default="s3a://taxi-lake/gold/demand_scores_gpu/")
    args = parser.parse_args()

    spark = (
        SparkSession.builder.appName("taxi-gpu-scoring")
        .config("spark.plugins", "com.nvidia.spark.SQLPlugin")
        .config("spark.rapids.sql.enabled", "true")
        .config("spark.task.resource.gpu.amount", "0.25")
        .config("spark.executor.resource.gpu.amount", "1")
        .getOrCreate()
    )
    df = spark.read.format("delta").load(args.input)
    scored = (
        df.withColumn("demand_score", F.col("prediction") / F.lit(100.0))
        .withColumn("scored_at", F.current_timestamp())
    )
    scored.write.mode("overwrite").format("delta").save(args.output)
    print(f"scored_rows={scored.count()}")
    spark.stop()


if __name__ == "__main__":
    main()
