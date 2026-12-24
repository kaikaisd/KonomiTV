# Type Hints を指定できるように
# ref: https://stackoverflow.com/a/33533514/17124142
from __future__ import annotations

from typing import Literal, cast

from tortoise import fields
from tortoise.fields import Field as TortoiseField
from tortoise.models import Model as TortoiseModel


class ReservationConditionArchive(TortoiseModel):
    """
    無効化したキーワード自動予約条件 (録画ルール) をアーカイブしたことを、録画バックエンドとルール ID の組ごとに保持する。
    EDCB のキーワード自動予約条件には KonomiTV 独自の情報を保存できないため、両バックエンド共通で KonomiTV 側の DB に保持する。
    アーカイブはルール一覧の表示を整理するための状態であり、ルールの検索条件・録画設定そのものは変更しない。
    """

    # データベース上のテーブル名
    class Meta(TortoiseModel.Meta):
        table: str = 'reservation_condition_archives'
        unique_together = (('backend', 'reservation_condition_id'),)

    id = fields.IntField(pk=True)
    # アーカイブしたルールを管理している録画バックエンド
    ## バックエンドを切り替えた際に、別のバックエンドの同じ ID のルールがアーカイブ扱いにならないよう区別する
    backend = cast(TortoiseField[Literal['EDCB', 'Mirakurun']], fields.CharField(20))
    # アーカイブしたキーワード自動予約条件の ID (EDCB の data_id または MirakurunRecordingRule の id)
    reservation_condition_id = fields.IntField()
    # アーカイブした日時
    archived_at = fields.DatetimeField(auto_now_add=True)
