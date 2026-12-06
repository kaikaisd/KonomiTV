# Type Hints を指定できるように
# ref: https://stackoverflow.com/a/33533514/17124142
from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Literal, cast

from tortoise import fields
from tortoise.fields import Field as TortoiseField
from tortoise.models import Model as TortoiseModel


if TYPE_CHECKING:
    from app.models.RecordedVideo import RecordedVideo


class RecordingBackup(TortoiseModel):
    """
    録画ファイルを 1 つのバックアップ先へアップロードした状況を、録画ファイルとバックアップ先の組ごとに保持する。
    """

    # データベース上のテーブル名
    class Meta(TortoiseModel.Meta):
        table: str = 'recording_backups'
        # 同じ内容の録画ファイルを同じバックアップ先へ二重にアップロードしないよう、ファイルハッシュで一意にする
        unique_together = (('target_name', 'file_hash'),)

    id = fields.IntField(pk=True)
    # バックアップ先の名前 (config.yaml の backup.targets[].name)
    target_name = fields.CharField(255, db_index=True)
    # バックアップ元の録画ファイル
    ## 録画ファイルがローカルから削除されても、バックアップ先にファイルが残っていることを記録し続けるため SET NULL にする
    recorded_video: fields.ForeignKeyNullableRelation[RecordedVideo] = \
        fields.ForeignKeyField('models.RecordedVideo', related_name=None, null=True, on_delete=fields.SET_NULL)
    recorded_video_id: int | None
    # アップロード時点の録画ファイルのパス・ハッシュ・サイズ
    file_path = fields.TextField()
    file_hash = fields.CharField(255)
    file_size = fields.BigIntField()
    # バックアップ先でのファイルのパス (WebDAV の URL パス、または S3 のオブジェクトキー)
    remote_path = fields.TextField()
    # アップロードの状態
    status = cast(TortoiseField[Literal['Uploading', 'Completed', 'Failed']], fields.CharField(255, db_index=True))
    # アップロードを試みた回数と、最後に失敗した理由
    attempt_count = fields.IntField(default=0)
    error_message = cast(TortoiseField[str | None], fields.TextField(null=True))
    # 失敗した場合に次に再試行してよい日時
    next_retry_at = cast(TortoiseField[datetime | None], fields.DatetimeField(null=True))
    # アップロードが完了した日時
    uploaded_at = cast(TortoiseField[datetime | None], fields.DatetimeField(null=True))
    created_at = fields.DatetimeField(auto_now_add=True)
    updated_at = fields.DatetimeField(auto_now=True)
