import logging


def info(message: str) -> None:
    logging.getLogger("shop").info(message)
