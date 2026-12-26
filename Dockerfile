FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DB_PATH=/data/checker.sqlite
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && mkdir /data && chown 10001:10001 /data
COPY checker.py coordinator.py helper.py ./
COPY student_kit/corpus.py student_kit/dashboard.html ./student_kit/
USER 10001:10001
EXPOSE 8000
CMD ["python", "coordinator.py"]
