ARG SPARK_VERSION=3.3.0
ARG HADOOP_VERSION=3

FROM eclipse-temurin:11-jdk-jammy AS builder

ARG SPARK_VERSION
ARG HADOOP_VERSION

RUN apt-get update \
    && apt-get install -y --no-install-recommends curl ca-certificates \
    && rm -rf /var/lib/apt/lists/*

RUN curl -fsSL "https://archive.apache.org/dist/spark/spark-${SPARK_VERSION}/spark-${SPARK_VERSION}-bin-hadoop${HADOOP_VERSION}.tgz" \
        -o /tmp/spark.tgz \
    && tar -xzf /tmp/spark.tgz -C /opt \
    && mv "/opt/spark-${SPARK_VERSION}-bin-hadoop${HADOOP_VERSION}" /opt/spark \
    && rm /tmp/spark.tgz \
    && rm -rf /opt/spark/examples/src /opt/spark/examples/jars \
              /opt/spark/python/docs /opt/spark/python/test* \
              /opt/spark/licenses /opt/spark/NOTICE \
    && find /opt/spark/jars -name '*-sources.jar' -delete

FROM eclipse-temurin:11-jre-jammy AS runtime

ARG SPARK_VERSION

LABEL org.opencontainers.image.title="taxi-spark" \
      org.opencontainers.image.version="${SPARK_VERSION}" \
      org.opencontainers.image.description="Hardened Spark runtime for NYC taxi demand forecasting"

ENV DEBIAN_FRONTEND=noninteractive \
    JAVA_HOME=/opt/java/openjdk \
    SPARK_HOME=/opt/spark \
    SPARK_VERSION=${SPARK_VERSION} \
    PYSPARK_PYTHON=/usr/bin/python3 \
    PATH=/opt/spark/bin:/opt/spark/sbin:$PATH

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        python3 python3-dev libsnappy1v5 libgomp1 zlib1g libssl3 tini \
    && rm -rf /var/lib/apt/lists/* /tmp/* /var/tmp/*

RUN groupadd -g 185 spark \
    && useradd -u 185 -g 185 -m -s /bin/bash spark

COPY --from=builder --chown=185:185 /opt/spark /opt/spark
COPY --chown=185:185 docker/spark/metrics.properties /opt/spark/conf/metrics.properties
COPY --chown=185:185 docker/spark/jobs/ /opt/spark/work-dir/

ENV JAVA_OPTS="-XX:+UseContainerSupport -XX:MaxRAMPercentage=75.0 -XX:+UseG1GC -XX:+ExitOnOutOfMemoryError"
ENV SPARK_OPTS="--conf spark.executor.defaultJavaOptions=\"-XX:+UseContainerSupport -XX:MaxRAMPercentage=75.0\""

RUN mkdir -p /opt/spark/work-dir /tmp/spark-events \
    && chown -R 185:185 /opt/spark/work-dir /tmp/spark-events

USER spark
WORKDIR /opt/spark/work-dir

EXPOSE 4040 7077 8080 8081 7337

ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["/bin/bash"]
