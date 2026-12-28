# The approval page and the weekly job in one image.
#   docker build -t alert-investigator .
#   docker run --rm alert-investigator python -m investigator.demo /tmp/demo
#   docker run --rm -p 8000:8000 -v "$PWD/queue:/queue" alert-investigator
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
EXPOSE 8000
CMD ["python", "-m", "investigator.app", "--queue", "/queue", "--host", "0.0.0.0"]
