import argparse
import os
import sys

from . import __version__


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="deck", description="uConsole Deck – modulares Terminal-Multitool"
    )
    parser.add_argument(
        "--demo", action="store_true", help="simulierte Daten statt echter Hardware"
    )
    parser.add_argument("--update", action="store_true", help="per git pull aktualisieren und beenden")
    parser.add_argument("--detect-radio", action="store_true",
                        help="Funkchip (CC1101/nRF24) am SPI des All-In-One-Boards erkennen")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    args = parser.parse_args()

    if args.detect_radio:
        from .radio_detect import detect, format_result

        print(format_result(detect()))
        return

    if args.update:
        import asyncio

        from .updater import update

        ok, msg = asyncio.run(update())
        print(msg)
        sys.exit(0 if ok else 1)

    from .app import DeckApp

    app = DeckApp(demo=args.demo)
    app.run()
    if app.restart_requested:
        # nach einem Update frisch starten, damit der neue Code geladen wird
        os.execv(sys.executable, [sys.executable, "-m", "deck", *sys.argv[1:]])


if __name__ == "__main__":
    main()
