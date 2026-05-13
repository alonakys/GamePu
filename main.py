
from config import HIGHSCORES_FILE
from game import GoldenBackpackGame
from repository import JsonHighscoreRepository


def main() -> None:
    storage = JsonHighscoreRepository(HIGHSCORES_FILE)
    GoldenBackpackGame(storage).run()


if __name__ == "__main__":
    main()
