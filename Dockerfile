FROM python:3.12-alpine
LABEL org.opencontainers.image.title="bcache-monitor" \
      org.opencontainers.image.description="Web UI to monitor and flush the bcache SSD cache of UGREEN NAS (UGOS Pro), with quiet hours" \
      org.opencontainers.image.licenses="MIT"
# tzdata: lets TZ (e.g. Europe/Paris) drive the quiet hours clock
RUN apk add --no-cache tzdata
WORKDIR /app
COPY app.py ./
COPY static ./static
ENV BCM_PORT=8090 PYTHONUNBUFFERED=1
EXPOSE 8090
HEALTHCHECK --interval=30s --timeout=3s CMD wget -qO- http://127.0.0.1:${BCM_PORT}/api/health >/dev/null || exit 1
CMD ["python", "app.py"]
