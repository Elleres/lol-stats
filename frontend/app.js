const API_BASE_URL = "http://127.0.0.1:8000";

const form = document.querySelector("#sync-form");
const statusLine = document.querySelector("#status-line");
const playersContainer = document.querySelector("#players");
const matchesContainer = document.querySelector("#matches");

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
  return response.json();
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
          <th>Atualizado</th>
        </tr>
      </thead>
      <tbody>
        ${players
          .map(
            (player) => `
              <tr data-player-id="${player.id}">
                <td>${player.game_name}#${player.tag_line}</td>
                <td>${player.platform_route.toUpperCase()}</td>
                <td>${player.summoner_level ?? "-"}</td>
                <td>${new Date(player.updated_at).toLocaleString()}</td>
              </tr>
            `,
          )
          .join("")}
      </tbody>
    </table>
  `;

  playersContainer.querySelectorAll("tr[data-player-id]").forEach((row) => {
    row.addEventListener("click", () => loadMatches(row.dataset.playerId));
  });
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
  if (!matches.length) {
    matchesContainer.innerHTML = '<div class="empty">Nenhuma partida armazenada.</div>';
    return;
  }

  matchesContainer.innerHTML = `
    <table>
      <thead>
        <tr>
          <th>Partida</th>
          <th>Campeão</th>
          <th>K/D/A</th>
          <th>Resultado</th>
          <th>Modo</th>
        </tr>
      </thead>
      <tbody>
        ${matches
          .map(
            (match) => `
              <tr>
                <td>${match.match_id}</td>
                <td>${match.champion_name ?? "-"}</td>
                <td>${match.kills ?? 0}/${match.deaths ?? 0}/${match.assists ?? 0}</td>
                <td>${match.win ? "Vitória" : "Derrota"}</td>
                <td>${match.game_mode ?? "-"}</td>
              </tr>
            `,
          )
          .join("")}
      </tbody>
    </table>
  `;
}

/**
 * Loads tracked players from the backend and renders the first player's matches.
 *
 * Parameters:
 * ----------
 * None
 *
 * Returns:
 * -------
 * Promise<void>
 *   Resolves after players and initial matches are rendered.
 */
async function loadPlayers() {
  const players = await request("/jogadores");
  renderPlayers(players);
  if (players.length) {
    await loadMatches(players[0].id);
  } else {
    renderMatches([]);
  }
}

/**
 * Loads stored matches for one tracked player.
 *
 * Parameters:
 * ----------
 * playerId : string | number
 *   Local database ID of the tracked player.
 *
 * Returns:
 * -------
 * Promise<void>
 *   Resolves after the matches table is rendered.
 */
async function loadMatches(playerId) {
  const matches = await request(`/partidas/jogador/${playerId}`);
  renderMatches(matches);
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const data = Object.fromEntries(new FormData(form).entries());
  data.count = Number(data.count);

  try {
    setStatus("Sincronizando dados da Riot API...");
    await request("/partidas/sync", {
      method: "POST",
      body: JSON.stringify(data),
    });
    await loadPlayers();
    setStatus(`Sincronização concluída para ${data.game_name}#${data.tag_line}.`);
  } catch (error) {
    setStatus(error.message, true);
  }
});

loadPlayers()
  .then(() => setStatus("API conectada."))
  .catch((error) => setStatus(`API indisponível: ${error.message}`, true));
