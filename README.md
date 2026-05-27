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

O frontend também é servido pelo backend:

```text
http://127.0.0.1:8000/
```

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

Com a API em execução, acesse `http://127.0.0.1:8000/`. Os arquivos continuam desacoplados em `frontend/`, mas o FastAPI serve a página e os assets estáticos para evitar problemas de origem, CORS e URL base.

## Endpoints principais

- `GET /health`
- `GET /jogadores`
- `POST /jogadores/sync`
- `GET /jogadores/{jogador_id}/resumo`
- `GET /partidas/jogador/{jogador_id}`
- `GET /partidas/{match_id}`
- `GET /partidas/{match_id}/detalhes`
- `GET /partidas/{match_id}/timeline`
- `POST /partidas/sync`

## Dados de partidas

A coleta de partidas salva três níveis de dados:

- `partidas`: metadados pesquisáveis da partida e o resumo do jogador rastreado, incluindo campeão, posição, KDA, farm, ouro, dano, visão, itens, fila, mapa, versão do jogo e timestamps.
- `partida_participantes`: uma linha por participante da partida, com Riot ID, PUUID, campeão, posição, KDA, farm, ouro, dano, visão, feitiços, itens, perks, challenges, missions e payload bruto do participante.
- `partida_times`: uma linha por time da partida, com resultado, bans, objetivos, first objective e contadores de barão, dragão, torres, inibidores, Arauto e Voidgrubs.
- `partida_timeline_frames`: uma linha por frame da timeline da partida.
- `partida_timeline_participant_frames`: snapshots por participante em cada frame, com ouro, nível, XP, farm, posição e damage stats.
- `partida_timeline_events`: eventos ordenados da timeline, como kills, compras de item, objetivos, wards, torres, level-ups e fim de jogo.

O payload bruto da Riot também continua salvo para preservar compatibilidade com campos novos que a API possa adicionar.

Por padrão, `POST /partidas/sync` também coleta timeline. Envie `"include_timeline": false` se quiser reduzir chamadas para a Riot API.

## Notas de API Riot

O projeto usa Riot ID como entrada e PUUID como identificador principal. Esse fluxo acompanha a orientação atual da Riot de evitar lookup por Summoner Name legado:

- Account-V1: `/riot/account/v1/accounts/by-riot-id/{gameName}/{tagLine}`
- Summoner-V4: `/lol/summoner/v4/summoners/by-puuid/{encryptedPUUID}`
- Match-V5: `/lol/match/v5/matches/by-puuid/{puuid}/ids`
- Match-V5: `/lol/match/v5/matches/{matchId}`

Referência: https://developer.riotgames.com/docs/lol
