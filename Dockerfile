FROM python:3.11-slim
WORKDIR /app
COPY src ./src
ENV PYTHONPATH=/app/src PYTHONDONTWRITEBYTECODE=1 REELBENCH_DB=/var/reelbench/shop.sqlite3
RUN mkdir /var/reelbench
EXPOSE 23101
CMD ["python", "-m", "reelbench", "serve", "--host", "0.0.0.0"]
