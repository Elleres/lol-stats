const API_BASE_URL = window.location.protocol === "file:" ? "http://127.0.0.1:8000" : window.location.origin;

const form = document.querySelector("#sync-form");
const syncButton = document.querySelector("#sync-button");
const refreshButton = document.querySelector("#refresh-button");
const statusLine = document.querySelector("#status-line");
const summaryGrid = document.querySelector("#summary-grid");
const playersContainer = document.querySelector("#players");
const matchesContainer = document.querySelector("#matches");
const matchesFooter = document.querySelector("#matches-footer");
const matchDetailContainer = document.querySelector("#match-detail");
const playersCount = document.querySelector("#players-count");
const matchesCount = document.querySelector("#matches-count");
const detailLabel = document.querySelector("#detail-label");
const viewTabs = document.querySelectorAll("[data-view]");
const viewPanels = document.querySelectorAll("[data-view-panel]");
const MATCH_PAGE_SIZE = 10;

const state = {
  players: [],
  matches: [],
  selectedPlayerId: null,
  selectedMatchId: null,
  activeView: "overview",
  matchOffset: 0,
  matchesHasMore: false,
};

/**
 * Escapes a value for safe HTML interpolation.
 *
 * Parameters:
 * ----------
 * value : unknown
 *   Value that will be inserted into HTML.
 *
 * Returns:
 * -------
 * string
 *   HTML-escaped string representation of the value.
 */
function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

/**
 * Formats a nullable number for dense table display.
 *
 * Parameters:
 * ----------
 * value : number | null | undefined
 *   Numeric value returned by the backend.
 *
 * Returns:
 * -------
 * string
 *   Localized number or a placeholder dash.
 */
function formatNumber(value) {
  return value === null || value === undefined ? "-" : Number(value).toLocaleString("pt-BR");
}

/**
 * Formats an ISO date returned by the backend.
 *
 * Parameters:
 * ----------
 * value : string | null | undefined
 *   ISO date string returned by the backend.
 *
 * Returns:
 * -------
 * string
 *   Localized date/time or a placeholder dash.
 */
function formatDate(value) {
  return value ? new Date(value).toLocaleString("pt-BR") : "-";
}

/**
 * Formats a boolean match result.
 *
 * Parameters:
 * ----------
 * didWin : boolean | null | undefined
 *   Win flag returned by the backend.
 *
 * Returns:
 * -------
 * string
 *   Human-readable match result.
 */
function formatResult(didWin) {
  if (didWin === true) return "Vitória";
  if (didWin === false) return "Derrota";
  return "-";
}

/**
 * Formats Riot team IDs as side labels.
 *
 * Parameters:
 * ----------
 * teamId : number | null | undefined
 *   Riot team ID, commonly 100 or 200.
 *
 * Returns:
 * -------
 * string
 *   Human-readable side label.
 */
function formatTeamSide(teamId) {
  if (teamId === 100) return "Lado azul";
  if (teamId === 200) return "Lado vermelho";
  return teamId === null || teamId === undefined ? "-" : `Time ${teamId}`;
}

/**
 * Formats Riot map IDs as human-readable map names.
 *
 * Parameters:
 * ----------
 * mapId : number | null | undefined
 *   Riot map ID returned by Match-V5.
 *
 * Returns:
 * -------
 * string
 *   Display name for the map.
 */
function formatMapName(mapId) {
  const maps = {
    11: "Summoner's Rift",
    12: "Howling Abyss",
    21: "Nexus Blitz",
    22: "Teamfight Tactics",
    30: "Arena",
  };
  return maps[Number(mapId)] ?? (mapId === null || mapId === undefined ? "-" : `Mapa ${mapId}`);
}

/**
 * Formats Riot queue IDs as human-readable queue names.
 *
 * Parameters:
 * ----------
 * queueId : number | null | undefined
 *   Riot queue ID returned by Match-V5.
 *
 * Returns:
 * -------
 * string
 *   Display name for the queue.
 */
function formatQueueName(queueId) {
  const queues = {
    400: "Normal Draft",
    420: "Ranked Solo/Duo",
    430: "Normal Blind",
    440: "Ranked Flex",
    450: "ARAM",
    480: "Swiftplay",
    490: "Quickplay",
    700: "Clash",
    1700: "Arena",
  };
  return queues[Number(queueId)] ?? (queueId === null || queueId === undefined ? "-" : `Fila ${queueId}`);
}

/**
 * Formats map and queue together for match detail display.
 *
 * Parameters:
 * ----------
 * match : object
 *   Match payload returned by the backend.
 *
 * Returns:
 * -------
 * string
 *   Combined map and queue label.
 */
function formatMapQueue(match) {
  return `${formatMapName(match.map_id)} / ${formatQueueName(match.queue_id)}`;
}

/**
 * Formats Riot timeline event type constants.
 *
 * Parameters:
 * ----------
 * eventType : string | null | undefined
 *   Riot timeline event type such as CHAMPION_KILL.
 *
 * Returns:
 * -------
 * string
 *   Human-readable event type label.
 */
function formatEventType(eventType) {
  const labels = {
    ASCENDED_EVENT: "Evento Ascension",
    BUILDING_KILL: "Estrutura destruída",
    CHAMPION_KILL: "Abate de campeão",
    CHAMPION_SPECIAL_KILL: "Abate especial",
    ELITE_MONSTER_KILL: "Monstro épico abatido",
    GAME_END: "Fim de jogo",
    ITEM_DESTROYED: "Item destruído",
    ITEM_PURCHASED: "Item comprado",
    ITEM_SOLD: "Item vendido",
    ITEM_UNDO: "Compra desfeita",
    LEVEL_UP: "Subiu de nível",
    PAUSE_END: "Fim da pausa",
    SKILL_LEVEL_UP: "Habilidade evoluída",
    TURRET_PLATE_DESTROYED: "Placa destruída",
    WARD_KILL: "Sentinela removida",
    WARD_PLACED: "Sentinela colocada",
  };
  if (!eventType) return "-";
  return labels[eventType] ?? eventType.toLowerCase().replaceAll("_", " ").replace(/^\w/, (letter) => letter.toUpperCase());
}

