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

python -m src.index_repo --source https://github.com/swagger-api/swagger-petstore

python -m src.index_repo --source https://github.com/expressjs/express


python -m src.generate_catalog --source https://github.com/swagger-api/swagger-petstore --out output/petstore.yaml --owner group:default/owners

python -m src.generate_catalog --source https://github.com/expressjs/express --out output/express.yaml --owner group:default/owners
```

## Ask questions
```bash
python -m src.ask --store data/stores/petstore --q "What does POST /pet require?"
```
### generate the catalog-info.yaml
```bash
python .\scripts\enrich_catalog_poc.py
```

## Notes
- Configure file globs + chunking under `configs/`.
- Vector store saved under `data/stores/<name>`.
- To stub Backstage outputs, see `src/generate_catalog.py`.
