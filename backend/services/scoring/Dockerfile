FROM golang:1.25-alpine AS builder

WORKDIR /app

RUN apk add --no-cache protobuf-dev

COPY go.mod go.sum ./
RUN go mod download

COPY . .

RUN CGO_ENABLED=0 GOOS=linux go build -o /scoring-service ./cmd/server

FROM alpine:latest

WORKDIR /app

RUN apk add --no-cache ca-certificates netcat-openbsd

RUN addgroup -S appgroup && adduser -S appuser -G appgroup

COPY --from=builder /scoring-service .

USER appuser

EXPOSE 8003

CMD ["./scoring-service"]
