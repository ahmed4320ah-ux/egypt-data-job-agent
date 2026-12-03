FROM python:3.12-slim
WORKDIR /app
COPY agent.py post_alerts.py radar_portable.py radar_api.py radar_portals.py radar_quality.py config.json ./
ENV PYTHONUNBUFFERED=1
ENTRYPOINT ["python","radar_portable.py"]
CMD ["--scan-only"]
