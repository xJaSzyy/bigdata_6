CREATE TABLE IF NOT EXISTS taxi_lake.gold.demand_forecast (
  pickup_zone INT,
  event_hour TIMESTAMP,
  prediction DOUBLE,
  model_version STRING,
  scored_at TIMESTAMP
)
USING DELTA
LOCATION 's3://taxi-lake/gold/demand_forecast'
TBLPROPERTIES (
  'delta.logRetentionDuration' = 'interval 30 days',
  'delta.deletedFileRetentionDuration' = 'interval 7 days',
  'delta.dataSkippingNumIndexedCols' = '3',
  'delta.enableChangeDataFeed' = 'true'
);

INSERT INTO taxi_lake.gold.demand_forecast
SELECT pickup_zone, event_hour, prediction, '1.4.0', current_timestamp()
FROM taxi_lake.staging.demand_forecast_1_4_0;

SELECT * FROM taxi_lake.gold.demand_forecast VERSION AS OF 10;
SELECT * FROM taxi_lake.gold.demand_forecast TIMESTAMP AS OF '2026-12-01 00:00:00';

DESCRIBE HISTORY taxi_lake.gold.demand_forecast;

RESTORE TABLE taxi_lake.gold.demand_forecast TO VERSION AS OF 11;

OPTIMIZE taxi_lake.gold.demand_forecast ZORDER BY (pickup_zone, event_hour);
VACUUM taxi_lake.gold.demand_forecast RETAIN 168 HOURS;
