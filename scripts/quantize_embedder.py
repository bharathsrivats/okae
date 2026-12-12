#!/usr/bin/env python3
"""Convert bge-small-en-v1.5 to int8 ONNX for Pi RAM savings.

  bge-small fp16  →  ~600 MB resident
  bge-small int8  →  ~150 MB resident   (saves ~450 MB on the Pi)
  Throughput     →  similar or slightly faster (CPU only, no GPU win on Pi)
  Quality        →  ~0.5 MTEB point drop (negligible for our retrieval use)

Run once on the laptop, copy the resulting `bge-small-int8/` folder into
the Pi's `data/models/` directory, and set
  EMBEDDING_MODEL=local:data/models/bge-small-int8
in the Pi's environment to use it. The fp16 path stays as fallback.

Requires: optimum, onnxruntime
  pip install "optimum[onnxruntime]"

Validation: prints cosine similarity between fp16 and int8 embeddings on
a held-out batch of curriculum-flavored sentences. Fail-loud if drift
exceeds 0.05 (i.e. retrieval quality would noticeably degrade).
"""
from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

OUT_DIR = REPO_ROOT / "data" / "models" / "bge-small-int8"
# Pinned hub commit of BAAI/bge-small-en-v1.5: a moving "main" must not change
# what gets quantized and shipped to a classroom device.
BGE_REVISION = "5c38ec7c405ec4b44b94cc5a9bb96e735b38267a"

VALIDATION_SENTENCES = [
    "What is photosynthesis?",
    "How does differentiation work in calculus?",
    "Newton's second law of motion",
    "The French Revolution started in 1789",
    "Cell mitosis produces two identical daughter cells",
    "Ohm's law relates voltage current and resistance",
]


def main() -> int:
    try:
        import numpy as np
        from optimum.onnxruntime import ORTModelForFeatureExtraction, ORTQuantizer
        from optimum.onnxruntime.configuration import AutoQuantizationConfig
        from transformers import AutoTokenizer
    except ImportError as e:
        print("Missing dependency:", e)
        print('Run: pip install "optimum[onnxruntime]" sentence-transformers')
        return 1

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    print("[1/4] Exporting bge-small-en-v1.5 to ONNX (fp32)...", flush=True)
    onnx_dir = OUT_DIR / "_onnx_fp32"
    model = ORTModelForFeatureExtraction.from_pretrained(
        "BAAI/bge-small-en-v1.5", export=True, revision=BGE_REVISION,
    )
    tokenizer = AutoTokenizer.from_pretrained(
        "BAAI/bge-small-en-v1.5", revision=BGE_REVISION,
    )
    model.save_pretrained(onnx_dir)
    tokenizer.save_pretrained(onnx_dir)

    print("[2/4] Quantizing to int8 (dynamic, AVX2 / NEON-friendly)...", flush=True)
    quantizer = ORTQuantizer.from_pretrained(onnx_dir)
    qconfig = AutoQuantizationConfig.avx2(is_static=False, per_channel=False)
    quantizer.quantize(save_dir=OUT_DIR, quantization_config=qconfig)
    tokenizer.save_pretrained(OUT_DIR)
    print(f"      Saved to {OUT_DIR}", flush=True)

    print("[3/4] Loading both models for drift check...", flush=True)
    from sentence_transformers import SentenceTransformer
    fp = SentenceTransformer("BAAI/bge-small-en-v1.5")
    fp_emb = fp.encode(VALIDATION_SENTENCES, normalize_embeddings=True)

    int8 = ORTModelForFeatureExtraction.from_pretrained(OUT_DIR)
    enc = tokenizer(VALIDATION_SENTENCES, padding=True, truncation=True,
                    max_length=384, return_tensors="pt")
    int8_out = int8(**enc).last_hidden_state
    # Mean-pool + normalize like sentence-transformers default
    mask = enc["attention_mask"].unsqueeze(-1).float()
    int8_emb = (int8_out * mask).sum(1) / mask.sum(1).clamp(min=1e-9)
    int8_emb = int8_emb.detach().numpy()
    int8_emb = int8_emb / np.linalg.norm(int8_emb, axis=1, keepdims=True)

    print("[4/4] Cosine similarity vs fp16 (should all be > 0.95):", flush=True)
    drift_max = 0.0
    for sent, a, b in zip(VALIDATION_SENTENCES, fp_emb, int8_emb):
        cos = float(np.dot(a, b))
        drift = 1.0 - cos
        drift_max = max(drift_max, drift)
        marker = "OK " if drift < 0.05 else "!! "
        print(f"  {marker} cos={cos:.4f}  drift={drift:.4f}  {sent[:60]}")
    print()
    if drift_max > 0.05:
        print(f"WARN: max drift {drift_max:.4f} > 0.05 — retrieval quality may "
              "degrade. Consider keeping fp16 on machines with RAM headroom.")
        return 2
    print("PASSED. int8 model is safe to use.")
    print()
    print(f"Next: copy {OUT_DIR} to Pi's data/models/, then in Pi env:")
    print("  EMBEDDING_MODEL=local:data/models/bge-small-int8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
