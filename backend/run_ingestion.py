"""Command-line ingestion script for Riot API data collection."""

import argparse

from app.database import SessionLocal, init_db
from app.services.partida_service import sincronizar_partidas_jogador


def parse_args() -> argparse.Namespace:
    """
    Parses command-line arguments for the ingestion routine.

    Parameters:
    ----------
    None

    Returns:
    -------
    argparse.Namespace
        Parsed game name, tag line, platform route, and match count.
    """
    parser = argparse.ArgumentParser(description="Collect recent Riot matches for a Riot ID.")
    parser.add_argument("--game-name", required=True, help="Riot ID game name, for example Faker.")
    parser.add_argument("--tag-line", required=True, help="Riot ID tag line, for example KR1.")
    parser.add_argument("--platform-route", default="br1", help="Riot platform route, for example br1.")
    parser.add_argument("--count", type=int, default=10, help="Number of recent matches to ingest.")
    parser.add_argument(
        "--skip-timeline",
        action="store_true",
        help="Skip Match-V5 timeline collection to reduce API calls.",
    )
    return parser.parse_args()


def main() -> None:
    """
    Runs the Riot match ingestion workflow from the command line.

    Parameters:
    ----------
    None

    Returns:
    -------
    None
        The function writes refreshed player and match records to the database.
    """
    args = parse_args()
    init_db()
    with SessionLocal() as db:
        partidas = sincronizar_partidas_jogador(
            db,
            args.game_name,
            args.tag_line,
            args.platform_route,
            args.count,
            not args.skip_timeline,
        )
        print(f"Ingested {len(partidas)} match records for {args.game_name}#{args.tag_line}.")


if __name__ == "__main__":
    main()
