"""
Pack everything Colab needs to train M1b into one file.

    python make_colab_zip.py      # -> sahara_m1.zip (code + data), upload it to Colab with colab/M1b_train.ipynb
"""
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
FILES = ["train_extractor.py", "score.py", "linearize.py"]
DATA = ["train.jsonl", "val.jsonl", "test_synthetic.jsonl", "test_ocr.jsonl", "test_v2.jsonl", "test_v2_ocr.jsonl", "test_v2_ocr_hard.jsonl"]

with zipfile.ZipFile(HERE / "sahara_m1.zip", "w", zipfile.ZIP_DEFLATED) as z:
    for f in FILES:
        z.write(HERE / f, f)
    for gen_file in (HERE / "gen").glob("*.py"):
        z.write(gen_file, f"gen/{gen_file.name}")
    for d in DATA:
        if (HERE / "data" / d).exists():
            z.write(HERE / "data" / d, f"data/{d}")
print(f"sahara_m1.zip {(HERE / 'sahara_m1.zip').stat().st_size / 1e6:.1f} MB")
