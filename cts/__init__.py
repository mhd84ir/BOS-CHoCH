"""``cts`` — crypto trading system (plan section D.1).

Research (backtest), paper and, later, live trading share one pipeline:
data → features → strategies → portfolio → risk → OMS → execution. Only the
data feed and the execution adapter differ between modes. Everything the
modules exchange is one of the frozen contracts in :mod:`cts.core.types`.
"""
