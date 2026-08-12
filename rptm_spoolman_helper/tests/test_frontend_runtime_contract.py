from pathlib import Path


APP_DIR = Path(__file__).resolve().parents[1] / "app"


def test_filter_markup_contains_the_reset_control_expected_by_javascript() -> None:
    script = (APP_DIR / "static" / "js" / "app.js").read_text(encoding="utf-8")

    assert "data-reset-filter" in script
    assert 'const resetButton = panel.querySelector("[data-reset-filter]")' in script
    assert "if (resetButton)" in script


def test_filter_sort_values_match_sort_comparator_keys() -> None:
    script = (APP_DIR / "static" / "js" / "app.js").read_text(encoding="utf-8")

    for value in (
        "id-desc",
        "id-asc",
        "fill-asc",
        "fill-desc",
        "weight-asc",
        "weight-desc",
        "name-asc",
        "name-desc",
        "vendor-asc",
        "vendor-desc",
    ):
        assert f'value="{value}"' in script
        assert f'"{value}":' in script
