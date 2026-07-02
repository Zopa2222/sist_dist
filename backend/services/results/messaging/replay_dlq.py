"""Replay records from a Kafka dead-letter topic.

Usage inside the Results container:

    python -m messaging.replay_dlq \
      gimnasia.scoring.events.v1.dlq \
      gimnasia.scoring.events.v1 \
      --max-messages 10
"""

import argparse
import os
import uuid

from confluent_kafka import Consumer, KafkaError, Producer


def replay(source_topic, target_topic, max_messages, timeout):
    bootstrap = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "kafka:9092")
    consumer = Consumer(
        {
            "bootstrap.servers": bootstrap,
            "group.id": f"dlq-replay-{uuid.uuid4()}",
            "enable.auto.commit": False,
            "auto.offset.reset": "earliest",
        }
    )
    producer = Producer(
        {
            "bootstrap.servers": bootstrap,
            "client.id": "dlq-replay",
            "enable.idempotence": True,
            "acks": "all",
        }
    )
    consumer.subscribe([source_topic])
    replayed = 0
    idle_polls = 0
    try:
        while replayed < max_messages and idle_polls < timeout:
            message = consumer.poll(1)
            if message is None:
                idle_polls += 1
                continue
            if message.error():
                if message.error().code() != KafkaError._PARTITION_EOF:
                    raise RuntimeError(message.error())
                continue
            idle_polls = 0
            headers = list(message.headers() or [])
            headers.append(("replayed_from", source_topic.encode()))
            producer.produce(
                target_topic,
                key=message.key(),
                value=message.value(),
                headers=headers,
            )
            producer.flush(10)
            consumer.commit(message=message, asynchronous=False)
            replayed += 1
    finally:
        consumer.close()
        producer.flush(5)
    return replayed


def main():
    parser = argparse.ArgumentParser(description="Replay Kafka DLQ records")
    parser.add_argument("source_topic")
    parser.add_argument("target_topic")
    parser.add_argument("--max-messages", type=int, default=100)
    parser.add_argument(
        "--timeout",
        type=int,
        default=5,
        help="Stop after this many consecutive empty one-second polls",
    )
    args = parser.parse_args()
    count = replay(
        args.source_topic,
        args.target_topic,
        args.max_messages,
        args.timeout,
    )
    print(f"replayed={count}")


if __name__ == "__main__":
    main()

