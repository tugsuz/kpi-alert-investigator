"""The two pieces of statistics that the results need. Both are short enough to write out."""
from math import comb, sqrt

Z95 = 1.959964


def wilson(right, n, z=Z95):
    """95% Wilson interval for a share, as (low, high). Works for small n and for shares near 0 or 1."""
    if n == 0:
        return (0.0, 1.0)
    p = right / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return (max(0.0, centre - half), min(1.0, centre + half))


def mcnemar_exact(only_first, only_second):
    """Two-sided exact McNemar test for two systems run on the same cases.

    only_first is the number of cases that only the first system got right,
    only_second the number that only the second got right. Cases that both got
    right or both got wrong carry no information about the difference. Under
    the null hypothesis each of the remaining cases is a fair coin.
    """
    n = only_first + only_second
    if n == 0:
        return 1.0
    k = min(only_first, only_second)
    tail = sum(comb(n, i) for i in range(k + 1)) / 2 ** n
    return min(1.0, 2 * tail)
