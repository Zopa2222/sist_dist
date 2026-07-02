# Contratos de eventos

`proto/events.proto` es la fuente de verdad de los mensajes publicados en
Kafka. El valor de cada record es un `EventEnvelope` serializado con Protobuf;
su campo `payload` contiene otro mensaje Protobuf según `event_type`.

Los bindings se generan con `make proto-events`. Los archivos generados en cada
servicio no deben editarse manualmente.

