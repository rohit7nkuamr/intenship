# went with python slim to keep image size down
FROM python:3.9-slim

WORKDIR /app

# copying requirements separately so docker caches this layer
# saves time when rebuilding after code changes
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app.py .

EXPOSE 5000

CMD ["python", "app.py"]
