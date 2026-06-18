"""Pivot detection equivalent to Pine Script ta.pivothigh / ta.pivotlow."""

from __future__ import annotations


def pivot_high(highs: list[float], bar_index: int, left_bars: int, right_bars: int) -> float | None:
    """Return pivot high price confirmed at bar_index, or None."""
    pivot_bar = bar_index - right_bars
    if pivot_bar < left_bars or pivot_bar < 0 or bar_index >= len(highs):
        return None
    pivot_val = highs[pivot_bar]
    for j in range(pivot_bar - left_bars, pivot_bar + right_bars + 1):
        if j == pivot_bar:
            continue
        if j < 0 or j >= len(highs):
            return None
        if highs[j] >= pivot_val:
            return None
    return pivot_val


def pivot_low(lows: list[float], bar_index: int, left_bars: int, right_bars: int) -> float | None:
    """Return pivot low price confirmed at bar_index, or None."""
    pivot_bar = bar_index - right_bars
    if pivot_bar < left_bars or pivot_bar < 0 or bar_index >= len(lows):
        return None
    pivot_val = lows[pivot_bar]
    for j in range(pivot_bar - left_bars, pivot_bar + right_bars + 1):
        if j == pivot_bar:
            continue
        if j < 0 or j >= len(lows):
            return None
        if lows[j] <= pivot_val:
            return None
    return pivot_val
