FROM golang:1.21-alpine AS builder

WORKDIR /app

# Install protoc and go plugins
RUN apk add --no-cache protobuf-dev

# Copy go mod files
COPY go.mod go.sum ./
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

# Copy binary
COPY --from=builder /scoring-service .

# Expose port
EXPOSE 8003

# Run
CMD ["./scoring-service"]