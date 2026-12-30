"""Calculates recap/assets/models/concepts.npz. Needs `pip install tokenizers==1.0.1` and a folder with textual.onnx and tokenizer.json from
https://huggingface.co/immich-app/ViT-B-16-SigLIP2__webli (textual/model.onnx, textual/tokenizer.json). usage: build_concepts.py FOLDER"""

import string
import sys
from pathlib import Path

import numpy as np
import onnxruntime
from tokenizers import Tokenizer

from recap.clip import all_texts
from recap.config import ASSETS

folder = Path(sys.argv[1])
tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json")).compile()
fill = tokenizer.token_to_id("<pad>")
session = onnxruntime.InferenceSession(str(folder / "textual.onnx"), providers=["CPUExecutionProvider"])
name = session.get_inputs()[0].name
texts, vectors = all_texts(), []
for t in texts:
    clean = " ".join(t.translate(str.maketrans("", "", string.punctuation)).lower().split())
    v = session.run(None, {name: np.array([(tokenizer.encode(clean, padding=None).ids + [fill] * 64)[:64]], dtype=np.int32)})[0][0]
    vectors.append(v / np.linalg.norm(v))
np.savez_compressed(ASSETS / "models" / "concepts.npz", texts=np.array(texts), vectors=np.stack(vectors).astype(np.float16))
print(len(texts), "texts")
