from shop.models import Order
from shop.services.billing import charge


def test_charge():
    assert charge(Order(lines=(1, 2))) == "3.00"
