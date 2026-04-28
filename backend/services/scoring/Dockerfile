FROM golang:1.24-alpine AS builder

WORKDIR /app

# Install protoc and go plugins
RUN apk add --no-cache protobuf-dev

# Copy go mod files
COPY go.mod ./
COPY go.sum ./
RUN go mod download

# Copy source
COPY . .

# Build
RUN CGO_ENABLED=0 GOOS=linux go build -o /scoring-service

# Final stage
FROM alpine:latest

WORKDIR /app

# Install dependencies
RUN apk add --no-cache ca-certificates

# Create non-root user
RUN addgroup -S appgroup && adduser -S appuser -G appgroup

# Copy binary
COPY --from=builder /scoring-service .

USER appuser

# Expose port
EXPOSE 8003

# Run
CMD ["./scoring-service"]