/**
 * Formats a timeline timestamp in milliseconds as a minute label.
 *
 * Parameters:
 * ----------
 * timestamp : number | null | undefined
 *   Timeline timestamp in milliseconds.
 *
 * Returns:
 * -------
 * string
 *   Minute label suitable for event display.
 */
function formatMinute(timestamp) {
  if (timestamp === null || timestamp === undefined) return "-";
  return `${Math.floor(timestamp / 60000)}:${String(Math.floor((timestamp % 60000) / 1000)).padStart(2, "0")}`;
}

/**
 * Computes total creep score from lane and neutral minion counts.
 *
 * Parameters:
 * ----------
 * match : object
 *   Match or participant payload returned by the backend.
 *
 * Returns:
 * -------
 * number
 *   Total minions plus neutral minions.
 */
function totalCs(match) {
  return (match.total_minions_killed ?? 0) + (match.neutral_minions_killed ?? 0);
}

/**
 * Returns the visual class for win/loss rows.
 *
 * Parameters:
 * ----------
 * didWin : boolean | null | undefined
 *   Win flag returned by the backend.
 *
 * Returns:
 * -------
 * string
 *   CSS class name for the row state.
 */
function resultRowClass(didWin) {
  if (didWin === true) return "row-win";
  if (didWin === false) return "row-loss";
  return "";
}

/**
 * Sorts participants by side and common Summoner's Rift position order.
 *
 * Parameters:
 * ----------
 * participants : Array<object>
 *   Participant rows returned by the backend.
 *
 * Returns:
 * -------
 * Array<object>
 *   Sorted copy of the participant array.
 */
function sortParticipantsByTeam(participants) {
  const positionOrder = {
    TOP: 1,
    JUNGLE: 2,
    MIDDLE: 3,
    MID: 3,
    BOTTOM: 4,
    BOT: 4,
    UTILITY: 5,
    SUPPORT: 5,
  };
  return [...(participants ?? [])].sort((left, right) => {
    const leftTeam = left.team_id ?? 999;
    const rightTeam = right.team_id ?? 999;
    if (leftTeam !== rightTeam) return leftTeam - rightTeam;
    const leftPosition = positionOrder[left.team_position || left.individual_position] ?? 99;
    const rightPosition = positionOrder[right.team_position || right.individual_position] ?? 99;
    return leftPosition - rightPosition;
  });
}

/**
 * Builds a participant lookup keyed by timeline participant ID.
 *
 * Parameters:
 * ----------
 * participants : Array<object>
 *   Participant rows returned by the match detail endpoint.
 *
 * Returns:
 * -------
 * Map<number, object>
 *   Participant map keyed by participant_id.
 */
function buildParticipantMap(participants) {
  return new Map((participants ?? []).map((participant) => [participant.participant_id, participant]));
}

/**
 * Formats a participant as champion plus optional Riot ID.
 *
 * Parameters:
 * ----------
 * participant : object | undefined
 *   Participant row returned by the backend.
 * fallbackId : number | null | undefined
 *   Participant ID to display when no participant row is available.
 *
 * Returns:
 * -------
 * string
 *   Human-readable participant label.
 */
function formatParticipantLabel(participant, fallbackId) {
  if (!participant) {
    if (fallbackId === null || fallbackId === undefined) return "-";
    return Number(fallbackId) > 0 ? `Participante ${fallbackId}` : "Participante desconhecido";
  }

  const champion = participant.champion_name || "Campeão desconhecido";
  const player = participant.riot_id_game_name || participant.summoner_name;
  return player ? `${champion} (${player})` : champion;
}

/**
 * Updates the frontend status line.
 *
 * Parameters:
 * ----------
 * message : string
 *   Text to show to the user.
 * isError : boolean
 *   Whether the status should use error styling.
 *
 * Returns:
 * -------
 * void
 *   The function mutates the DOM status element.
 */
function setStatus(message, isError = false) {
  statusLine.textContent = message;
  statusLine.classList.toggle("error", isError);
}

/**
 * Toggles form action buttons during backend work.
 *
 * Parameters:
 * ----------
 * isBusy : boolean
 *   Whether an API request is currently running.
 *
 * Returns:
 * -------
 * void
 *   The function mutates button disabled states.
 */
function setBusy(isBusy) {
  syncButton.disabled = isBusy;
  refreshButton.disabled = isBusy;
  const loadMoreButton = document.querySelector("#load-more-matches");
  if (loadMoreButton) {
    loadMoreButton.disabled = isBusy;
  }
}

/**
 * Switches between top-level dashboard views.
 *
 * Parameters:
 * ----------
 * viewName : string
 *   View key from a tab button data-view attribute.
 *
 * Returns:
 * -------
 * void
 *   The function mutates tab and page visibility state.
 */
function setActiveView(viewName) {
  state.activeView = viewName;
  viewTabs.forEach((tab) => {
    const isActive = tab.dataset.view === viewName;
    tab.classList.toggle("active", isActive);
    tab.setAttribute("aria-selected", String(isActive));
  });
  viewPanels.forEach((panel) => {
    const isActive = panel.dataset.viewPanel === viewName;
    panel.classList.toggle("active-view", isActive);
    panel.hidden = !isActive;
  });
}

/**
 * Finds the player currently selected in the dashboard state.
 *
 * Parameters:
 * ----------
 * preferredIdentity : object | null
 *   Riot ID payload that should be selected after refreshing the player list.
 *
 * Returns:
 * -------
 * object | undefined
 *   Selected player row when one exists.
 */
function getSelectedPlayer() {
  return state.players.find((player) => player.id === state.selectedPlayerId);
}

