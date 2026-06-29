FROM golang:1.25-alpine AS builder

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
RUN CGO_ENABLED=0 GOOS=linux go build -o /roster-service

# Final stage
FROM alpine:latest

WORKDIR /app

# Install runtime dependencies
RUN apk add --no-cache ca-certificates netcat-openbsd

# Create non-root user
RUN addgroup -S appgroup && adduser -S appuser -G appgroup

# Copy binary
COPY --from=builder /roster-service .

USER appuser

# Expose port
EXPOSE 8002

# Run
CMD ["./roster-service"]
