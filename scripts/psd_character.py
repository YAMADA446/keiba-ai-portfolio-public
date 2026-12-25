"""PSD の立ち絵から、動画で使う差分の PNG と character.json を作る（ADR 0011）。

使い方（手元の .venv で。psd-tools が要る）:
    .venv/bin/pip install psd-tools
    .venv/bin/python scripts/psd_character.py <立ち絵.psd> scripts/characters/zundamon_sakamoto_ahiru.json 素材/ずんだもん

作るもの（出力先のフォルダ）:
    {表情}_{目}_{口}.png   表情 normal/happy/sad × 目 open/closed × 口 closed/half/open。大きさはすべて同じ
    character.json         名前・クレジット・声の設定・表情の一覧。動画を作るときに読む

組み合わせ（どのレイヤーを出すか）は JSON に書く。レイヤーは「グループ名/レイヤー名」で指す。
指したレイヤーと、その親を表示する。指したのがグループなら、中身は PSD の初めの表示のまま使う。
"""

import json
import sys
from itertools import product
from pathlib import Path


def layers_by_path(psd) -> dict[str, object]:
    found = {}

    def walk(group, prefix: str) -> None:
        for layer in group:
            path = f"{prefix}{layer.name}"
            found[path] = layer
            if layer.is_group():
                walk(layer, path + "/")

    walk(psd, "")
    return found


def compose(psd, layers: dict, defaults: dict, show: list[str]):
    """指したレイヤーだけを表示して、1枚の絵にする。"""
    missing = [p for p in show if p not in layers]
    if missing:
        raise SystemExit(f"PSD にないレイヤーです：{', '.join(missing)}")
    for layer in layers.values():
        layer.visible = False
    for path in show:
        parts = path.split("/")
        for i in range(1, len(parts) + 1):  # 親も表示する
            layers["/".join(parts[:i])].visible = True
        if layers[path].is_group():  # グループの中身は、初めの表示のまま
            for sub, layer in layers.items():
                if sub.startswith(path + "/"):
                    layer.visible = defaults[sub]
    return psd.composite(force=True)


def main(psd_path: str, recipe_path: str, out_dir: str) -> None:
    try:
        from psd_tools import PSDImage
    except ImportError:
        raise SystemExit("psd-tools がありません。.venv/bin/pip install psd-tools を実行してください") from None
    recipe = json.loads(Path(recipe_path).read_text(encoding="utf-8"))
    psd = PSDImage.open(psd_path)
    layers = layers_by_path(psd)
    defaults = {path: layer.visible for path, layer in layers.items()}
    images = {}
    for mood, eyes, mouth in product(recipe["moods"], recipe["eyes"], recipe["mouth"]):
        show = [*recipe["base"], *recipe["moods"][mood], *recipe["eyes"][eyes], *recipe["mouth"][mouth]]
        images[f"{mood}_{eyes}_{mouth}.png"] = compose(psd, layers, defaults, show)
    # すべての差分で同じ位置になるよう、全部を合わせた範囲で切り抜く
    boxes = [im.getbbox() for im in images.values()]
    box = (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    for name, im in images.items():
        im.crop(box).save(out / name)
    manifest = {
        "name": recipe["name"],
        "credit": recipe["credit"],
        "voice": recipe.get("voice", {}),
        "moods": list(recipe["moods"]),
        "size": [box[2] - box[0], box[3] - box[1]],
    }
    (out / "character.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{len(images)}枚と character.json を {out} に書きました（{manifest['size'][0]}×{manifest['size'][1]}）")


if __name__ == "__main__":
    if len(sys.argv) != 4:
        raise SystemExit(__doc__)
    main(*sys.argv[1:])
