FROM python:3.11-slim

WORKDIR /app

# Install dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application
COPY . .

# Generate proto stubs
RUN python -m grpc_tools.protoc -I. --python_out=. --grpc_python_out=. pb/results.proto \
 && python -m grpc_tools.protoc -I. --python_out=. --grpc_python_out=. pb/scoring.proto \
 && python -m grpc_tools.protoc -I. --python_out=. --grpc_python_out=. pb/roster.proto

# Create non-root user
RUN useradd -m appuser && chown -R appuser:appuser /app
USER appuser

# Expose gRPC port
EXPOSE 50054

# Run application
CMD ["python", "main.py"]