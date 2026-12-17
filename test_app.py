import pytest

from app import (
    CalculationInput,
    NormalSeedlingCycleStrategy,
    RareCategoryType,
    RareDecorCalculator,
    RareDecorLevelRule,
)


@pytest.fixture
def calculator() -> RareDecorCalculator:
    return RareDecorCalculator(
        level_rule=RareDecorLevelRule(),
        point_strategy=NormalSeedlingCycleStrategy(),
    )


def test_empty_exp_defaults_to_level_cap_for_early_levels(calculator: RareDecorCalculator) -> None:
    # Lv.1 留空 -> 自動以 800 計算，7 色目標 Lv.8 總計 25,000 點 -> 100 盆
    result = calculator.calculate(
        CalculationInput(
            category_name="餐廳",
            category_type=RareCategoryType.SEVEN_COLORS,
            current_level=1,
            exp_to_next_level=None,
        )
    )
    assert result.exp_to_next_level == 800
    assert result.remaining_exp == 25_000
    assert result.needed_seedlings == 100


def test_empty_exp_defaults_to_5000_from_level_4(calculator: RareDecorCalculator) -> None:
    # Lv.4 留空 -> 以 5,000 計算，已累積 5,000 點，8 色目標 Lv.9 需 30,000 -> 差 25,000 (100 盆)
    result = calculator.calculate(
        CalculationInput(
            category_name="水邊",
            category_type=RareCategoryType.EIGHT_COLORS,
            current_level=4,
            exp_to_next_level=None,
        )
    )
    assert result.exp_to_next_level == 5_000
    assert result.remaining_exp == 25_000
    assert result.needed_seedlings == 100


def test_seedling_count_rounds_up(calculator: RareDecorCalculator) -> None:
    # Lv.7 距下級 1,200 點，7 色目標 Lv.8 尚缺 1,200 點 -> ceil(1200 / 250) = 5 盆
    result = calculator.calculate(
        CalculationInput(
            category_name="美容院",
            category_type=RareCategoryType.SEVEN_COLORS,
            current_level=7,
            exp_to_next_level=1_200,
        )
    )
    assert result.remaining_exp == 1_200
    assert result.needed_seedlings == 5


def test_completed_level_returns_zero(calculator: RareDecorCalculator) -> None:
    result = calculator.calculate(
        CalculationInput(
            category_name="公園",
            category_type=RareCategoryType.SIXTEEN_TYPES,
            current_level=17,
            exp_to_next_level=5_000,
        )
    )
    assert result.is_completed is True
    assert result.remaining_exp == 0
    assert result.needed_seedlings == 0


def test_invalid_exp_raises_value_error(calculator: RareDecorCalculator) -> None:
    with pytest.raises(ValueError):
        calculator.calculate(
            CalculationInput(
                category_name="餐廳",
                category_type=RareCategoryType.SEVEN_COLORS,
                current_level=1,
                exp_to_next_level=801,
            )
        )
