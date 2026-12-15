FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 APP_ENV=sandbox
WORKDIR /opt/coaching
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && groupadd -g 10001 coach && useradd -u 10001 -g coach -M -s /usr/sbin/nologin coach && install -d -m 0700 -o coach -g coach /var/lib/coaching
COPY *.py *.sql ./
COPY templates/ templates/
COPY static/ static/
USER 10001:10001
ENTRYPOINT ["python", "staging.py"]
