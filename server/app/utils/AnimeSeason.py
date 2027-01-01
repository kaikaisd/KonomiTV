from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import ClassVar, Literal

from app.constants import JST


@dataclass(frozen=True)
class AnimeSeason:
    """
    3 か月ごとに区切ったアニメの放送シーズン (クール) を表す。
    """

    # 各シーズンの最初の月
    START_MONTHS: ClassVar[dict[str, int]] = {'Winter': 1, 'Spring': 4, 'Summer': 7, 'Autumn': 10}
    # 各シーズンの日本語での呼び方
    DISPLAY_NAMES: ClassVar[dict[str, str]] = {'Winter': '冬', 'Spring': '春', 'Summer': '夏', 'Autumn': '秋'}
    # 改編期に前倒しで始まる作品を、次のシーズンの作品として扱う日数
    ## 例: 3/28 に放送を開始した作品は、一般に冬アニメではなく春アニメとして扱われる
    EARLY_START_DAYS: ClassVar[int] = 7

    # 放送年
    year: int
    # 放送シーズン
    season: Literal['Winter', 'Spring', 'Summer', 'Autumn']

    @property
    def tag(self) -> str:
        """ アーカイブの分類に使うタグ (例: 2027年冬アニメ) """
        return f'{self.year}年{self.DISPLAY_NAMES[self.season]}アニメ'

    @property
    def start_date(self) -> date:
        """ シーズンの初日 """
        return date(self.year, self.START_MONTHS[self.season], 1)

    @property
    def end_date(self) -> date:
        """ シーズンの最終日 """
        # 3 か月後の月の初日の前日を求める (秋シーズンは翌年にまたがる)
        end_month = self.START_MONTHS[self.season] + 3
        next_start = date(self.year + 1, 1, 1) if end_month > 12 else date(self.year, end_month, 1)
        return next_start - timedelta(days=1)

    def isEnded(self, today: date | None = None) -> bool:
        """
        シーズンが終了しているかどうかを判定する。

        Args:
            today (date | None): 基準日。省略時は日本時間での今日。

        Returns:
            bool: 基準日がシーズンの最終日を過ぎていれば True
        """

        return (today or datetime.now(JST).date()) > self.end_date
