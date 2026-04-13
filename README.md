# edifice-fileparser

Service de parsing documentaire base sur MinerU, structure en MVC Python.

## Structure

- `app/controllers`: routes FastAPI
- `app/services`: logique metier atomique
- `app/repositories`: acces SQLite (queue de taches)
- `app/models`: schemas Pydantic
- `app/core`: configuration
- `app/workers`: workers LitServe
- `app/scheduler`: scheduler et maintenance
- `scripts`: points d'entree runtime

## Lancer le service

```bash
poetry install
poetry run edifice-fileparser-start-all
```

## Lancer un composant

```bash
poetry run edifice-fileparser-api
poetry run edifice-fileparser-worker --accelerator auto --devices auto
poetry run edifice-fileparser-scheduler
```

## Tests

```bash
poetry run pytest
```

