from __future__ import annotations

import math
import uuid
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
    DEFAULT_EXP_TO_NEXT: int = 5000

    def exp_to_next_level(self, level: int) -> int:
        """回傳從指定等級升到下一級所需的總經驗值。"""
        if level < 1:
            raise ValueError("等級必須大於或等於 1。")
        return self.EARLY_LEVEL_REQUIREMENTS.get(level, self.FIXED_EXP_FROM_LEVEL_4)

    def resolve_exp_to_next(self, level: int, raw_exp_to_next: int | None) -> int:
        """
        Information Expert：解析使用者輸入的剩餘經驗值。
        未輸入時預設以 5,000 計算，若該等級總需求小於 5,000（Lv.1~3）則自動以該等級上限為準。
        """
        required = self.exp_to_next_level(level)
        if raw_exp_to_next is None:
            return min(self.DEFAULT_EXP_TO_NEXT, required)

        if not (1 <= raw_exp_to_next <= required):
            raise ValueError(
                f"Lv.{level} 距離下一等級還需要的經驗值必須介於 1 到 {required:,} 之間。"
            )
        return raw_exp_to_next

    def earned_exp_in_level(self, level: int, exp_to_next: int) -> int:
        """將剩餘經驗值換算為本等級已累積的經驗值。"""
        required = self.exp_to_next_level(level)
        if not (1 <= exp_to_next <= required):
            raise ValueError(
                f"Lv.{level} 距離下一等級還需要的經驗值必須介於 1 到 {required:,} 之間。"
            )
        return required - exp_to_next

    def cumulative_exp_at_level(self, target_level: int) -> int:
        """回傳從 Lv.1 (0點) 累計至 target_level 所需的總經驗值。"""
        if target_level < 1:
            raise ValueError("目標等級必須大於或等於 1。")
        return sum(self.exp_to_next_level(lv) for lv in range(1, target_level))


@dataclass(frozen=True)
class CalculationInput:
    """不可變輸入物件（Value Object），exp_to_next_level 允許為 None 表示使用者留空。"""

    category_name: str
    category_type: RareCategoryType
    current_level: int
    exp_to_next_level: int | None


@dataclass(frozen=True)
class CalculationResult:
    """不可變輸出物件（Value Object），欄位皆已正規化為確定數值。"""

    category_name: str
    category_type: RareCategoryType
    current_level: int
    exp_to_next_level: int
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


@dataclass(frozen=True)
class HistoryRecord:
    """Entity：為計算結果加上唯一識別碼，讓單筆刪除不依賴容易位移的索引值。"""

    record_id: str
    result: CalculationResult

    @classmethod
    def create(cls, result: CalculationResult) -> HistoryRecord:
        return cls(record_id=uuid.uuid4().hex, result=result)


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
        resolved_exp_to_next = self._level_rule.resolve_exp_to_next(
            level=data.current_level,
            raw_exp_to_next=data.exp_to_next_level,
        )
        earned_in_current = self._level_rule.earned_exp_in_level(
            level=data.current_level,
            exp_to_next=resolved_exp_to_next,
        )

        target_level = data.category_type.target_level
        target_total_exp = self._level_rule.cumulative_exp_at_level(target_level)
        current_total_exp = (
            self._level_rule.cumulative_exp_at_level(data.current_level)
            + earned_in_current
        )

        remaining_exp = max(0, target_total_exp - current_total_exp)
        needed_seedlings = math.ceil(
            remaining_exp / self._point_strategy.points_per_seedling
        )

        return CalculationResult(
            category_name=data.category_name.strip(),
            category_type=data.category_type,
            current_level=data.current_level,
            exp_to_next_level=resolved_exp_to_next,
            target_level=target_level,
            current_total_exp=current_total_exp,
            target_total_exp=target_total_exp,
            remaining_exp=remaining_exp,
            needed_seedlings=needed_seedlings,
            strategy_name=self._point_strategy.name,
            strategy_breakdown=self._point_strategy.breakdown_text,
        )


# ==========================================
# 2. Infrastructure Layer（暫存紀錄倉儲）
# ==========================================

class HistoryRepository(ABC):
    """Repository Pattern：抽象化紀錄存取，讓 UI 不直接耦合儲存細節。"""

    @abstractmethod
    def add(self, result: CalculationResult) -> HistoryRecord:
        """新增一筆紀錄並排在最前面。"""

    @abstractmethod
    def list_all(self) -> list[HistoryRecord]:
        """取得目前所有紀錄（最新在前）。"""

    @abstractmethod
    def delete_by_id(self, record_id: str) -> None:
        """依唯一識別碼刪除單筆紀錄。"""

    @abstractmethod
    def clear(self) -> None:
        """清空所有紀錄。"""


class StreamlitSessionHistoryRepository(HistoryRepository):
    """將紀錄存於單次瀏覽器 Session 記憶體中；重新整理網頁即自動清除。"""

    def __init__(self, session_key: str = "calculation_history") -> None:
        self._session_key = session_key

    def _ensure_initialized(self) -> list[HistoryRecord]:
        if self._session_key not in st.session_state:
            st.session_state[self._session_key] = []
        return st.session_state[self._session_key]

    def add(self, result: CalculationResult) -> HistoryRecord:
        records = self._ensure_initialized()
        entry = HistoryRecord.create(result)
        records.insert(0, entry)
        return entry

    def list_all(self) -> list[HistoryRecord]:
        return list(self._ensure_initialized())

    def delete_by_id(self, record_id: str) -> None:
        records = self._ensure_initialized()
        st.session_state[self._session_key] = [
            record for record in records if record.record_id != record_id
        ]

    def clear(self) -> None:
        st.session_state[self._session_key] = []


