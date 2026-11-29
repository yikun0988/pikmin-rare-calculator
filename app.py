from __future__ import annotations

import math
from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum

import streamlit as st


# ==========================================
# 1. Domain Layer（遊戲規則與資料模型）
# ==========================================

class RareCategoryType(Enum):
    """稀有飾品類別規格，目標滿級一律為 種類數 + 1。"""

    SEVEN_COLORS = ("7色類別（目標 Lv.8）", 7)
    EIGHT_COLORS = ("8色類別（目標 Lv.9）", 8)
    FIFTEEN_TYPES = ("15種類別（目標 Lv.16）", 15)
    SIXTEEN_TYPES = ("16種類別（目標 Lv.17）", 16)

    def __init__(self, display_name: str, decor_count: int) -> None:
        self.display_name = display_name
        self.decor_count = decor_count

    @property
    def target_level(self) -> int:
        return self.decor_count + 1


class PointAcquisitionStrategy(ABC):
    """Strategy Pattern：定義單一盆栽完整處理流程可獲得的點數規則。"""

    @property
    @abstractmethod
    def name(self) -> str:
        """策略名稱（供介面顯示）。"""

    @property
    @abstractmethod
    def points_per_seedling(self) -> int:
        """單一盆栽可貢獻的總點數。"""

    @property
    @abstractmethod
    def breakdown_text(self) -> str:
        """點數構成說明。"""


class NormalSeedlingCycleStrategy(PointAcquisitionStrategy):
    """一般盆栽：拔苗(30) + 4心拿飾品(200) + 放生飾品皮克敏(20) = 250 點。"""

    @property
    def name(self) -> str:
        return "一般盆栽完整循環（250 點 / 盆）"

    @property
    def points_per_seedling(self) -> int:
        return 30 + 200 + 20

    @property
    def breakdown_text(self) -> str:
        return "拔出花苗 +30、取得飾品 +200、放生飾品皮克敏 +20"


class HugeSeedlingCycleStrategy(PointAcquisitionStrategy):
    """萬步大花苗：拔出直接拿飾品(200) + 放生飾品皮克敏(20) = 220 點。"""

    @property
    def name(self) -> str:
        return "萬步大花苗循環（220 點 / 盆）"

    @property
    def points_per_seedling(self) -> int:
        return 200 + 20

    @property
    def breakdown_text(self) -> str:
        return "拔出大花苗 +200（無額外拔苗點數）、放生飾品皮克敏 +20"


class RareDecorLevelRule:
    """封裝稀有飾品等級經驗值曲線，作為唯一真相來源（Single Source of Truth）。"""

    EARLY_LEVEL_REQUIREMENTS: dict[int, int] = {
        1: 800,
        2: 1200,
        3: 3000,
    }
    FIXED_EXP_FROM_LEVEL_4: int = 5000

    def exp_to_next_level(self, level: int) -> int:
        """回傳從指定等級升到下一級所需的經驗值。"""
        if level < 1:
            raise ValueError("等級必須大於或等於 1。")
        return self.EARLY_LEVEL_REQUIREMENTS.get(level, self.FIXED_EXP_FROM_LEVEL_4)

    def cumulative_exp_at_level(self, target_level: int) -> int:
        """回傳從 Lv.1 (0點) 累計至 target_level 所需的總經驗值。"""
        if target_level < 1:
            raise ValueError("目標等級必須大於或等於 1。")
        return sum(self.exp_to_next_level(lv) for lv in range(1, target_level))


@dataclass(frozen=True)
class CalculationInput:
    """不可變輸入物件（Value Object）。"""

    category_name: str
    category_type: RareCategoryType
    current_level: int
    current_exp: int


@dataclass(frozen=True)
class CalculationResult:
    """不可變輸出物件（Value Object）。"""

    category_name: str
    category_type: RareCategoryType
    current_level: int
    current_exp: int
    target_level: int
    current_total_exp: int
    target_total_exp: int
    remaining_exp: int
    needed_seedlings: int
    strategy_name: str
    strategy_breakdown: str

    @property
    def is_completed(self) -> bool:
        return self.remaining_exp == 0

    @property
    def progress_ratio(self) -> float:
        if self.target_total_exp == 0:
            return 1.0
        return min(1.0, self.current_total_exp / self.target_total_exp)


class RareDecorCalculator:
    """核心計算服務，透過依賴注入接收等級規則與點數策略。"""

    def __init__(
        self,
        level_rule: RareDecorLevelRule,
        point_strategy: PointAcquisitionStrategy,
    ) -> None:
        self._level_rule = level_rule
        self._point_strategy = point_strategy

    def calculate(self, data: CalculationInput) -> CalculationResult:
        max_exp_for_level = self._level_rule.exp_to_next_level(data.current_level)
        if not (0 <= data.current_exp < max_exp_for_level):
            raise ValueError(
                f"Lv.{data.current_level} 的目前經驗值必須介於 0 到 {max_exp_for_level - 1} 之間。"
            )

        target_level = data.category_type.target_level
        target_total_exp = self._level_rule.cumulative_exp_at_level(target_level)
        current_total_exp = (
            self._level_rule.cumulative_exp_at_level(data.current_level)
            + data.current_exp
        )

        remaining_exp = max(0, target_total_exp - current_total_exp)
        needed_seedlings = math.ceil(
            remaining_exp / self._point_strategy.points_per_seedling
        )

        return CalculationResult(
            category_name=data.category_name.strip(),
            category_type=data.category_type,
            current_level=data.current_level,
            current_exp=data.current_exp,
            target_level=target_level,
            current_total_exp=current_total_exp,
            target_total_exp=target_total_exp,
            remaining_exp=remaining_exp,
            needed_seedlings=needed_seedlings,
            strategy_name=self._point_strategy.name,
            strategy_breakdown=self._point_strategy.breakdown_text,
        )


