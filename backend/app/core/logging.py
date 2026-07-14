"""统一日志配置。"""
import sys
from loguru import logger

from app.core.config import settings


def configure_logging():
    """移除默认 sink 并添加标准错误输出，统一格式。"""
    logger.remove()
    logger.add(
        sys.stderr,
        level="DEBUG" if settings.DEBUG else "INFO",
        format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> | "
               "<level>{level: <8}</level> | "
               "<cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> - "
               "<level>{message}</level>",
    )
    return logger


# 全局 logger 实例
LOGGER = configure_logging()