/**
 * Copies the selected player's Riot ID values into the sync form.
 *
 * Parameters:
 * ----------
 * None
 *
 * Returns:
 * -------
 * void
 *   The function mutates the form fields for game name, tag line, and platform route.
 */
function syncSelectedPlayerToForm() {
  const player = getSelectedPlayer();
  if (!player) {
    return;
  }

  form.elements.game_name.value = player.game_name ?? "";
  form.elements.tag_line.value = player.tag_line ?? "";
  const platformRoute = String(player.platform_route ?? "br1").toLowerCase();
  const routeOption = [...form.elements.platform_route.options].find((option) => option.value === platformRoute);
  if (!routeOption) {
    form.elements.platform_route.add(new Option(platformRoute.toUpperCase(), platformRoute));
  }
  form.elements.platform_route.value = platformRoute;
}

/**
 * Normalizes one Riot ID segment for identity comparisons.
 *
 * Parameters:
 * ----------
 * value : unknown
 *   Game name or tag line value.
 *
 * Returns:
 * -------
 * string
 *   Canonical comparison key with whitespace removed and lowercase letters.
 */
function normalizeRiotIdPart(value) {
  return String(value ?? "")
    .replace(/\s+/g, "")
    .toLowerCase();
}

/**
 * Finds a tracked player matching a submitted Riot ID payload.
 *
 * Parameters:
 * ----------
 * identity : object
 *   Submitted game name, tag line, and platform route.
 *
 * Returns:
 * -------
 * object | undefined
 *   Matching tracked player when present in local state.
 */
function findPlayerByIdentity(identity) {
  const gameName = normalizeRiotIdPart(identity.game_name);
  const tagLine = normalizeRiotIdPart(identity.tag_line);
  const platformRoute = String(identity.platform_route ?? "br1").trim().toLowerCase();
  return state.players.find(
    (player) =>
      normalizeRiotIdPart(player.game_name) === gameName &&
      normalizeRiotIdPart(player.tag_line) === tagLine &&
      String(player.platform_route ?? "").trim().toLowerCase() === platformRoute,
  );
}

/**
 * Sends a JSON request to the backend API.
 *
 * Parameters:
 * ----------
 * path : string
 *   API route path beginning with a slash.
 * options : RequestInit
 *   Optional fetch configuration.
 *
 * Returns:
 * -------
 * Promise<any>
 *   Parsed JSON payload returned by the backend.
 */
async function request(path, options = {}) {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}));
    throw new Error(payload.detail || `HTTP ${response.status}`);
  }
  if (response.status === 204) {
    return null;
  }
  return response.json();
}

/**
 * Renders player aggregate metrics.
 *
 * Parameters:
 * ----------
 * summary : object | null
 *   Summary payload returned by GET /jogadores/{id}/resumo.
 *
 * Returns:
 * -------
 * void
 *   The function mutates the summary grid.
 */
function renderSummary(summary) {
  if (!summary) {
    summaryGrid.innerHTML = "";
    return;
  }

  const metrics = [
    ["Partidas", summary.total_partidas],
    ["Win rate", `${summary.win_rate}%`],
    ["Vitórias", summary.vitorias],
    ["Derrotas", summary.derrotas],
    ["Média KDA", `${summary.media_kills}/${summary.media_deaths}/${summary.media_assists}`],
  ];

  summaryGrid.innerHTML = metrics
    .map(
      ([label, value]) => `
        <div class="metric">
          <span>${escapeHtml(label)}</span>
          <strong>${escapeHtml(value)}</strong>
        </div>
      `,
    )
    .join("");
}

/**
 * Renders tracked players into the players table.
 *
 * Parameters:
 * ----------
 * players : Array<object>
 *   Players returned by GET /jogadores.
 *
 * Returns:
 * -------
 * void
 *   The function mutates the players table container.
 */
function renderPlayers(players) {
  playersCount.textContent = String(players.length);

  if (!players.length) {
    playersContainer.innerHTML = '<div class="empty">Nenhum jogador sincronizado.</div>';
    return;
  }

  playersContainer.innerHTML = `
    <table>
      <thead>
        <tr>
          <th>Riot ID</th>
          <th>Região</th>
          <th>Nível</th>
          <th>Zoar derrota</th>
          <th>Atualizado</th>
          <th>Ações</th>
        </tr>
      </thead>
      <tbody>
        ${players
          .map(
            (player) => `
              <tr class="${player.id === state.selectedPlayerId ? "selected-row" : ""}" data-player-id="${player.id}">
                <td>${escapeHtml(player.game_name)}#${escapeHtml(player.tag_line)}</td>
                <td>${escapeHtml(player.platform_route.toUpperCase())}</td>
                <td>${formatNumber(player.summoner_level)}</td>
                <td>
                  <label class="loss-mock-toggle">
                    <input
                      type="checkbox"
                      data-player-mock-toggle
                      data-player-id="${player.id}"
                      ${player.mock_on_loss ? "checked" : ""}
                    />
                    <span>${player.mock_on_loss ? "Ativo" : "Off"}</span>
                  </label>
                </td>
                <td>${formatDate(player.updated_at)}</td>
                <td>
                  <button class="table-action danger-action" type="button" data-player-delete data-player-id="${player.id}">
                    Remover
                  </button>
                </td>
              </tr>
            `,
          )
          .join("")}
      </tbody>
    </table>
  `;
}

/**
 * Renders stored matches into the matches table.
 *
 * Parameters:
 * ----------
 * matches : Array<object>
 *   Matches returned by GET /partidas/jogador/{id}.
 *
 * Returns:
 * -------
 * void
 *   The function mutates the matches table container.
 */
