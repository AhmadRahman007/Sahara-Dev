"""
The server must read fields exactly as the model was scored in training.

    python test_reader.py ../../training/documents/models/m1b

Runs reader.Reader (onnxruntime) and train_extractor.predict_fields (PyTorch) on the same test documents and checks
the fields are identical. Needs the training folder next to this one, and torch + transformers for the comparison.
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
TRAIN = HERE.parents[1] / "training" / "documents"
sys.path.insert(0, str(TRAIN))

from reader import Reader  # noqa: E402


def main():
    model_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else TRAIN / "models" / "m1b"
    import train_extractor as T
    from transformers import AutoModelForTokenClassification, PreTrainedTokenizerFast

    rows = [json.loads(l) for l in open(TRAIN / "data" / "test_v2.jsonl")][:150]
    rows += [json.loads(l) for l in open(TRAIN / "data" / "test_ocr.jsonl")][:50]
    tok = PreTrainedTokenizerFast.from_pretrained(model_dir)
    model = AutoModelForTokenClassification.from_pretrained(model_dir).eval()
    want, _ = T.predict_fields(model, tok, rows, 512, 128)
    r = Reader(model_dir)
    diff = 0
    for row in rows:
        got = {k: v["value"] for k, v in r.read(row["text"])["fields"].items()}
        if got != want[row["id"]]:
            diff += 1
            if diff <= 3:
                print("differs:", row["id"], got, want[row["id"]])
    print(f"{len(rows)} documents, {diff} differ")
    assert diff == 0
    same_file = (HERE / "linearize.py").read_text() == (TRAIN / "linearize.py").read_text()
    print("linearize.py identical to training's:", same_file)
    assert same_file


if __name__ == "__main__":
    main()
