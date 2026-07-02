import os

from dotenv import load_dotenv

load_dotenv()


class Settings:
    http_host = os.getenv("USER_HOST", "0.0.0.0")
    http_port = int(os.getenv("PORT", "8001"))
    grpc_port = int(os.getenv("GRPC_PORT", "50055"))

    db_host = os.getenv("DB_HOST", "user-db")
    db_port = int(os.getenv("DB_PORT", "3306"))
    db_name = os.getenv("DB_NAME", "user_db")
    db_user = os.getenv("DB_USER", "user")
    db_password = os.getenv("DB_PASSWORD", "pass")
    db_connect_timeout = int(os.getenv("DB_CONNECT_TIMEOUT", "5"))
    db_read_timeout = int(os.getenv("DB_READ_TIMEOUT", "10"))
    db_write_timeout = int(os.getenv("DB_WRITE_TIMEOUT", "10"))
    db_bootstrap_retry_backoff = float(
        os.getenv("DB_BOOTSTRAP_RETRY_BACKOFF", "1.0")
    )
    db_bootstrap_max_backoff = float(os.getenv("DB_BOOTSTRAP_MAX_BACKOFF", "30.0"))

    # Seconds to wait before the first database bootstrap retry; for example,
    # 1.0 makes startup retry after 1s, then 2s, 4s, and so on.
    db_bootstrap_retry_backoff = float(os.getenv("DB_BOOTSTRAP_RETRY_BACKOFF", "1.0"))
    # Maximum seconds between database bootstrap retries; for example,
    # 30.0 caps the exponential backoff so retries never wait more than 30s.
    db_bootstrap_max_backoff = float(os.getenv("DB_BOOTSTRAP_MAX_BACKOFF", "30.0"))
    # Seconds to wait for a free SQLAlchemy connection from the pool; for example,
    # 5 avoids request workers hanging indefinitely when all DB connections are busy.
    db_pool_timeout = float(os.getenv("DB_POOL_TIMEOUT", "5.0"))
    # Seconds to wait while opening the MySQL TCP connection; for example,
    # 5 makes bootstrap retry quickly if the database host is not accepting connections.
    db_connect_timeout = int(os.getenv("DB_CONNECT_TIMEOUT", "5"))
    # Seconds to wait for MySQL query responses; for example,
    # 10 bounds how long handlers can block while waiting for the database to answer.
    db_read_timeout = int(os.getenv("DB_READ_TIMEOUT", "10"))
    # Seconds to wait while sending queries to MySQL; for example,
    # 10 prevents request workers from hanging on stalled network writes.
    db_write_timeout = int(os.getenv("DB_WRITE_TIMEOUT", "10"))

    bcrypt_rounds = int(os.getenv("BCRYPT_ROUNDS", "12"))
    admin_rut = os.getenv("ADMIN_RUT", "")
    admin_nombre = os.getenv("ADMIN_NOMBRE", "")
    admin_brevet = os.getenv("ADMIN_BREVET", "")
    admin_username = os.getenv("ADMIN_USERNAME", "")
    admin_password = os.getenv("ADMIN_PASSWORD", "")

    kafka_enabled = os.getenv("KAFKA_ENABLED", "false").lower() == "true"
    kafka_bootstrap_servers = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "kafka:9092")
    kafka_outbox_poll_interval_ms = int(
        os.getenv("KAFKA_OUTBOX_POLL_INTERVAL_MS", "500")
    )
    kafka_outbox_batch_size = int(os.getenv("KAFKA_OUTBOX_BATCH_SIZE", "100"))

    @property
    def admin_values(self):
        return {
            "rut": self.admin_rut,
            "nombre": self.admin_nombre,
            "brevet": self.admin_brevet,
            "username": self.admin_username,
            "password": self.admin_password,
        }

    @property
    def database_url(self):
        return (
            f"mysql+pymysql://{self.db_user}:{self.db_password}"
            f"@{self.db_host}:{self.db_port}/{self.db_name}"
        )


settings = Settings()
