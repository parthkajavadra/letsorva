FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.lock .
RUN pip install --no-cache-dir -r requirements.lock
COPY . .
# /uploads must belong to the app user: Docker copies its owner to the shared photo volume.
RUN SECRET_KEY=build-only python manage.py collectstatic --noinput \
    && useradd --system app && mkdir /uploads && chown app /uploads
USER app
CMD ["sh", "deploy/start.sh"]
