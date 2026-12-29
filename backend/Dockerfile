FROM python:3.13-slim
WORKDIR /app
# Send print() output straight to the container logs.
ENV PYTHONUNBUFFERED=1
COPY requirements.txt .
# The running app doesn't need pip, and its bundled packages can have known vulnerabilities.
RUN pip install --no-cache-dir -r requirements.txt && pip uninstall -y pip
COPY . .
EXPOSE 8000
CMD ["fastapi", "run", "main.py", "--port", "8000", "--host", "0.0.0.0"]