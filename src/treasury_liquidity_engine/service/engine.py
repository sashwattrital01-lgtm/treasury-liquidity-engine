from decimal import Decimal, ROUND_HALF_UP

def to_cents(amount: Decimal) -> int:
    return int((amount * Decimal('100')).quantize(Decimal('1'), rounding=ROUND_HALF_UP))

def cents_to_dollars(cents: int) -> Decimal:
    return (Decimal(cents) / Decimal('100')).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
