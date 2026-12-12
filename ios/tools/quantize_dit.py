"""Store the DiT's linear-layer matrices as Q8_0 to fit an iPad's memory (experimental).

dit.gguf (src/cpp/convert/convert_dit.py) keeps every linear matrix in float16: about 4 GB
for the 2B DiT. Q8_0 halves those matrices. Every other tensor (norms, embeddings, the
refiner, the text-embedding tables the loader reads from the file mapping, convolutions and
the small gate projections) is copied unchanged, so the loader in src/cpp/src/dit.h reads
the file as before: its matrix products accept any ggml type.

The quality cost has not been measured against the float16 DiT. Before relying on it,
render the same song (same seed) with both files and listen, or compare the latents.

    python ios/tools/quantize_dit.py --dit gguf/dit.gguf --out gguf/dit-Q8_0.gguf

Needs the gguf package of the pinned llama.cpp (pip install "$LLAMA_CPP/gguf-py").
"""

import argparse
from pathlib import Path
import sys

import numpy as np

try:
    import gguf
    from gguf.quants import quantize
except ImportError:
    sys.exit('Install the gguf package: pip install "$LLAMA_CPP/gguf-py" (the pinned llama.cpp source tree)')

# The matrices of src/cpp/src/dit.h's ggml_mul_mat calls in the three towers.
MATRICES = (".mlp.gate", ".mlp.up", ".mlp.down", ".attn.q", ".attn.k", ".attn.v", ".attn.o", ".gdn.qkv", ".gdn.z", ".gdn.out")
BLOCK = 32  # Q8_0 values per block


def quantized(tensor):
    """Whether this tensor becomes Q8_0."""
    return (
        tensor.name.endswith(MATRICES)
        and tensor.tensor_type == gguf.GGMLQuantizationType.F16
        and len(tensor.shape) == 2
        and int(tensor.shape[0]) % BLOCK == 0
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dit", type=Path, required=True, help="dit.gguf from convert_dit.py")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    reader = gguf.GGUFReader(args.dit)
    arch_field = reader.fields.get(gguf.Keys.General.ARCHITECTURE)
    arch = arch_field.contents() if arch_field else "ace-music-flash-dit"
    writer = gguf.GGUFWriter(args.out, arch)
    for field in reader.fields.values():
        if field.name == gguf.Keys.General.ARCHITECTURE or field.name.startswith("GGUF."):
            continue
        value_type = field.types[0]
        sub_type = field.types[-1] if value_type == gguf.GGUFValueType.ARRAY else None
        writer.add_key_value(field.name, field.contents(), value_type, sub_type=sub_type)
    writer.add_string("dit.quantized_matrices", "Q8_0")

    plans = []
    before = after = 0
    for tensor in reader.tensors:
        before += tensor.n_bytes
        if quantized(tensor):
            data = quantize(np.asarray(tensor.data, dtype=np.float32), gguf.GGMLQuantizationType.Q8_0)
            raw = gguf.GGMLQuantizationType.Q8_0
        else:
            data = tensor.data
            raw = tensor.tensor_type
        after += data.nbytes
        plans.append((tensor.name, data, raw))
        writer.add_tensor_info(tensor.name, data.shape, data.dtype, data.nbytes, raw)
    writer.write_header_to_file()
    writer.write_kv_data_to_file()
    writer.write_ti_data_to_file()
    for _, data, _ in plans:
        writer.write_tensor_data(data)
    writer.close()
    count = sum(raw == gguf.GGMLQuantizationType.Q8_0 for _, _, raw in plans)
    print(f"{args.out}: {count} matrices as Q8_0, {before / 2**30:.2f} GiB -> {after / 2**30:.2f} GiB")


if __name__ == "__main__":
    main()
