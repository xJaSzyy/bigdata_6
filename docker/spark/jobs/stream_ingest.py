from __future__ import annotations

import argparse

from pyspark.sql import SparkSession
from pyspark.sql import functions as F
from pyspark.sql.types import (
    DoubleType,
    IntegerType,
    LongType,
    StringType,
    StructField,
    StructType,
)

SCHEMA = StructType([
    StructField("trip_id", StringType(), False),
    StructField("vendor_id", IntegerType(), True),
    StructField("pickup_zone", IntegerType(), True),
    StructField("dropoff_zone", IntegerType(), True),
    StructField("fare_amount", DoubleType(), True),
    StructField("trip_distance", DoubleType(), True),
    StructField("passenger_count", IntegerType(), True),
    StructField("event_time", StringType(), False),
    StructField("ingested_at", LongType(), True),
])


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--bootstrap", default="kafka:9092")
    parser.add_argument("--topic", default="taxi-trips")
    parser.add_argument("--checkpoint", default="s3a://taxi-lake/checkpoints/stream-consumer")
    parser.add_argument("--output", default="s3a://taxi-lake/silver/trips_stream")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    spark = (
        SparkSession.builder.appName("taxi-stream-consumer")
        .config("spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension")
        .config("spark.sql.catalog.spark_catalog", "org.apache.spark.sql.delta.catalog.DeltaCatalog")
        .config("spark.sql.streaming.checkpointLocation", args.checkpoint)
        .getOrCreate()
    )
    spark.sparkContext.setLogLevel("WARN")

    raw = (
        spark.readStream.format("kafka")
        .option("kafka.bootstrap.servers", args.bootstrap)
        .option("subscribe", args.topic)
        .option("startingOffsets", "latest")
        .option("failOnDataLoss", "false")
        .option("maxOffsetsPerTrigger", 200_000)
        .load()
    )

    parsed = (
        raw.select(F.from_json(F.col("value").cast("string"), SCHEMA).alias("t"))
        .select("t.*")
        .withColumn("event_time", F.to_timestamp("event_time"))
        .filter(F.col("trip_id").isNotNull())
        .filter(F.col("fare_amount") > 0)
        .filter(F.col("event_time").isNotNull())
        .withColumn("event_date", F.to_date("event_time"))
        .withColumn("ingested_at", F.from_unixtime(F.col("ingested_at")).cast("timestamp"))
        .withWatermark("event_time", "2 hours")
    )

    query = (
        parsed.writeStream.format("delta")
        .outputMode("append")
        .option("checkpointLocation", args.checkpoint)
        .partitionBy("event_date")
        .trigger(processingTime="30 seconds")
        .start(args.output)
    )
    query.awaitTermination()


if __name__ == "__main__":
    main()
