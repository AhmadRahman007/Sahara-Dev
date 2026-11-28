"""Include the model and its corresponding review policy in installed wheels."""
import json
from pathlib import Path
from setuptools import setup
from setuptools.command.build_py import build_py


class BuildWithModels(build_py):
    def run(self):
        super().run()
        root = Path(__file__).resolve().parent / "models"
        target = Path(self.build_lib) / "nisaab" / "assets"
        target.mkdir(parents=True, exist_ok=True)
        backend = json.loads((root / "review_policy.json").read_text())["backend"]
        model_names = ("classifier.pt", "classifier.onnx") if backend == "torch" else (
            "classifier_numpy.npz", "classifier_numpy.onnx"
        )
        for name in (*model_names, "review_policy.json", "advisor.npz"):
            self.copy_file(str(root / name), str(target / name))


setup(cmdclass={"build_py": BuildWithModels})
