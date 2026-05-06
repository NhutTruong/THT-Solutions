import logging
import os


def _lvl(name: str, default: str) -> int:
    raw = (os.getenv(name, default) or default).strip().upper()
    return getattr(logging, raw, getattr(logging, default.upper(), logging.INFO))


def configure_logging() -> None:
    app_env = (os.getenv("APP_ENV", "prod") or "prod").strip().lower()
    root_level = _lvl("LOG_LEVEL", "INFO")
    logging.basicConfig(
        level=root_level,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )

    # App/business loggers.
    logging.getLogger("reputa_autopilot").setLevel(_lvl("LOG_LEVEL_AUTOPILOT", "INFO"))
    logging.getLogger("page_monitor_scheduler").setLevel(_lvl("LOG_LEVEL_PAGE_MONITOR", "INFO"))
    logging.getLogger("backend.services.llm_service").setLevel(_lvl("LOG_LEVEL", "INFO"))

    # Third-party noisy loggers (default WARNING in production).
    logging.getLogger("httpx").setLevel(_lvl("LOG_LEVEL_HTTPX", "WARNING"))
    logging.getLogger("google_genai").setLevel(_lvl("LOG_LEVEL_GOOGLE_GENAI", "WARNING"))
    logging.getLogger("apscheduler").setLevel(_lvl("LOG_LEVEL_APSCHEDULER", "WARNING"))
    logging.getLogger("apscheduler.executors.default").setLevel(
        _lvl("LOG_LEVEL_APSCHEDULER", "WARNING")
    )

    # Request/access noise should stay quiet in production.
    if app_env in {"prod", "production"}:
        logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
        logging.getLogger("uvicorn.error").setLevel(root_level)
