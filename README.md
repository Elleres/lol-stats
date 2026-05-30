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

Para iniciar o bot do Discord junto com a API e receber notificações de jogo ao vivo pelo próprio bot, configure:

```bash
LIVE_GAME_MONITOR_ENABLED=true
LIVE_GAME_MONITOR_INTERVAL_SECONDS=30
LIVE_GAME_NOTIFY_QUEUE_IDS=420,440
DISCORD_BOT_TOKEN=seu-token-do-bot
DISCORD_SERVER_ID=id-do-servidor
DISCORD_NOTIFICATION_CHANNEL_ID=id-do-canal
DISCORD_BOT_AUTOSTART_ENABLED=true
DISCORD_BOT_NOTIFICATIONS_ENABLED=true
DISCORD_BOT_NOTIFICATION_TIMEOUT_SECONDS=10
```

Nesse modo, o backend inicia `backend/discord-bot/bot.py` no mesmo processo da API. Quando o monitor detectar uma partida ranqueada ao vivo nova, ele chama o bot internamente e o bot publica no canal configurado. O caminho antigo por webhook HTTP foi removido; o Discord bot local é o único destino de notificação. O monitor roda junto com o backend, verifica todos os jogadores salvos a cada 30 segundos por padrão e evita reenviar a mesma partida para o mesmo destino.

Se preferir configurar pelo Discord, rode `/set_notification_channel` no canal que deve receber os alertas. Esse comando salva o canal em `backend/discord-bot/config.json` e tem prioridade sobre `DISCORD_NOTIFICATION_CHANNEL_ID`.

Por padrão, o bot só notifica filas ranqueadas: `420` para Ranked Solo/Duo e `440` para Ranked Flex. Ajuste `LIVE_GAME_NOTIFY_QUEUE_IDS` se quiser testar outras filas.

Payload interno enviado ao bot:

```json
{
  "event": "live_game_detected",
  "player": {
    "id": 1,
    "riot_id": "Player#BR1",
    "platform_route": "br1"
  },
  "game": {
    "game_id": 123456,
    "map_id": 11,
    "queue_id": 420
  },
  "participants": []
}
```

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
- `PATCH /jogadores/{jogador_id}`
- `DELETE /jogadores/{jogador_id}`
- `GET /jogadores/{jogador_id}/resumo`
- `GET /jogadores/{jogador_id}/jogo-atual`
- `GET /partidas/jogador/{jogador_id}`
- `GET /partidas/{match_id}`
- `GET /partidas/{match_id}/detalhes`
- `GET /partidas/{match_id}/timeline`
- `POST /partidas/sync`
- `GET /monitoramento/status`
- `POST /monitoramento/verificar-agora`
- `POST /monitoramento/check-now`
- `DELETE /monitoramento/notificacoes/jogador/{jogador_id}`

O bot do Discord também registra os comandos `/check_live_games`, que força o mesmo ciclo de verificação do monitor e responde com o resumo da execução, `/print_state`, que imprime um diagnóstico local com jogadores, links do Discord e settings sem expor tokens, `/set_loss_mock`, que ativa ou desativa a zoação por derrota para um jogador rastreado, `/link_user`, que associa um usuário do Discord a uma conta Riot para marcá-lo com `@` quando essa conta perder, `/unlink_user`, que remove essa associação, `/delete_player`, que remove o jogador e apaga do backend os dados locais relacionados a ele, e `/delete_notification`, que limpa a entrega da última notificação de jogo ao vivo do jogador e força uma nova verificação. Quando `mock_on_loss` está ativo, o monitor verifica o resultado da partida ranqueada detectada depois que ela termina e envia uma mensagem leve de provocação se o jogador perdeu.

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
