FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY modelmm.py demo.py llm_planner.py /app/
COPY modelmm_platform /app/modelmm_platform
RUN mkdir -p /data && chown 65532:65532 /data
USER 65532:65532
EXPOSE 8100
ENTRYPOINT ["python", "-m", "modelmm_platform.workbench", "--bind", "0.0.0.0", "--directory", "/data"]