function renderMatches(matches) {
  matchesCount.textContent = `${matches.length}${state.matchesHasMore ? "+" : ""}`;

  if (!matches.length) {
    matchesContainer.innerHTML = '<div class="empty">Nenhuma partida armazenada.</div>';
    renderMatchesFooter();
    return;
  }

  matchesContainer.innerHTML = `
    <table>
      <thead>
        <tr>
          <th>Partida</th>
          <th>Campeão</th>
          <th>Fila</th>
          <th>K/D/A</th>
          <th>CS</th>
          <th>Dano</th>
          <th>Visão</th>
          <th>Ouro</th>
          <th>Resultado</th>
          <th></th>
        </tr>
      </thead>
      <tbody>
        ${matches
          .map(
            (match) => `
              <tr class="${match.match_id === state.selectedMatchId ? "selected-row" : ""}" data-match-id="${escapeHtml(match.match_id)}">
                <td>${escapeHtml(match.match_id)}</td>
                <td>${escapeHtml(match.champion_name ?? "-")}</td>
                <td>${escapeHtml(formatQueueName(match.queue_id))}</td>
                <td>${formatNumber(match.kills)}/${formatNumber(match.deaths)}/${formatNumber(match.assists)}</td>
                <td>${formatNumber(totalCs(match))}</td>
                <td>${formatNumber(match.total_damage_dealt_to_champions)}</td>
                <td>${formatNumber(match.vision_score)}</td>
                <td>${formatNumber(match.gold_earned)}</td>
                <td><span class="result ${match.win ? "win" : "loss"}">${formatResult(match.win)}</span></td>
                <td><button class="table-action" type="button" data-match-id="${escapeHtml(match.match_id)}">Detalhes</button></td>
              </tr>
            `,
          )
          .join("")}
      </tbody>
    </table>
  `;
  renderMatchesFooter();
}

/**
 * Renders pagination controls for the matches table.
 *
 * Parameters:
 * ----------
 * None
 *
 * Returns:
 * -------
 * void
 *   The function mutates the matches footer container.
 */
function renderMatchesFooter() {
  if (!state.selectedPlayerId || !state.matches.length) {
    matchesFooter.innerHTML = "";
    return;
  }

  if (!state.matchesHasMore) {
    matchesFooter.innerHTML = `<span>${formatNumber(state.matches.length)} partidas carregadas.</span>`;
    return;
  }

  matchesFooter.innerHTML = `
    <button id="load-more-matches" class="button-secondary footer-action" type="button">
      Carregar mais partidas
    </button>
    <span>${formatNumber(state.matches.length)} partidas carregadas.</span>
  `;
}

/**
 * Renders team objective rows for a detailed match.
 *
 * Parameters:
 * ----------
 * teams : Array<object>
 *   Team rows returned by GET /partidas/{match_id}/detalhes.
 *
 * Returns:
 * -------
 * string
 *   HTML table containing team objective summaries.
 */
function renderTeams(teams) {
  if (!teams.length) {
    return '<div class="empty compact">Sem dados de times.</div>';
  }

  const sortedTeams = [...teams].sort((left, right) => (left.team_id ?? 999) - (right.team_id ?? 999));

  return `
    <div class="table-wrap detail-table">
      <table>
        <thead>
          <tr>
            <th>Time</th>
            <th>Kills</th>
            <th>Dragões</th>
            <th>Barões</th>
            <th>Torres</th>
            <th>Inibidores</th>
            <th>Voidgrubs</th>
          </tr>
        </thead>
        <tbody>
          ${sortedTeams
            .map(
              (team) => `
                <tr class="team-row ${resultRowClass(team.win)}">
                  <td>${escapeHtml(formatTeamSide(team.team_id))}</td>
                  <td>${formatNumber(team.champion_kills)}</td>
                  <td>${formatNumber(team.dragon_kills)}</td>
                  <td>${formatNumber(team.baron_kills)}</td>
                  <td>${formatNumber(team.tower_kills)}</td>
                  <td>${formatNumber(team.inhibitor_kills)}</td>
                  <td>${formatNumber(team.horde_kills)}</td>
                </tr>
              `,
            )
            .join("")}
        </tbody>
      </table>
    </div>
  `;
}

/**
 * Renders participant rows for a detailed match.
 *
 * Parameters:
 * ----------
 * participants : Array<object>
 *   Participant rows returned by GET /partidas/{match_id}/detalhes.
 *
 * Returns:
 * -------
 * string
 *   HTML table containing participant summaries.
 */