# ==========================================
# 3. Presentation Layer（Streamlit 介面）
# ==========================================

class PikminCalculatorApp:
    """負責 Streamlit 頁面呈現與互動，透過 DI 接收紀錄倉儲與規則物件。"""

    EXP_INPUT_KEY = "exp_to_next_level_input"

    def __init__(
        self,
        level_rule: RareDecorLevelRule,
        history_repo: HistoryRepository,
        strategies: list[PointAcquisitionStrategy],
    ) -> None:
        self._level_rule = level_rule
        self._history_repo = history_repo
        self._strategies = strategies

    def _reset_exp_input(self) -> None:
        """Observer Callback：當等級變更時自動清空剩餘經驗輸入欄位。"""
        st.session_state[self.EXP_INPUT_KEY] = None

    def _handle_delete_record(self, record_id: str) -> None:
        """Callback：在重繪前刪除指定紀錄，避免點兩次才更新。"""
        self._history_repo.delete_by_id(record_id)

    def _handle_clear_history(self) -> None:
        """Callback：一鍵清空全部紀錄。"""
        self._history_repo.clear()

    def run(self) -> None:
        st.set_page_config(
            page_title="皮克敏稀有飾品計算器",
            page_icon="🌱",
            layout="centered",
        )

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
                on_change=self._reset_exp_input,
            )

        required_for_next = self._level_rule.exp_to_next_level(int(current_level))
        default_when_empty = self._level_rule.resolve_exp_to_next(
            level=int(current_level),
            raw_exp_to_next=None,
        )
        with col2:
            exp_to_next_level = st.number_input(
                f"距離下一等級還需經驗（1 ~ {required_for_next:,}，可留空）",
                min_value=1,
                max_value=required_for_next,
                value=None,
                step=10,
                key=self.EXP_INPUT_KEY,
                placeholder=f"留空預設以 {default_when_empty:,} 計算",
                help=(
                    f"直接填入遊戲中顯示的剩餘經驗值；不填時預設以 5,000 計算"
                    f"（Lv.1~3 會自動以該等級滿額 {default_when_empty:,} 計算）。"
                ),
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
                exp_to_next_level=(
                    None if exp_to_next_level is None else int(exp_to_next_level)
                ),
            )

            try:
                result = calculator.calculate(calc_input)
                self._history_repo.add(result)
            except ValueError as err:
                st.error(str(err))

    def _render_results_section(self) -> None:
        records = self._history_repo.list_all()
        if not records:
            return

        latest = records[0].result
        st.divider()
        st.subheader(f"📊 計算結果：{latest.category_name}")

        if latest.is_completed:
            st.success(
                f"🎉 「{latest.category_name}」已達到目標等級 Lv.{latest.target_level}，可以收齊全部稀有皮克敏！"
            )
        else:
            st.info(
                f"目標：**{latest.category_type.display_name}**｜"
                f"目前進度：**Lv.{latest.current_level}（距離下一級還需 {latest.exp_to_next_level:,} 點）**"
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

        self._render_history_section(records)

    def _render_history_section(self, records: list[HistoryRecord]) -> None:
        st.divider()
        header_col, clear_col = st.columns([4, 1], vertical_alignment="center")
        with header_col:
            st.subheader(f"📝 本次查詢暫存紀錄（共 {len(records)} 筆）")
        with clear_col:
            st.button(
                "清空全部",
                key="clear_all_history_btn",
                on_click=self._handle_clear_history,
                use_container_width=True,
            )

        col_ratios = [1.5, 1.8, 2.2, 1.3, 1.2, 0.8]
        h_cols = st.columns(col_ratios)
        headers = ["類別", "規格", "目前進度", "尚缺點數", "還需盆栽", "操作"]
        for col, text in zip(h_cols, headers):
            col.markdown(f"**{text}**")

        for record in records:
            item = record.result
            row_cols = st.columns(col_ratios, vertical_alignment="center")
            row_cols[0].write(item.category_name)
            row_cols[1].write(item.category_type.display_name)
            row_cols[2].write(f"Lv.{item.current_level}（距下級 {item.exp_to_next_level:,}）")
            row_cols[3].write(f"{item.remaining_exp:,}")
            row_cols[4].write(f"{item.needed_seedlings:,} 盆")
            row_cols[5].button(
                "🗑️",
                key=f"delete_record_{record.record_id}",
                help=f"刪除「{item.category_name}」這筆紀錄",
                on_click=self._handle_delete_record,
                args=(record.record_id,),
            )


def create_app() -> PikminCalculatorApp:
    """Composition Root：集中組裝各層依賴。"""
    return PikminCalculatorApp(
        level_rule=RareDecorLevelRule(),
        history_repo=StreamlitSessionHistoryRepository(),
        strategies=[
            NormalSeedlingCycleStrategy(),
            HugeSeedlingCycleStrategy(),
        ],
    )


if __name__ == "__main__":
    app = create_app()
    app.run()