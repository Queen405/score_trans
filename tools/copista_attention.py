"""Prepare a diagnostic copy of the 28M reader for the staged core package."""

from pathlib import Path
import sys


def prepare(source: Path, core: Path) -> None:
    import onnx

    model = onnx.load(source)
    for layer in (4, 5):
        name = f"/m/blocks.{layer}/Softmax_output_0"
        if not any(
            n.op_type == "Softmax" and name in n.output for n in model.graph.node
        ):
            raise ValueError(f"Missing attention tensor {name}")
        model.graph.output.append(
            onnx.helper.make_tensor_value_info(
                name, onnx.TensorProto.FLOAT, [1, None, None, None]
            )
        )
    onnx.checker.check_model(model)
    onnx.save(model, core / "attention.onnx")


if __name__ == "__main__":
    prepare(Path(sys.argv[1]), Path(sys.argv[2]))
