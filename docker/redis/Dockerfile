FROM redis:7.2-alpine

COPY docker/redis/redis.conf /usr/local/etc/redis/redis.conf

RUN chown redis:redis /usr/local/etc/redis/redis.conf

USER redis
EXPOSE 6379

CMD ["redis-server", "/usr/local/etc/redis/redis.conf"]
