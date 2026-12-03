from __future__ import annotations

import argparse
import json
import math
import time
from datetime import datetime, timedelta

from pyspark.ml import Pipeline
from pyspark.ml.feature import VectorAssembler
from pyspark.ml.regression import GBTRegressor
from pyspark.sql import SparkSession, Window
from pyspark.sql import functions as F
from pyspark.sql.types import (
    DoubleType,
    IntegerType,
    StringType,
    StructField,
    StructType,
)

HOURLY_COST_USD = 0.384  
EXECUTOR_COUNT = 20


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="NYC taxi demand forecast")
    parser.add_argument("--input", required=True, help="raw trips path")
    parser.add_argument("--output", required=True, help="gold forecast path")
    parser.add_argument("--target-date", required=True, help="YYYY-MM-DD")
    parser.add_argument("--mode", default="delta", choices=["delta", "parquet"])
    return parser.parse_args()


def build_spark() -> SparkSession:
    return (
        SparkSession.builder.appName("taxi-demand-forecast")
        .config("spark.sql.adaptive.enabled", "true")
        .config("spark.sql.adaptive.coalescePartitions.enabled", "true")
        .config("spark.sql.shuffle.partitions", "1000")
        .config("spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension")
        .config(
            "spark.sql.catalog.spark_catalog",
            "org.apache.spark.sql.delta.catalog.DeltaCatalog",
        )
        .config("spark.memory.fraction", "0.6")
        .config("spark.memory.storageFraction", "0.5")
        .getOrCreate()
    )


def ensure_columns(df):
    """Accept both the public TLC schema and the lab's compact test schema."""
    required = {
        "tpep_pickup_datetime": "timestamp",
        "PULocationID": "int",
        "fare_amount": "double",
    }
    for column, dtype in required.items():
        if column not in df.columns:
            if column == "tpep_pickup_datetime":
                df = df.withColumn(column, F.to_timestamp(F.col("timestamp")))
            elif column == "PULocationID":
                df = df.withColumn(column, F.col("zone").cast("int"))
            else:
                df = df.withColumn(column, F.col("amount").cast("double"))
    return df


def aggregate_hourly(df):
    return (
        df.filter(F.col("fare_amount") > 0)
        .withColumn("event_hour", F.date_trunc("hour", F.col("tpep_pickup_datetime")))
        .withColumn("dow", F.dayofweek("event_hour"))
        .withColumn("hour", F.hour("event_hour"))
        .withColumn("is_weekend", F.when(F.col("dow").isin(1, 7), 1).otherwise(0))
        .groupBy("event_hour", "PULocationID", "dow", "hour", "is_weekend")
        .agg(
            F.count("*").cast("double").alias("demand"),
            F.avg("fare_amount").alias("avg_fare"),
            F.avg("trip_distance").alias("avg_distance") if "trip_distance" in df.columns else F.lit(2.5).alias("avg_distance"),
        )
        .withColumn("zone", F.col("PULocationID").cast("double"))
        .withColumn(
            "lag_7d",
            F.lag("demand", 7 * 24).over(
                Window.partitionBy("PULocationID").orderBy("event_hour")
            ),
        )
        .na.fill({"lag_7d": 0.0})
    )


def train_and_forecast(df, target_date: str):
    assembler = VectorAssembler(
        inputCols=["zone", "dow", "hour", "is_weekend", "avg_fare", "avg_distance", "lag_7d"],
        outputCol="features",
    )
    gbt = GBTRegressor(
        featuresCol="features",
        labelCol="demand",
        maxIter=60,
        maxDepth=6,
        stepSize=0.05,
        seed=42,
    )
    pipeline = Pipeline(stages=[assembler, gbt])
    train_df, test_df = df.randomSplit([0.8, 0.2], seed=42)
    model = pipeline.fit(train_df)
    predictions = model.transform(test_df)

    mape = predictions.select(
        F.when(F.col("demand") > 0, F.abs(F.col("prediction") - F.col("demand")) / F.col("demand"))
        .otherwise(F.lit(0.0))
        .alias("ape")
    ).agg(F.avg("ape").alias("mape")).first()["mape"] or 0.0
    mape_pct = round(mape * 100, 2)

    zones = [row["PULocationID"] for row in df.select("PULocationID").distinct().collect()]
    base = datetime.strptime(target_date, "%Y-%m-%d")
    rows = []
    for zone in zones:
        for hour in range(24):
            rows.append((zone, (base + timedelta(hours=hour)), hour))
    schema = StructType([
        StructField("PULocationID", IntegerType(), False),
        StructField("event_hour", StringType(), False),
        StructField("hour", IntegerType(), False),
    ])
    future = (
        df.sparkSession.createDataFrame(rows, schema)
        .withColumn("event_hour", F.to_timestamp("event_hour"))
        .withColumn("dow", F.dayofweek("event_hour"))
        .withColumn("is_weekend", F.when(F.col("dow").isin(1, 7), 1).otherwise(0))
        .withColumn("zone", F.col("PULocationID").cast("double"))
        .withColumn("avg_fare", F.lit(14.0))
        .withColumn("avg_distance", F.lit(3.2))
        .withColumn("lag_7d", F.lit(0.0))
    )
    forecast = model.transform(future).select(
        "PULocationID", "event_hour", "prediction",
        F.current_timestamp().alias("scored_at"),
        F.lit("1.4.0").alias("model_version"),
    )
    return forecast, mape_pct


def write_output(forecast, output: str, mode: str):
    writer = forecast.repartition(8).write.mode("overwrite")
    if mode == "delta":
        writer.format("delta").option("overwriteSchema", "true").save(output)
    else:
        writer.parquet(output)


def log_run_metrics(started: float, mape_pct: float, rows: int):
    duration_h = max((time.time() - started) / 3600, 1 / 3600)
    cost = HOURLY_COST_USD * EXECUTOR_COUNT * duration_h
    cost_per_job = cost / max(rows, 1)
    payload = {
        "event": "forecast_completed",
        "mape_pct": mape_pct,
        "rows": rows,
        "duration_s": round(time.time() - started, 2),
        "cost_usd": round(cost, 4),
        "cost_per_job_usd": round(cost_per_job, 6),
    }
    print("## FORECAST_METRICS ## " + json.dumps(payload))
    try:  
        import mlflow

        with mlflow.start_run():
            mlflow.log_metric("mape_pct", mape_pct)
            mlflow.log_metric("cost_per_job_usd", cost_per_job)
            mlflow.log_metric("rows", rows)
    except Exception:
        pass


def main() -> None:
    args = parse_args()
    started = time.time()
    spark = build_spark()
    spark.sparkContext.setLogLevel("WARN")

    raw = spark.read.parquet(args.input) if args.input.endswith("/") else spark.read.option("header", True).csv(args.input)
    trips = ensure_columns(raw)
    hourly = aggregate_hourly(trips).cache()
    forecast, mape_pct = train_and_forecast(hourly, args.target_date)
    write_output(forecast, args.output, args.mode)
    log_run_metrics(started, mape_pct, forecast.count())
    hourly.unpersist()
    spark.stop()


if __name__ == "__main__":
    main()
