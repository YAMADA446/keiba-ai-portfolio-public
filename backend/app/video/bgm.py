"""動画の BGM（ADR 0013）。曲は利用者が規約を確かめて入手し、素材/BGM/ に置く（Gitに入れない）。

置き方：normal（ふだん）・win（的中・黒字）・lose（外れ・赤字）の3つ。拡張子は mp3・m4a・wav・ogg。
どの場面でどれを流すかは、結果からプログラムが決める（cards.Card.bgm）。曲がない種類は無音にする。
実在の曲の写し（JRA のファンファーレなど）は使わない。
"""

from dataclasses import dataclass
from pathlib import Path

KINDS = ("normal", "win", "lose")
EXTENSIONS = (".mp3", ".m4a", ".wav", ".ogg")
FOLDER = "BGM"
CREDIT_FILE = "credit.txt"
FADE = 1.0  # 曲の切り替えで、小さくしてから次へ（秒）
MAX_CREDITS, MAX_CREDIT_CHARS = 10, 200  # 説明欄に載せる表記の上限


@dataclass(frozen=True)
class Run:
    kind: str
    start: float
    length: float


def _file(folder: Path, kind: str) -> Path | None:
    for ext in EXTENSIONS:
        path = folder / f"{kind}{ext}"
        # リンクは読まない（素材のフォルダの外を指せるため）
        if path.is_file() and not path.is_symlink():
            return path
    return None


def find(asset_dir: Path, uploads: Path | None = None) -> dict[str, Path]:
    """使う曲。種類 → ファイル。画面から取り込んだ曲（uploads）を、フォルダに置いた曲より先に使う。"""
    folders = [x / FOLDER for x in (uploads, asset_dir) if x]
    return {kind: path for kind in KINDS if (path := next(filter(None, (_file(x, kind) for x in folders)), None))}


def _credit_lines(folder: Path) -> list[str]:
    path = folder / CREDIT_FILE
    if not path.is_file():
        return []
    lines = [line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    return [line[:MAX_CREDIT_CHARS] for line in lines[:MAX_CREDITS]]


def credits(asset_dir: Path, uploads: Path | None = None) -> list[str]:
    """説明欄に載せる、曲の作者の表記（credit.txt の空でない行）。"""
    placed = _credit_lines(asset_dir / FOLDER)
    if uploads is None:
        return placed
    used = {path.parent for path in find(asset_dir, uploads).values()}
    mine = _credit_lines(uploads / FOLDER) if uploads / FOLDER in used else []
    if used and asset_dir / FOLDER not in used:  # 置いた曲を1つも使っていない
        placed = []
    return list(dict.fromkeys([*mine, *placed]))[:MAX_CREDITS]


def runs(scenes: list[tuple[str, float]]) -> list[Run]:
    """場面ごとの（BGM の種類, 長さ）を、同じ種類が続くところでまとめる。"""
    out: list[Run] = []
    t = 0.0
    for kind, length in scenes:
        if out and out[-1].kind == kind:
            out[-1] = Run(kind, out[-1].start, out[-1].length + length)
        else:
            out.append(Run(kind, t, length))
        t += length
    return out


def piece_command(source: Path | None, length: float, out: Path) -> list[str]:
    """1つの区間の BGM（48kHz・ステレオの WAV）。曲は繰り返し、始めと終わりを小さくする。曲がなければ無音。"""
    fade_out = max(0.0, length - FADE)
    head = ["ffmpeg", "-y", "-loglevel", "error"]
    if source is None:
        src = ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
        filters = []
    else:
        # 曲のふりをした再生リストから、ほかのファイルや通信を読ませない
        src = ["-protocol_whitelist", "file", "-stream_loop", "-1", "-i", str(source)]
        filters = ["-af", f"afade=t=in:d={FADE / 2:.2f},afade=t=out:st={fade_out:.2f}:d={FADE:.2f}"]
    return [*head, *src, *filters, "-t", f"{length:.2f}", "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(out)]


def check_command(source: Path, demuxer: str) -> list[str]:
    """取り込んだ曲を読めるか確かめる。始めの5秒だけ読み、何も書かない。"""
    return [
        "ffmpeg", "-loglevel", "error", "-nostdin", "-xerror",
        "-protocol_whitelist", "file", "-f", demuxer, "-i", str(source),
        "-map", "0:a:0", "-t", "5", "-f", "null", "-",
    ]  # fmt: skip


def _mix(volume: int) -> str:
    """声（0番）に BGM（1番）を重ねる。volume は声に対する BGM の大きさ（%）。"""
    return f"[1:a]volume={volume / 100}[b];[0:a][b]amix=inputs=2:duration=first:normalize=0[a]"


def sample_command(voice: Path, music: Path, out: Path, volume: int) -> list[str]:
    """見本の声（WAV）に、動画と同じ大きさで BGM を重ねる。"""
    return [
        "ffmpeg", "-y", "-loglevel", "error",
        "-i", str(voice), "-i", str(music),
        "-filter_complex", _mix(volume), "-map", "[a]",
        "-c:a", "pcm_s16le", "-ar", "48000",
        str(out),
    ]  # fmt: skip


def mix_command(video: Path, music: Path, out: Path, volume: int) -> list[str]:
    """動画の声に BGM を重ねる。画はそのまま写す。"""
    return [
        "ffmpeg", "-y", "-loglevel", "error",
        "-i", str(video), "-i", str(music),
        "-filter_complex", _mix(volume),
        "-map", "0:v", "-map", "[a]",
        "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
        str(out),
    ]  # fmt: skip
