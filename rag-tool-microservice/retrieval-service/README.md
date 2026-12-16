# Retrieval Service

Embeds the query, searches pgvector, reranks and generates the final
grounded answer via the `vlm-service`. Read-only against the vector store —
never writes (that is `ingestion-service`'s job).
