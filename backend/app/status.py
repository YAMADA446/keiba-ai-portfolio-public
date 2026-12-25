"""画面とDBで使う状態。値はそのまま画面に出す。"""

from enum import StrEnum


class JobStatus(StrEnum):
    WAITING = "待ち"
    RUNNING = "処理中"
    DONE = "完了"
    FAILED = "失敗"
    LIMITED = "枠切れ"


ACTIVE = (JobStatus.WAITING, JobStatus.RUNNING)


class PlanStage(StrEnum):
    COLLECT = "収集"
    SCORE = "採点"
    ODDS = "オッズ"
    DONE = "完了"
    STOPPED = "停止"


MOVING = (PlanStage.COLLECT, PlanStage.SCORE, PlanStage.ODDS)
