# Ingestion Service

Parses PDF/DOCX/Markdown manuals, chunks them, and writes vectors (text +
image + caption embeddings) into pgvector. Calls the `embedding` endpoint
(bring-your-own) and the `vlm-service` for figure/table captioning.

See `../docs/architecture.md` for the full picture.
