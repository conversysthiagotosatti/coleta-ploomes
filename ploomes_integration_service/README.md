# ploomes_integration_service

Microserviço Django para consumir a API do **Ploomes** de forma **assíncrona** (`httpx` + `asyncio`), alinhado aos padrões do projeto **Conversys** (`User-Key`, base `https://api2.ploomes.com`, payload OData com `value`, retentativas em erros transitórios).

## Estrutura

- `apps/ploomes/clients/ploomes_client.py` — cliente HTTP async com retry e paginação `$skip`/`$top`.
- `apps/ploomes/services/ploomes_service.py` — orquestração e payload padronizado.
- `apps/ploomes/repositories/` — tenant + corridas idempotentes (`SyncRun`).
- `apps/ploomes/tasks/sync_tasks.py` — `sync_deals`, `sync_contacts`, `sync_full` (+ `sync_activities` interno).
- `apps/ploomes/tasks/celery_tasks.py` — wrappers Celery para fila futura.
- `core/` — config, retry async, utilitários de payload, logs/métricas.

## Configuração

1. Crie um virtualenv e instale dependências:

```bash
cd ploomes_integration_service
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

2. Copie `.env` e preencha `PLOOMES_API_KEY` (User-Key).

3. Migrações e superusuário (opcional):

```bash
python manage.py migrate
python manage.py createsuperuser
```

## Execução

```bash
python manage.py runserver 0.0.0.0:8002
```

Painel HTML de acompanhamento (corridas no banco + disparo manual de sync):

- **http://127.0.0.1:8002/**

API JSON das últimas corridas (usada pelo painel):

- `GET http://127.0.0.1:8002/api/integration/runs/?limit=50`

Endpoints (DRF), método **POST**:

- `http://127.0.0.1:8000/api/sync/deals/`
- `http://127.0.0.1:8000/api/sync/contacts/`
- `http://127.0.0.1:8000/api/sync/full/`

Headers opcionais:

- `X-Tenant-Slug` — multi-tenant (registro em `Tenant` no admin; o slug `default` pode ser criado automaticamente a partir do `.env`).
- `Idempotency-Key` — idempotência por recurso.
- `X-API-Key` — se `SYNC_API_KEY` estiver definido no `.env`, passa a ser obrigatório.

Body JSON opcional:

```json
{
  "$filter": "LastUpdateDate gt 2024-01-01T00:00:00Z",
  "idempotency_key": "manual-1",
  "tenant_slug": "default",
  "extra_odata_params": {}
}
```

### Exemplos (curl)

```bash
curl -X POST http://127.0.0.1:8000/api/sync/deals/ ^
  -H "Content-Type: application/json" ^
  -d "{}"
```

```bash
curl -X POST http://127.0.0.1:8000/api/sync/full/ ^
  -H "Idempotency-Key: batch-001" ^
  -H "Content-Type: application/json" ^
  -d "{}"
```

## Scheduler (asyncio)

Loop periódico sem Celery:

```bash
python manage.py run_scheduler --interval 900 --tenant default
```

## Celery (opcional)

Com broker real, defina `CELERY_TASK_ALWAYS_EAGER=false` e suba o worker:

```bash
celery -A ploomes_service.celery worker -l info
```

Tasks registradas: `ploomes.celery.sync_deals`, `ploomes.celery.sync_contacts`, `ploomes.celery.sync_full`.

## Testes

```bash
pytest
```

## Notas

- **Activities**: o método `get_activities()` usa o path OData configurável `PLOOMES_ACTIVITIES_PATH` (padrão `InteractionRecords`). Ajuste conforme a documentação da sua conta Ploomes.
- **Logs**: em `DEBUG=true`, o formato de console é simplificado; em produção use `DEBUG=false` para JSON estruturado.
