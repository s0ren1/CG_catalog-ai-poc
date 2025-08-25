# CG_catalog-ai-poc

Minimal RAG pipeline for reading a repo (e.g., swagger-api/swagger-petstore),
indexing useful files, and asking questions. Uses OpenAI for embeddings + answers.

## Prereqs
- Python 3.11+
- `OPENAI_API_KEY` in environment (see `.env.example`)

## Install
```bash
pip install -e .
```

## Index a repo or local path
```bash
python -m src.index_repo --source https://github.com/swagger-api/swagger-petstore --branch master --store data/stores/petstore
```

## Ask questions
```bash
python -m src.ask --store data/stores/petstore --q "What does POST /pet require?"
```

## Notes
- Configure file globs + chunking under `configs/`.
- Vector store saved under `data/stores/<name>`.
- To stub Backstage outputs, see `src/generate_catalog.py`.