function renderParticipants(participants) {
  if (!participants.length) {
    return '<div class="empty compact">Sem dados de participantes.</div>';
  }

  const sortedParticipants = sortParticipantsByTeam(participants);
  let previousTeamId = null;
  const participantRows = sortedParticipants
    .map((participant) => {
      const divider =
        participant.team_id !== previousTeamId
          ? `
            <tr class="team-divider ${participant.team_id === 100 ? "team-divider-blue" : "team-divider-red"}">
              <td colspan="10">${escapeHtml(formatTeamSide(participant.team_id))}</td>
            </tr>
          `
          : "";
      previousTeamId = participant.team_id;
      return `
        ${divider}
        <tr class="participant-row ${resultRowClass(participant.win)}">
          <td>${escapeHtml(participant.riot_id_game_name || participant.summoner_name || "Desconhecido")}${participant.riot_id_tagline ? `#${escapeHtml(participant.riot_id_tagline)}` : ""}</td>
          <td>${escapeHtml(formatTeamSide(participant.team_id))}</td>
          <td>${escapeHtml(participant.champion_name ?? "-")}</td>
          <td>${escapeHtml(participant.team_position || participant.individual_position || "-")}</td>
          <td>${formatNumber(participant.kills)}/${formatNumber(participant.deaths)}/${formatNumber(participant.assists)}</td>
          <td>${formatNumber(totalCs(participant))}</td>
          <td>${formatNumber(participant.total_damage_dealt_to_champions)}</td>
          <td>${formatNumber(participant.vision_score)}</td>
          <td>${formatNumber(participant.gold_earned)}</td>
          <td><span class="result ${participant.win ? "win" : "loss"}">${formatResult(participant.win)}</span></td>
        </tr>
      `;
    })
    .join("");

  return `
    <div class="table-wrap detail-table">
      <table>
        <thead>
          <tr>
            <th>Jogador</th>
            <th>Time</th>
            <th>Campeão</th>
            <th>Posição</th>
            <th>K/D/A</th>
            <th>CS</th>
            <th>Dano</th>
            <th>Visão</th>
            <th>Ouro</th>
            <th>Resultado</th>
          </tr>
        </thead>
        <tbody>
          ${participantRows}
        </tbody>
      </table>
    </div>
  `;
}

/**
 * Flattens timeline frame events into one ordered array.
 *
 * Parameters:
 * ----------
 * timeline : object | null
 *   Timeline payload returned by GET /partidas/{match_id}/timeline.
 *
 * Returns:
 * -------
 * Array<object>
 *   Ordered event list across every frame.
 */
function flattenTimelineEvents(timeline) {
  return (timeline?.frames ?? []).flatMap((frame) => frame.events ?? []);
}

/**
 * Extracts all participant IDs involved in a timeline event.
 *
 * Parameters:
 * ----------
 * event : object
 *   Timeline event returned by the backend.
 *
 * Returns:
 * -------
 * Array<number>
 *   Unique positive participant IDs associated with the event.
 */
function eventParticipantIds(event) {
  const ids = [
    event.participant_id,
    event.killer_id,
    event.victim_id,
    event.creator_id,
    ...(event.assisting_participant_ids ?? []),
  ];
  return [...new Set(ids.map(Number).filter((id) => Number.isInteger(id) && id > 0))];
}

/**
 * Summarizes event counts by timeline event type.
 *
 * Parameters:
 * ----------
 * events : Array<object>
 *   Timeline events returned by the backend.
 *
 * Returns:
 * -------
 * Array<Array<string | number>>
 *   Event type and count tuples sorted by count descending.
 */
function eventCounts(events) {
  const counts = new Map();
  events.forEach((event) => {
    const key = event.event_type ?? "UNKNOWN";
    counts.set(key, (counts.get(key) ?? 0) + 1);
  });
  return [...counts.entries()].sort((a, b) => b[1] - a[1]);
}

/**
 * Builds filter controls for the timeline event table.
 *
 * Parameters:
 * ----------
 * events : Array<object>
 *   Timeline events returned by the backend.
 * participants : Array<object>
 *   Participant rows returned by the match detail endpoint.
 *
 * Returns:
 * -------
 * string
 *   HTML controls for participant and event type filters.
 */
function renderTimelineFilters(events, participants) {
  const eventTypeCounts = new Map(eventCounts(events));
  const eventTypes = [...eventTypeCounts.keys()].sort((left, right) =>
    formatEventType(left).localeCompare(formatEventType(right), "pt-BR"),
  );

  return `
    <div class="timeline-controls">
      <label>
        Jogador
        <select id="timeline-player-filter">
          <option value="">Todos os jogadores</option>
          ${(participants ?? [])
            .map(
              (participant) => `
                <option value="${participant.participant_id}">
                  ${escapeHtml(formatParticipantLabel(participant, participant.participant_id))}
                </option>
              `,
            )
            .join("")}
        </select>
      </label>
      <label>
        Evento
        <select id="timeline-event-filter">
          <option value="">Todos os tipos</option>
          ${eventTypes
            .map(
              (type) => `
                <option value="${escapeHtml(type)}">
                  ${escapeHtml(formatEventType(type))} (${formatNumber(eventTypeCounts.get(type))})
                </option>
              `,
            )
            .join("")}
        </select>
      </label>
      <span id="timeline-visible-count" class="timeline-visible-count">
        ${formatNumber(events.length)} eventos
      </span>
    </div>
  `;
}

/**
 * Applies selected timeline filters to the rendered event rows.
 *
 * Parameters:
 * ----------
 * None
 *
 * Returns:
 * -------
 * void
 *   The function mutates event row visibility and the filtered count label.
 */
function applyTimelineFilters() {
  const playerFilter = document.querySelector("#timeline-player-filter");
  const eventFilter = document.querySelector("#timeline-event-filter");
  const visibleCount = document.querySelector("#timeline-visible-count");
  const rows = [...document.querySelectorAll(".timeline-events-table tbody tr")];
  if (!playerFilter || !eventFilter || !visibleCount || !rows.length) {
    return;
  }

  const participantId = playerFilter.value;
  const eventType = eventFilter.value;
  let visibleRows = 0;

  rows.forEach((row) => {
    const participantIds = row.dataset.participantIds ? row.dataset.participantIds.split(",") : [];
    const matchesPlayer = !participantId || participantIds.includes(participantId);
    const matchesType = !eventType || row.dataset.eventType === eventType;
    const isVisible = matchesPlayer && matchesType;
    row.hidden = !isVisible;
    if (isVisible) {
      visibleRows += 1;
    }
  });

  visibleCount.textContent = `${formatNumber(visibleRows)} de ${formatNumber(rows.length)} eventos`;
}

/**
 * Builds a compact description for a timeline event.
 *
 * Parameters:
 * ----------
 * event : object
 *   Timeline event returned by the backend.
 * participantMap : Map<number, object>
 *   Lookup map from participant ID to participant detail row.
 *
 * Returns:
 * -------
 * string
 *   Human-readable event detail text.
 */
function describeTimelineEvent(event, participantMap) {
  if (event.event_type === "CHAMPION_KILL") {
    const killer = formatParticipantLabel(participantMap.get(event.killer_id), event.killer_id);
    const victim = formatParticipantLabel(participantMap.get(event.victim_id), event.victim_id);
    const assistants = (event.assisting_participant_ids ?? [])
      .map((participantId) => formatParticipantLabel(participantMap.get(participantId), participantId))
      .filter((label) => label !== "-");
    const assistText = assistants.length ? `Assistência: ${assistants.join(", ")}` : "Sem assistência";
    return `Abate: ${killer}. Morte: ${victim}. ${assistText}.`;
  }
  if (event.event_type === "ELITE_MONSTER_KILL") {
    const killer = formatParticipantLabel(participantMap.get(event.killer_id), event.killer_id);
    const monster = formatEventType(event.monster_sub_type || event.monster_type || "monster");
    return `${killer} abateu ${monster}`;
  }
  if (event.event_type === "BUILDING_KILL") {
    const killer = formatParticipantLabel(participantMap.get(event.killer_id), event.killer_id);
    return `${killer} destruiu ${formatEventType(event.building_type || "building")} em ${formatEventType(event.lane_type || "lane")}`;
  }
  if (event.event_type === "ITEM_PURCHASED") {
    return `${formatParticipantLabel(participantMap.get(event.participant_id), event.participant_id)} comprou item ${event.item_id ?? "-"}`;
  }
  if (event.event_type === "ITEM_SOLD") {
    return `${formatParticipantLabel(participantMap.get(event.participant_id), event.participant_id)} vendeu item ${event.item_id ?? "-"}`;
  }
  if (event.event_type === "ITEM_DESTROYED") {
    return `${formatParticipantLabel(participantMap.get(event.participant_id), event.participant_id)} perdeu item ${event.item_id ?? "-"}`;
  }
  if (event.event_type === "ITEM_UNDO") {
    return `${formatParticipantLabel(participantMap.get(event.participant_id), event.participant_id)} desfez item ${event.after_id ?? "-"} para ${event.before_id ?? "-"}`;
  }
  if (event.event_type === "SKILL_LEVEL_UP") {
    return `${formatParticipantLabel(participantMap.get(event.participant_id), event.participant_id)} evoluiu habilidade ${event.skill_slot ?? "-"}`;
  }
  if (event.event_type === "LEVEL_UP") {
    return `${formatParticipantLabel(participantMap.get(event.participant_id), event.participant_id)} chegou ao nível ${event.level ?? "-"}`;
  }
  if (event.event_type === "CHAMPION_SPECIAL_KILL") {
    return `${formatParticipantLabel(participantMap.get(event.killer_id), event.killer_id)} fez ${formatEventType(event.kill_type || "abate especial")}`;
  }
  if (event.event_type === "TURRET_PLATE_DESTROYED") {
    return `${formatParticipantLabel(participantMap.get(event.killer_id), event.killer_id)} destruiu uma barricada em ${formatEventType(event.lane_type || "lane")}`;
  }
  if (event.event_type === "WARD_PLACED" || event.event_type === "WARD_KILL") {
    const actorId = event.creator_id ?? event.killer_id;
    return `${formatEventType(event.ward_type || "ward")} por ${formatParticipantLabel(participantMap.get(actorId), actorId)}`;
  }
  if (event.event_type === "GAME_END") {
    return `${formatTeamSide(event.winning_team)} venceu`;
  }
  const actorId = event.participant_id ?? event.killer_id ?? event.creator_id;
  return formatParticipantLabel(participantMap.get(actorId), actorId);
}

/**
 * Renders timeline frame and event summaries.
 *
 * Parameters:
 * ----------
 * timeline : object | null
 *   Timeline payload returned by GET /partidas/{match_id}/timeline.
 * participants : Array<object>
 *   Participant rows used to resolve timeline participant IDs.
 *
 * Returns:
 * -------
 * string
 *   HTML for timeline event counts and the complete event list.
 */
function renderTimeline(timeline, participants = []) {
  const frames = timeline?.frames ?? [];
  const events = flattenTimelineEvents(timeline);
  const participantMap = buildParticipantMap(participants);

  if (!frames.length) {
    return '<div class="empty compact">Timeline ainda não coletada para esta partida.</div>';
  }

  return `
    <div class="timeline-grid">
      <section>
        <div class="event-chip-row">
          <div class="event-chip">
            <span>Frames</span>
            <strong>${formatNumber(frames.length)}</strong>
          </div>
          <div class="event-chip">
            <span>Eventos</span>
            <strong>${formatNumber(events.length)}</strong>
          </div>
        </div>
        <h3>Tipos de evento</h3>
        <ul class="event-list">
          ${eventCounts(events)
            .slice(0, 8)
            .map(
              ([type, count]) => `
                <li>
                  <strong>${escapeHtml(formatEventType(type))}</strong>
                  <span>${formatNumber(count)} eventos</span>
                </li>
              `,
            )
            .join("")}
        </ul>
      </section>
      <section>
        <h3>Todos os eventos</h3>
        ${renderTimelineFilters(events, participants)}
        <div class="table-wrap detail-table timeline-events-table">
          <table>
            <thead>
              <tr>
                <th>Tempo</th>
                <th>Tipo</th>
                <th>Detalhe</th>
              </tr>
            </thead>
            <tbody>
              ${events
                .map(
                  (event) => `
                    <tr data-event-type="${escapeHtml(event.event_type ?? "")}" data-participant-ids="${escapeHtml(eventParticipantIds(event).join(","))}">
                      <td>${formatMinute(event.timestamp)}</td>
                      <td>${escapeHtml(formatEventType(event.event_type))}</td>
                      <td>${escapeHtml(describeTimelineEvent(event, participantMap))}</td>
                    </tr>
                  `,
                )
                .join("")}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  `;
}

/**
 * Renders detailed match data.
 *
 * Parameters:
 * ----------
 * detail : object | null
 *   Detailed match payload returned by GET /partidas/{match_id}/detalhes.
 * timeline : object | null
 *   Timeline payload returned by GET /partidas/{match_id}/timeline.
 *
 * Returns:
 * -------
 * void
 *   The function mutates the match detail container.
 */
function renderMatchDetail(detail, timeline = null) {
  if (!detail) {
    detailLabel.textContent = "Nenhuma partida";
    matchDetailContainer.className = "detail-empty";
    matchDetailContainer.textContent = "Nenhuma partida selecionada.";
    return;
  }

  detailLabel.textContent = detail.match_id;
  matchDetailContainer.className = "detail-content";
  matchDetailContainer.innerHTML = `
    <div class="detail-summary">
      <div>
        <span>Campeão</span>
        <strong>${escapeHtml(detail.champion_name ?? "-")}</strong>
      </div>
      <div>
        <span>K/D/A</span>
        <strong>${formatNumber(detail.kills)}/${formatNumber(detail.deaths)}/${formatNumber(detail.assists)}</strong>
      </div>
      <div>
        <span>Duração</span>
        <strong>${formatNumber(Math.round((detail.game_duration_seconds ?? 0) / 60))} min</strong>
      </div>
      <div>
        <span>Início</span>
        <strong>${formatDate(detail.game_start_timestamp || detail.game_creation)}</strong>
      </div>
      <div>
        <span>Versão</span>
        <strong>${escapeHtml(detail.game_version ?? "-")}</strong>
      </div>
      <div>
        <span>Mapa/Fila</span>
        <strong>${escapeHtml(formatMapQueue(detail))}</strong>
      </div>
    </div>

    <h3>Times</h3>
    ${renderTeams(detail.times ?? [])}

    <h3>Participantes</h3>
    ${renderParticipants(detail.participantes ?? [])}

    <h3>Timeline</h3>
    ${renderTimeline(timeline, detail.participantes ?? [])}
  `;
  applyTimelineFilters();
}

/**
 * Loads and renders match details for one match ID.
 *
 * Parameters:
 * ----------
 * matchId : string
 *   Riot match identifier.
 *
 * Returns:
 * -------
 * Promise<void>
 *   Resolves after detailed match data is rendered.
 */
async function loadMatchDetail(matchId) {
  state.selectedMatchId = matchId;
  renderMatches(state.matches);
  setStatus(`Carregando detalhes de ${matchId}...`);
  const [detail, timeline] = await Promise.all([
    request(`/partidas/${encodeURIComponent(matchId)}/detalhes`),
    request(`/partidas/${encodeURIComponent(matchId)}/timeline`),
  ]);
  renderMatchDetail(detail, timeline);
  setStatus(`Detalhes carregados para ${matchId}.`);
}

/**
 * Loads one paginated match page for a player.
 *
 * Parameters:
 * ----------
 * playerId : number
 *   Local database ID of the tracked player.
 * offset : number
 *   Number of ordered matches to skip before loading the next page.
 * limit : number
 *   Maximum number of matches to load.
 *
 * Returns:
 * -------
 * Promise<Array<object>>
 *   Match rows returned by the backend.
 */
async function loadMatchesPage(playerId, offset, limit = MATCH_PAGE_SIZE) {
  return request(`/partidas/jogador/${playerId}?limit=${limit}&offset=${offset}`);
}


/**
 * Updates the playful loss notification flag for one tracked player.
 *
 * Parameters:
 * ----------
 * playerId : number
 *   Local database ID of the tracked player.
 * enabled : boolean
 *   Whether loss-mock notifications should be enabled.
 *
 * Returns:
 * -------
 * Promise<object>
 *   Updated player returned by PATCH /jogadores/{id}.
 */
async function updatePlayerLossMock(playerId, enabled) {
  return request(`/jogadores/${playerId}`, {
    method: "PATCH",
    body: JSON.stringify({ mock_on_loss: enabled }),
  });
}

/**
 * Deletes one tracked player and its locally stored data.
 *
 * Parameters:
 * ----------
 * playerId : number
 *   Local database ID of the tracked player.
 *
 * Returns:
 * -------
 * Promise<null>
 *   Resolves when the backend returns an empty success response.
 */
async function deletePlayer(playerId) {
  return request(`/jogadores/${playerId}`, {
    method: "DELETE",
  });
}


/**
 * Loads the next page of matches for the selected player.
 *
 * Parameters:
 * ----------
 * None
 *
 * Returns:
 * -------
 * Promise<void>
 *   Resolves after additional match rows are appended and rendered.
 */
async function loadMoreMatches() {
  if (!state.selectedPlayerId || !state.matchesHasMore) {
    return;
  }

  setStatus("Carregando mais partidas...");
  let nextMatches = await loadMatchesPage(state.selectedPlayerId, state.matchOffset);
  let nextOffset = state.matchOffset + nextMatches.length;
  let apiLoadedOlderMatches = [];

  if (nextMatches.length < MATCH_PAGE_SIZE) {
    setStatus("Buscando mais partidas antigas na Riot API...");
    apiLoadedOlderMatches = await request(`/partidas/jogador/${state.selectedPlayerId}/carregar-mais`, {
      method: "POST",
    });
    if (apiLoadedOlderMatches.length) {
      const remainingSlots = MATCH_PAGE_SIZE - nextMatches.length;
      const olderStoredMatches = await loadMatchesPage(state.selectedPlayerId, nextOffset, remainingSlots);
      nextMatches = [...nextMatches, ...olderStoredMatches];
      nextOffset += olderStoredMatches.length;
    }
  }

  state.matches = [...state.matches, ...nextMatches];
  state.matchOffset = nextOffset;
  state.matchesHasMore = nextMatches.length === MATCH_PAGE_SIZE || apiLoadedOlderMatches.length > 0;
  renderMatches(state.matches);
  setStatus(
    nextMatches.length
      ? `${formatNumber(state.matches.length)} partidas carregadas.`
      : "Não há mais partidas para carregar.",
  );
}

/**
 * Loads matches and summary for the selected player.
 *
 * Parameters:
 * ----------
 * playerId : number
 *   Local database ID of the tracked player.
 *
 * Returns:
 * -------
 * Promise<void>
 *   Resolves after the player's summary and matches are rendered.
 */
async function loadPlayerData(playerId) {
  state.selectedPlayerId = Number(playerId);
  state.selectedMatchId = null;
  state.matchOffset = 0;
  state.matchesHasMore = false;
  syncSelectedPlayerToForm();
  renderPlayers(state.players);
  renderMatchDetail(null);

  const [summary, matches] = await Promise.all([
    request(`/jogadores/${playerId}/resumo`),
    loadMatchesPage(playerId, 0),
  ]);

  state.matches = matches;
  state.matchOffset = matches.length;
  state.matchesHasMore = matches.length > 0;
  renderSummary(summary);
  renderMatches(matches);
  if (matches.length) {
    await loadMatchDetail(matches[0].match_id);
  } else {
    setStatus("Jogador carregado sem partidas armazenadas.");
  }
}

/**
 * Loads tracked players from the backend and selects an active player.
 *
 * Parameters:
 * ----------
 * None
 *
 * Returns:
 * -------
 * Promise<void>
 *   Resolves after players and selected player data are rendered.
 */
async function loadPlayers(preferredIdentity = null) {
  state.players = await request("/jogadores");
  const preferredPlayer = preferredIdentity ? findPlayerByIdentity(preferredIdentity) : null;
  const stillSelected = state.players.some((player) => player.id === state.selectedPlayerId);
  state.selectedPlayerId = preferredPlayer?.id ?? (stillSelected ? state.selectedPlayerId : state.players[0]?.id ?? null);
  renderPlayers(state.players);

  if (state.selectedPlayerId) {
    await loadPlayerData(state.selectedPlayerId);
  } else {
    state.matches = [];
    state.matchOffset = 0;
    state.matchesHasMore = false;
    renderSummary(null);
    renderMatches([]);
    renderMatchDetail(null);
    setStatus("API conectada. Nenhum jogador sincronizado.");
  }
}

playersContainer.addEventListener("change", async (event) => {
  const toggle = event.target.closest("[data-player-mock-toggle]");
  if (!toggle) return;

  const playerId = Number(toggle.dataset.playerId);
  const enabled = toggle.checked;

  try {
    setBusy(true);
    const updatedPlayer = await updatePlayerLossMock(playerId, enabled);
    state.players = state.players.map((player) => (player.id === updatedPlayer.id ? updatedPlayer : player));
    renderPlayers(state.players);
    setStatus(
      enabled
        ? `Zoação por derrota ativada para ${updatedPlayer.game_name}#${updatedPlayer.tag_line}.`
        : `Zoação por derrota desativada para ${updatedPlayer.game_name}#${updatedPlayer.tag_line}.`,
    );
  } catch (error) {
    toggle.checked = !enabled;
    setStatus(error.message, true);
  } finally {
    setBusy(false);
  }
});

