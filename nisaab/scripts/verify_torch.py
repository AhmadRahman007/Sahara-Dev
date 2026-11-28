"""Verify exported classifier files with the actual CPU PyTorch and ONNX runtimes.

Run from the project root using python -m scripts.verify_torch. By default the
inputs are a freshly trained PyTorch state_dict and its ONNX export. The
--portable option checks the shipped NumPy weights and separately saves their
PyTorch conversion under verification/ for users of the portable distribution.
The two sets of weights have different training provenance.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np

from nisaab.categories import CATEGORIES
from nisaab.classifier import encode, network
from nisaab.numpy_cnn import forward, to_torch
from nisaab.synth import person


def validation_inputs() -> tuple[np.ndarray, np.ndarray]:
    rows = []
    for seed in range(5000, 5010):
        rows.extend(person("validation", seed).rows)
        if len(rows) >= 100:
            return encode(rows[:100])
    raise ValueError("Validation partition has fewer than 100 transactions")


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify(project: Path, portable: bool) -> dict:
    import onnx
    import onnxruntime as ort
    import torch

    models = project / "models"
    output = project / "verification"
    output.mkdir(exist_ok=True)
    if portable:
        graph = models / "classifier_numpy.onnx"
        checkpoint = output / "numpy_trained_as_torch.pt"
        with np.load(models / "classifier_numpy.npz", allow_pickle=False) as archive:
            weights = dict(archive)
        torch.save(to_torch(weights).state_dict(), checkpoint)
    else:
        graph = models / "classifier.onnx"
        checkpoint = models / "classifier.pt"

    for artifact in (checkpoint, graph):
        if not 0 < artifact.stat().st_size < 2_000_000:
            raise ValueError(f"Outside requested artifact size budget: {artifact}")

    # Reload from the actual files. Neither parity check uses an in-memory
    # version of the network that originally produced those files.
    model = network()
    model.load_state_dict(torch.load(checkpoint, map_location="cpu", weights_only=True))
    model.eval()
    onnx.checker.check_model(str(graph), full_check=True)
    options = ort.SessionOptions()
    options.intra_op_num_threads = 1
    session = ort.InferenceSession(str(graph), options, providers=["CPUExecutionProvider"])

    chars, numeric = validation_inputs()
    checks = []
    for batch in (1, 7, 100):
        x, n = chars[:batch], numeric[:batch]
        with torch.inference_mode():
            pt_logits = model(torch.from_numpy(x), torch.from_numpy(n)).numpy()
        ort_logits = session.run(["logits"], {"chars": x, "numeric": n})[0]
        if ort_logits.shape != (batch, len(CATEGORIES)) or not np.isfinite(ort_logits).all():
            raise ValueError("Invalid classifier output")
        np.testing.assert_allclose(ort_logits, pt_logits, atol=1e-5, rtol=1e-5)
        result = {"batch": batch, "max_abs_torch_onnx_error": float(np.abs(ort_logits - pt_logits).max())}
        if portable:
            np_logits = forward(weights, x, n)[0]
            np.testing.assert_allclose(np_logits, pt_logits, atol=1e-5, rtol=1e-5)
            result["max_abs_numpy_torch_error"] = float(np.abs(np_logits - pt_logits).max())
        checks.append(result)

    report = {
        "training_backend": "numpy" if portable else "pytorch",
        "torch_version": str(torch.__version__),
        "onnx_version": onnx.__version__,
        "onnxruntime_version": ort.__version__,
        "distinct_examples": len(chars),
        "checkpoint_sha256": digest(checkpoint),
        "graph_sha256": digest(graph),
        "checks": checks,
    }
    name = "portable_torch_parity.json" if portable else "trained_torch_parity.json"
    (output / name).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--portable", action="store_true", help="check the NumPy-trained portable export")
    args = parser.parse_args()
    print(json.dumps(verify(Path(__file__).resolve().parents[1], args.portable), indent=2))
