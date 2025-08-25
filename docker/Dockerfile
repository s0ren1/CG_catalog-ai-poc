FROM python:3.11-slim
WORKDIR /app
COPY pyproject.toml .
RUN pip install -U pip && pip install -e .
COPY . .
ENV PYTHONUNBUFFERED=1
CMD ["bash"]