# ==========================================
# 2. Presentation Layer（Streamlit 介面）
# ==========================================

class PikminCalculatorApp:
    """負責 Streamlit 頁面呈現與互動，資料僅存在於單次瀏覽器 Session。"""

    HISTORY_KEY = "calculation_history"

    def __init__(self) -> None:
        self._level_rule = RareDecorLevelRule()
        self._strategies: list[PointAcquisitionStrategy] = [
            NormalSeedlingCycleStrategy(),
            HugeSeedlingCycleStrategy(),
        ]

    def run(self) -> None:
        st.set_page_config(
            page_title="皮克敏稀有飾品計算器",
            page_icon="🌱",
            layout="centered",
        )

        # 僅儲存在記憶體 Session 中；重新整理網頁即自動銷毀清空
        if self.HISTORY_KEY not in st.session_state:
            st.session_state[self.HISTORY_KEY] = []

        st.title("🌱 皮克敏稀有飾品等級計算器")
        st.caption("資料僅保留於本次瀏覽器連線，重新整理頁面後所有紀錄將自動清除。")

        self._render_input_section()
        self._render_results_section()

    def _render_input_section(self) -> None:
        st.subheader("輸入目前進度")

        category_name = st.text_input(
            "飾品類別名稱",
            placeholder="例如：餐廳、水邊、美容院、烘焙店、超市",
        )

        category_type = st.selectbox(
            "選擇該類別的稀有皮克敏總數",
            options=list(RareCategoryType),
            format_func=lambda item: item.display_name,
        )

        col1, col2 = st.columns(2)
        with col1:
            current_level = st.number_input(
                "目前稀有等級（Lv.）",
                min_value=1,
                max_value=50,
                value=1,
                step=1,
            )

        max_allowed_exp = self._level_rule.exp_to_next_level(int(current_level)) - 1
        with col2:
            current_exp = st.number_input(
                f"目前等級經驗值（上限 {max_allowed_exp:,}）",
                min_value=0,
                max_value=max_allowed_exp,
                value=0,
                step=10,
                help=f"Lv.{int(current_level)} 升到下一級需要 {max_allowed_exp + 1:,} 點。",
            )

        selected_strategy = st.radio(
            "計算方式（單盆循環點數）",
            options=self._strategies,
            format_func=lambda strategy: strategy.name,
            horizontal=True,
        )

        if st.button("計算還需要幾個盆栽", type="primary", use_container_width=True):
            if not category_name.strip():
                st.warning("請先輸入要計算的飾品類別名稱。")
                return

            calculator = RareDecorCalculator(
                level_rule=self._level_rule,
                point_strategy=selected_strategy,
            )
            calc_input = CalculationInput(
                category_name=category_name,
                category_type=category_type,
                current_level=int(current_level),
                current_exp=int(current_exp),
            )

            try:
                result = calculator.calculate(calc_input)
                # 將最新計算結果放在最前面
                st.session_state[self.HISTORY_KEY].insert(0, result)
            except ValueError as err:
                st.error(str(err))

    def _render_results_section(self) -> None:
        history: list[CalculationResult] = st.session_state[self.HISTORY_KEY]
        if not history:
            return

        latest = history[0]
        st.divider()
        st.subheader(f"📊 計算結果：{latest.category_name}")

        if latest.is_completed:
            st.success(
                f"🎉 「{latest.category_name}」已達到目標等級 Lv.{latest.target_level}，可以收齊全部稀有皮克敏！"
            )
        else:
            st.info(
                f"目標：**{latest.category_type.display_name}**｜"
                f"目前進度：**Lv.{latest.current_level}（{latest.current_exp:,} 點）**"
            )

        m1, m2, m3 = st.columns(3)
        m1.metric("還需盆栽數", f"{latest.needed_seedlings:,} 盆")
        m2.metric("尚缺經驗值", f"{latest.remaining_exp:,} 點")
        m3.metric("總進度", f"{latest.progress_ratio * 100:.1f}%")

        st.progress(latest.progress_ratio)
        st.caption(
            f"累計進度：{latest.current_total_exp:,} / {latest.target_total_exp:,} 點｜"
            f"基準：{latest.strategy_breakdown}"
        )

        if len(history) > 1:
            st.divider()
            st.subheader("📝 本次查詢暫存紀錄")
            table_rows = [
                {
                    "類別": item.category_name,
                    "規格": item.category_type.display_name,
                    "目前進度": f"Lv.{item.current_level} ({item.current_exp:,})",
                    "尚缺點數": f"{item.remaining_exp:,}",
                    "還需盆栽": f"{item.needed_seedlings:,} 盆",
                }
                for item in history
            ]
            st.table(table_rows)


if __name__ == "__main__":
    app = PikminCalculatorApp()
    app.run()