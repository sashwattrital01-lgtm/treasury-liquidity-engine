from treasury_liquidity_engine.engine import project_cash_cents

def test_project_cash_cents() -> None:
    assert project_cash_cents(100000, [25000, 15000], [10000, 30000]) == [115000, 100000]
