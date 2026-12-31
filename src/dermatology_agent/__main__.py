from .config import Settings
from .http_server import serve


def main() -> None:
    settings = Settings.from_env()
    serve(settings)


if __name__ == "__main__":
    main()
