FROM python:3.13-slim
WORKDIR /app
RUN groupadd --gid 10001 bridge && useradd --uid 10001 --gid 10001 --no-create-home bridge
COPY *.py /app/
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
USER 10001:10001
ENTRYPOINT ["python", "/app/bridge_service.py"]
CMD ["--config", "/state/config.json"]
