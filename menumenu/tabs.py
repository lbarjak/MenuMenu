"""Toolkit-independent placement of stable-width workspace tabs."""


def tab_positions(widths: list[int], available: int, wrap: bool, gap: int = 4) -> list[tuple[int, int]]:
    """Return (row, x) in source order without shrinking or rotating tabs."""
    positions = []
    row, x = 0, 0
    for width in widths:
        if wrap and x and x + width > max(1, available):
            row, x = row + 1, 0
        positions.append((row, x))
        x += width + gap
    return positions
