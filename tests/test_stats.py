from evals import stats


def test_wilson_matches_known_values():
    low, high = stats.wilson(7, 10)
    assert abs(low - 0.3968) < 0.001 and abs(high - 0.8922) < 0.001
    low, high = stats.wilson(24, 31)
    assert abs(low - 0.602) < 0.001 and abs(high - 0.886) < 0.001
    assert stats.wilson(0, 20)[0] == 0.0 and 0.15 < stats.wilson(0, 20)[1] < 0.17
    assert stats.wilson(0, 0) == (0.0, 1.0)


def test_mcnemar_exact():
    assert stats.mcnemar_exact(0, 0) == 1.0
    assert abs(stats.mcnemar_exact(1, 6) - 0.125) < 1e-12          # 2 * (1 + 7) / 128
    assert abs(stats.mcnemar_exact(6, 1) - 0.125) < 1e-12
    assert abs(stats.mcnemar_exact(0, 6) - 0.03125) < 1e-12        # 2 / 64
    assert stats.mcnemar_exact(5, 5) == 1.0
