import shop.utils.log
from shop.utils import money as m

from ..models import Order


def charge(order: Order) -> str:
    amount = m.fmt(order.total())
    shop.utils.log.info(f"charged {amount}")
    _audit(order)
    return amount


def _audit(order: Order) -> None:
    pass
