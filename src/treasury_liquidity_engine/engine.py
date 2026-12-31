from decimal import Decimal

def project_cash_cents(
    opening_cents: int,
    inflows_cents: list[int],
    outflows_cents: list[int],
) -> list[int]:
    if len(inflows_cents) != len(outflows_cents):
        raise ValueError("inflows_cents and outflows_cents must have equal length")
    balance = Decimal(opening_cents)
    path: list[int] = []
    for inflow, outflow in zip(inflows_cents, outflows_cents):
        balance = balance + Decimal(inflow) - Decimal(outflow)
        path.append(int(balance.quantize(Decimal("1"))))
    return path
