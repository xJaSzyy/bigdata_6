ALTER TABLE taxi_lake.silver.trips SET TBLPROPERTIES (
  "storage_handler" = "org.apache.hadoop.hive.ql.storage.ArchiveStorageHandler",
  "archive.enabled" = "true",
  "archive.partition.age.days" = "30",
  "archive.storage.class" = "GLACIER_IR"
);

ALTER TABLE taxi_lake.gold.demand_forecast SET TBLPROPERTIES (
  "delta.logRetentionDuration" = "interval 30 days",
  "delta.deletedFileRetentionDuration" = "interval 7 days",
  "dataSkippingNumIndexedCols" = "3"
);

INSERT OVERWRITE TABLE taxi_lake.cold.trips PARTITION (event_date)
SELECT * FROM taxi_lake.silver.trips
WHERE event_date < date_sub(current_date(), 30);

OPTIMIZE taxi_lake.silver.trips WHERE event_date < date_sub(current_date(), 7);
