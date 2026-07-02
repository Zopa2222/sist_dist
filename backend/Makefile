.PHONY: help build up down logs clean proto-lint proto-events proto-gateway proto-user proto-roster proto-scoring proto-results proto-all

help:
	@echo "Gimnasia Distribuida - Backend Services"
	@echo ""
	@echo "Available targets:"
	@echo "  make build          - Build all Docker images"
	@echo "  make up             - Start all services"
	@echo "  make down           - Stop all services"
	@echo "  make logs           - View logs from all services"
	@echo "  make clean          - Remove all containers and volumes"
	@echo "  make proto-all      - Generate all protobuf files"
	@echo "  make proto-events   - Generate shared Kafka event contracts"
	@echo "  make proto-lint     - Lint shared event contracts with Buf"
	@echo "  make proto-gateway  - Generate protobuf for gateway"
	@echo "  make proto-user     - Generate protobuf for user service"
	@echo "  make proto-roster  - Generate protobuf for roster service"
	@echo "  make proto-scoring  - Generate protobuf for scoring service"
	@echo "  make proto-results  - Generate protobuf for results service"

build:
	docker-compose build

up:
	docker-compose up -d

down:
	docker-compose down

logs:
	docker-compose logs -f

clean:
	docker-compose down -v

# ============================================
# Proto Generation
# ============================================
proto-all: proto-events proto-gateway proto-user proto-roster proto-scoring proto-results

proto-events:
	python -m grpc_tools.protoc -I events/proto --python_out=services/user/messaging events/proto/events.proto
	python -m grpc_tools.protoc -I events/proto --python_out=services/results/messaging events/proto/events.proto
	python -m grpc_tools.protoc -I events/proto --go_out=services/roster/internal/events --go_opt=paths=source_relative events/proto/events.proto
	python -m grpc_tools.protoc -I events/proto --go_out=services/scoring/internal/events --go_opt=paths=source_relative events/proto/events.proto

proto-lint:
	docker run --rm -v "$(CURDIR)/events:/workspace" -w /workspace bufbuild/buf:1.71.0 lint

proto-gateway:
	cd services/gateway && python -m grpc_tools.protoc -I. --python_out=. --grpc_python_out=. pb/gateway.proto
	cd services/gateway && python -m grpc_tools.protoc -I. --python_out=. --grpc_python_out=. pb/user.proto
	cd services/gateway && python -m grpc_tools.protoc -I. --python_out=. --grpc_python_out=. pb/roster.proto
	cd services/gateway && python -m grpc_tools.protoc -I. --python_out=. --grpc_python_out=. pb/scoring.proto
	cd services/gateway && python -m grpc_tools.protoc -I. --python_out=. --grpc_python_out=. pb/results.proto

proto-user:
	cd services/user && python -m grpc_tools.protoc -I. --python_out=. --grpc_python_out=. pb/user.proto
	cd services/user && python -m grpc_tools.protoc -I. --python_out=. --grpc_python_out=. pb/gateway.proto

proto-roster:
	cd services/roster && protoc -I. --go_out=. --go-grpc_out=. pb/roster.proto

proto-scoring:
	cd services/scoring && protoc -I. --go_out=. --go-grpc_out=. pb/scoring.proto

proto-results:
	cd services/results && python -m grpc_tools.protoc -I. --python_out=. --grpc_python_out=. pb/results.proto
	cd services/results && python -m grpc_tools.protoc -I. --python_out=. --grpc_python_out=. pb/scoring.proto
	cd services/results && python -m grpc_tools.protoc -I. --python_out=. --grpc_python_out=. pb/roster.proto
