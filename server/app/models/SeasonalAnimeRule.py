# Type Hints を指定できるように
# ref: https://stackoverflow.com/a/33533514/17124142
from __future__ import annotations

from datetime import date
from typing import Literal, cast

from tortoise import fields
from tortoise.fields import Field as TortoiseField
from tortoise.models import Model as TortoiseModel

from app import schemas
from app.models.MirakurunRecordingRule import MirakurunRecordingRule
from app.utils.AnimeSeason import AnimeSeason


class SeasonalAnimeRule(TortoiseModel):
    """
    シーズンアニメ一覧から作成したキーワード自動予約ルールに、作品情報と放送シーズンを紐付ける。
    放送シーズンの終了後にルールを自動でアーカイブし、アーカイブをシーズンのタグごとに分類するために用いる。
    """

    # データベース上のテーブル名
    class Meta(TortoiseModel.Meta):
        table: str = 'seasonal_anime_rules'
        # 同じシーズンの同じ作品から、複数のルールが作られないようにする
        unique_together = (('season_year', 'season', 'bangumi_subject_id'),)

    id = fields.IntField(pk=True)
    # 作成したキーワード自動予約ルール (ルールが削除されたら、この紐付けも合わせて削除する)
    recording_rule: fields.OneToOneRelation[MirakurunRecordingRule] = fields.OneToOneField(
        'models.MirakurunRecordingRule', related_name='seasonal_anime', on_delete=fields.CASCADE)
    recording_rule_id: int
    # Bangumi の条目 ID
    bangumi_subject_id = fields.IntField()
    # 作品名と作品画像の URL
    ## Bangumi に接続できないときやシーズン終了後でも表示できるよう、ルールの作成時点の情報を保存しておく
    title = fields.TextField()
    image_url = cast(TortoiseField[str | None], fields.TextField(null=True))
    # 放送シーズン
    season_year = fields.IntField()
    season = cast(TortoiseField[Literal['Winter', 'Spring', 'Summer', 'Autumn']], fields.CharField(10))
    # 作品の放送開始日 (未定の場合は None)
    ## 録画するチャンネルを自動で決める際に、放送開始前の再放送や特番を最初の放送と誤認しないために用いる
    air_date = cast(TortoiseField[date | None], fields.DateField(null=True))
    # 番組表に最初の放送が載るのを待って、録画するチャンネルを自動で決めるかどうか
    ## チャンネルが決まるか、ユーザーがルールのチャンネルを変更した時点で False になる
    is_channel_selection_pending = fields.BooleanField(default=False)
    # シーズンの終了により自動でアーカイブした日時 (まだ自動アーカイブしていない場合は None)
    ## 自動アーカイブ後にユーザーがルールを有効に戻した場合に、再び自動でアーカイブしてしまわないために用いる
    auto_archived_at = fields.DatetimeField(null=True)
    created_at = fields.DatetimeField(auto_now_add=True)

    def getSeason(self) -> AnimeSeason:
        """
        放送シーズンを取得する。

        Returns:
            AnimeSeason: 放送シーズン
        """

        return AnimeSeason(year=self.season_year, season=self.season)

    def toSchema(self) -> schemas.ReservationConditionSeasonalAnime:
        """
        API レスポンス用のスキーマに変換する。

        Returns:
            schemas.ReservationConditionSeasonalAnime: 作品情報と放送シーズン
        """

        return schemas.ReservationConditionSeasonalAnime(
            bangumi_subject_id = self.bangumi_subject_id,
            title = self.title,
            image_url = self.image_url,
            year = self.season_year,
            season = self.season,
            tag = self.getSeason().tag,
            is_channel_selection_pending = self.is_channel_selection_pending,
        )
