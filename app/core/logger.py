import sys
from pathlib import Path

from loguru import logger

from app.config import settings


def json_formatter(record: dict) -> str:
    """Format log record as JSON for production environment."""
    import json
    from datetime import datetime

    log_data = {
        "time": datetime.utcnow().isoformat(),
        "level": record["level"].name,
        "message": record["message"],
        "module": record["name"],
        "function": record["function"],
        "line": record["line"],
    }

    # Add extra fields if present
    if record["extra"]:
        log_data.update(record["extra"])

    # Add exception info if present
    if record["exception"]:
        log_data["exception"] = str(record["exception"])

    return json.dumps(log_data, ensure_ascii=False) + "\n"


def color_formatter(record: dict) -> str:
    """Format log record with colors for development environment."""
    level_colors = {
        "TRACE": "<dim>",
        "DEBUG": "<cyan>",
        "INFO": "<green>",
        "SUCCESS": "<bold><green>",
        "WARNING": "<yellow>",
        "ERROR": "<red>",
        "CRITICAL": "<bold><red>",
    }

    level = record["level"].name
    color = level_colors.get(level, "")
    end_color = "</>" if color else ""

    return (
        f"<dim>{{time:YYYY-MM-DD HH:mm:ss}}</dim> | "
        f"{color}{{level: <8}}{end_color} | "
        f"<cyan>{{name}}</cyan>:<cyan>{{function}}</cyan>:<cyan>{{line}}</cyan> | "
        f"{{message}}\n"
    )


def setup_logging() -> None:
    """Setup logging configuration based on environment settings."""
    # Remove default handler
    logger.remove()

    log_level = settings.LOG_LEVEL.upper()
    log_format = settings.LOG_FORMAT.lower()
    log_dir = Path(settings.LOG_DIR)
    retention_days = settings.LOG_RETENTION_DAYS

    # Ensure log directory exists
    log_dir.mkdir(parents=True, exist_ok=True)

    # Console handler
    if log_format == "json":
        # JSON format for production
        logger.add(
            sys.stderr,
            format=json_formatter,
            level=log_level,
            colorize=False,
        )
    else:
        # Color format for development
        logger.add(
            sys.stderr,
            format=(
                "<dim>{time:YYYY-MM-DD HH:mm:ss}</dim> | "
                "<level>{level: <8}</level> | "
                "<cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> | "
                "<level>{message}</level>"
            ),
            level=log_level,
            colorize=True,
        )

    # File handler - organized by date/hour
    file_format = (
        json_formatter
        if log_format == "json"
        else ("{time:YYYY-MM-DD HH:mm:ss} | {level: <8} | {name}:{function}:{line} | {message}")
    )

    logger.add(
        log_dir / "{time:YYYY-MM-DD}" / "app-{time:HH}.log",
        format=file_format,
        level=log_level,
        rotation="1 hour",
        retention=f"{retention_days} days",
        compression="gz",
        encoding="utf-8",
    )

    logger.info(f"Logging initialized | level={log_level} | format={log_format} | dir={log_dir}")


# Export logger instance for use across the application
__all__ = ["logger", "setup_logging"]
