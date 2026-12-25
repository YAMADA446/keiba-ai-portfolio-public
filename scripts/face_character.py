"""表情ちがいの絵（同じ大きさ・同じ姿勢）から、動画で使う差分の PNG と character.json を作る（ADR 0013）。

PSD がなく、表情ごとに1枚ずつの絵しかないとき用。眉・目・口の四角だけを、別の表情の絵から写す。

使い方（手元の .venv で）:
    .venv/bin/python scripts/face_character.py <絵のフォルダ> scripts/characters/metan_sakamoto_ahiru.json 素材/四国めたん

作るものは psd_character.py と同じ（{表情}_{目}_{口}.png と character.json）。
どの四角を、どの絵から写すかは JSON に書く。
"""

import json
import sys
from itertools import product
from pathlib import Path

from PIL import Image


def main(source: str, recipe_path: str, out_dir: str) -> None:
    recipe = json.loads(Path(recipe_path).read_text(encoding="utf-8"))
    cache: dict[str, Image.Image] = {}

    def picture(name: str) -> Image.Image:
        if name not in cache:
            cache[name] = Image.open(Path(source) / name).convert("RGBA")
        return cache[name]

    base = picture(recipe["base"])
    images = {}
    for mood, eyes, mouth in product(recipe["moods"], ("open", "closed"), ("closed", "half", "open")):
        parts = recipe["moods"][mood]
        im = base.copy()
        for part, name in (("brows", parts["brows"]), ("eyes", recipe["eyes"][eyes]), ("mouth", parts["mouth"][mouth])):
            if picture(name).size != base.size:
                raise SystemExit(f"絵の大きさが違います：{name}")
            for box in recipe["boxes"][part]:
                im.paste(picture(name).crop(box), tuple(box[:2]))
        images[f"{mood}_{eyes}_{mouth}.png"] = im
    box = base.getbbox()
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    for name, im in images.items():
        im.crop(box).save(out / name)
    manifest = {
        "name": recipe["name"],
        "credit": recipe["credit"],
        "voice": recipe["voice"],
        "moods": list(recipe["moods"]),
        "size": [box[2] - box[0], box[3] - box[1]],
    }
    (out / "character.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{len(images)}枚と character.json を {out} に書きました（{manifest['size'][0]}×{manifest['size'][1]}）")


if __name__ == "__main__":
    if len(sys.argv) != 4:
        raise SystemExit(__doc__)
    main(*sys.argv[1:])
