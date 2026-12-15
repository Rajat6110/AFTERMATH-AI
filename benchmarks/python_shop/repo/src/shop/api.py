from typing import TYPE_CHECKING

from shop import User, charge
from shop.services import billing

if TYPE_CHECKING:
    from shop.models import Order

try:
    import ujson as json
except ImportError:
    import json


class Handler:
    def handle(self) -> str:
        user = User()
        result = billing.charge(self.load())
        return json.dumps({"user": user.full_name(), "result": result, "via": charge})

    def load(self) -> "Order":
        from shop.models import Order

        return Order()
