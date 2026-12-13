import unittest

import pytest

from cart.pricing import (
    InvalidQuantityError,
    UnknownCouponError,
    apply_coupon,
    line_total,
    shipping_fee,
)


def test_line_total_multiplies_price_by_quantity():
    assert line_total(2.5, 4) == 10.0


@pytest.mark.parametrize("quantity", [0, -1])
def test_line_total_rejects_non_positive_quantity(quantity):
    with pytest.raises(InvalidQuantityError, match="must be positive"):
        line_total(1.0, quantity)


@pytest.mark.parametrize(
    ("code", "expected"),
    [("SAVE10", 90.0), pytest.param("half", 50.0, id="lowercase-code"), (None, 100.0)],
)
def test_apply_coupon(code, expected):
    """Coupons reduce the total; codes are case-insensitive."""
    assert apply_coupon(100.0, code) == expected


def test_unknown_coupon_is_rejected():
    with pytest.raises(UnknownCouponError):
        apply_coupon(100.0, "BOGUS")


class TestShipping:
    def test_free_shipping_from_fifty(self):
        assert shipping_fee(50) == 0.0

    def test_fee_below_fifty(self, basket):
        total = sum(price * qty for _, price, qty in basket)
        assert shipping_fee(total) == pytest.approx(4.99)

    @pytest.mark.skip(reason="pending currency support")
    def test_currency_conversion(self):
        assert False


class PricingUnitTest(unittest.TestCase):
    def setUp(self):
        self.price = 3.0

    def test_single_item(self):
        self.assertEqual(line_total(self.price, 1), 3.0)
        self.assertNotIn("x", "abc")

    def test_zero_raises(self):
        self.assertRaises(InvalidQuantityError, line_total, self.price, 0)


def test_smoke_runs_without_assertion():
    line_total(1.0, 1)
