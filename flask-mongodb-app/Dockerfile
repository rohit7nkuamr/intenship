# using python 3.9 slim image to keep the container lightweight
FROM python:3.9-slim

WORKDIR /app

# copy requirements first for better layer caching
COPY requirements.txt .

RUN pip install --no-cache-dir -r requirements.txt

# copy application code
COPY app.py .

# expose port 5000 for the flask app
EXPOSE 5000

# run the application
CMD ["python", "app.py"]
