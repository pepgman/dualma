from engine_spy import run_backtest_spy_enhanced

results = run_backtest_spy_enhanced(
    params={'enable_protection': True, 'risk_per_trade': 0.03},
    start_date='2022-04-01',
    end_date='2022-09-01',
    spy_fast=20,
    spy_slow=100,
)

prev_eq = None
for e in results['daily_equity']:
    eq = e['equity']
    change = eq - prev_eq if prev_eq else 0
    if abs(change) > 200 or eq < 1000:
        print(f"{e['date']} | equity: ${eq:,.2f} | change: ${change:,.2f} | in_spy: {e['in_spy']}")
    prev_eq = eq