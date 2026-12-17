import logging
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.config import ROOT, Settings
from app.db import connect, init_db
from app.page import router, unhandled
from app.sample import load_sample

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
logger = logging.getLogger(__name__)


def read_health() -> dict[str, str]:
    return {"status": "ok"}


def create_app(settings: Settings | None = None) -> FastAPI:
    configured = settings or Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.settings = configured
        connection = connect(configured.database_path, configured.database_timeout)
        try:
            init_db(connection)
            if load_sample(connection):
                logger.info("загружен образец декабря 2026")
        finally:
            connection.close()
        yield

    app = FastAPI(title="Управленческая аналитика EXPIM", lifespan=lifespan)
    app.include_router(router)
    app.mount("/static", StaticFiles(directory=ROOT / "app" / "static"), name="static")

    app.add_api_route("/health", read_health, methods=["GET"])
    app.add_exception_handler(Exception, unhandled)
    return app


app = create_app()


def main() -> None:
    settings = Settings()
    uvicorn.run(app, host=settings.host, port=settings.port)


if __name__ == "__main__":
    main()
