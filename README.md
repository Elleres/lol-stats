# Riot Stats

Aplicação local-first para coletar dados da Riot API e preparar a base para um futuro dashboard/SaaS. O backend segue uma arquitetura em camadas desacopladas: modelos ORM, schemas DTO, serviços de negócio e controllers HTTP.

## Estrutura

```text
backend/
  app/
    controllers/
    models/
    schemas/
    services/
    database.py
  data/
  main.py
  run_ingestion.py
frontend/
  index.html
  styles.css
  app.js
```

## Configuração

```bash
cd backend
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Edite `.env` e informe `RIOT_API_KEY`.

## Executar API

```bash
cd backend
source .venv/bin/activate
set -a
source .env
set +a
uvicorn main:app --reload
```

A API sobe em `http://127.0.0.1:8000`. A documentação interativa fica em `http://127.0.0.1:8000/docs`.

## Rodar coleta via CLI

```bash
cd backend
source .venv/bin/activate
set -a
source .env
set +a
python run_ingestion.py --game-name Faker --tag-line KR1 --platform-route kr --count 10
```

## Frontend

Abra `frontend/index.html` no navegador com a API em execução. O frontend é desacoplado e consome apenas os endpoints HTTP do backend.

## Endpoints principais

- `GET /health`
- `GET /jogadores`
- `POST /jogadores/sync`
- `GET /jogadores/{jogador_id}/resumo`
- `GET /partidas/jogador/{jogador_id}`
- `POST /partidas/sync`

## Notas de API Riot

O projeto usa Riot ID como entrada e PUUID como identificador principal. Esse fluxo acompanha a orientação atual da Riot de evitar lookup por Summoner Name legado:

- Account-V1: `/riot/account/v1/accounts/by-riot-id/{gameName}/{tagLine}`
- Summoner-V4: `/lol/summoner/v4/summoners/by-puuid/{encryptedPUUID}`
- Match-V5: `/lol/match/v5/matches/by-puuid/{puuid}/ids`
- Match-V5: `/lol/match/v5/matches/{matchId}`

Referência: https://developer.riotgames.com/docs/lol