playersContainer.addEventListener("click", async (event) => {
  const deleteButton = event.target.closest("[data-player-delete]");
  if (deleteButton) {
    const playerId = Number(deleteButton.dataset.playerId);
    const player = state.players.find((candidate) => candidate.id === playerId);
    const riotId = player ? `${player.game_name}#${player.tag_line}` : "este jogador";
    const confirmed = window.confirm(
      `Remover ${riotId}? Isso apaga as partidas, timeline e notificações salvas desse jogador.`,
    );
    if (!confirmed) return;

    try {
      setBusy(true);
      await deletePlayer(playerId);
      if (state.selectedPlayerId === playerId) {
        state.selectedPlayerId = null;
      }
      await loadPlayers();
      setStatus(`${riotId} removido da lista com os dados relacionados.`);
    } catch (error) {
      setStatus(error.message, true);
    } finally {
      setBusy(false);
    }
    return;
  }

  if (event.target.closest("[data-player-mock-toggle]")) return;
  const row = event.target.closest("tr[data-player-id]");
  if (!row) return;

  try {
    setBusy(true);
    await loadPlayerData(row.dataset.playerId);
  } catch (error) {
    setStatus(error.message, true);
  } finally {
    setBusy(false);
  }
});

matchesContainer.addEventListener("click", async (event) => {
  const target = event.target.closest("[data-match-id]");
  if (!target) return;

  try {
    setBusy(true);
    await loadMatchDetail(target.dataset.matchId);
  } catch (error) {
    setStatus(error.message, true);
  } finally {
    setBusy(false);
  }
});

matchesFooter.addEventListener("click", async (event) => {
  if (!event.target.closest("#load-more-matches")) return;

  try {
    setBusy(true);
    await loadMoreMatches();
  } catch (error) {
    setStatus(error.message, true);
  } finally {
    setBusy(false);
  }
});

matchDetailContainer.addEventListener("change", (event) => {
  if (!event.target.closest("#timeline-player-filter, #timeline-event-filter")) {
    return;
  }
  applyTimelineFilters();
});

refreshButton.addEventListener("click", async () => {
  try {
    setBusy(true);
    setStatus("Atualizando dados locais...");
    await loadPlayers();
  } catch (error) {
    setStatus(error.message, true);
  } finally {
    setBusy(false);
  }
});

viewTabs.forEach((tab) => {
  tab.addEventListener("click", () => {
    setActiveView(tab.dataset.view);
  });
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const data = Object.fromEntries(new FormData(form).entries());

  try {
    setBusy(true);
    setStatus("Sincronizando novos jogos da Riot API...");
    await request("/partidas/sync", {
      method: "POST",
      body: JSON.stringify(data),
    });
    await loadPlayers(data);
    setStatus(`Sincronização concluída para ${data.game_name}#${data.tag_line}.`);
  } catch (error) {
    setStatus(error.message, true);
  } finally {
    setBusy(false);
  }
});

loadPlayers().catch((error) => setStatus(`API indisponível: ${error.message}`, true));
