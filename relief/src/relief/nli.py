"""NLI scoring (R6, and the template checks of Phase 2): P(entailment), P(neutral), P(contradiction) per pair."""
from __future__ import annotations

NLI_MODEL = "MoritzLaurer/DeBERTa-v3-large-mnli-fever-anli-ling-wanli"
NLI_REVISION = "b3546ea6b0346eb6f8d5d68b13c7dc6d0376b3d7"


DTYPES = ("float32", "float16")


class NliScorer:
    """dtype float32 (default, decision of 2026-12-09): the same scores on any GPU up to ~1e-6. float16 is ~2-3x faster
    on GPU but its rounding depends on the card (laptop 4060 vs sol 4090: up to 0.0019 per instance score, 2 of 3,043
    pilot decisions flipped at tau). float16 is GPU-only; on CPU float32 is always used."""

    def __init__(self, model: str = NLI_MODEL, revision: str = NLI_REVISION, device: str = "auto",
                 max_length: int = 256, dtype: str = "float32"):
        import torch
        from transformers import AutoModelForSequenceClassification, AutoTokenizer

        if dtype not in DTYPES:
            raise ValueError(f"dtype must be one of {DTYPES}, not {dtype!r}")
        self.torch = torch
        self.device = ("cuda" if torch.cuda.is_available() else "cpu") if device == "auto" else device
        self.dtype = dtype if self.device.startswith("cuda") else "float32"
        torch.backends.cuda.matmul.allow_tf32 = False        # TF32 would silently lower float32 matmuls to 10-bit
        torch.backends.cudnn.allow_tf32 = False
        self.tokenizer = AutoTokenizer.from_pretrained(model, revision=revision)
        self.model = AutoModelForSequenceClassification.from_pretrained(
            model, revision=revision, dtype=getattr(torch, self.dtype)).to(self.device).eval()
        labels = {v.lower(): int(k) for k, v in self.model.config.id2label.items()}
        self.index = (labels["entailment"], labels["neutral"], labels["contradiction"])
        self.max_length, self.name, self.revision = max_length, model, revision

    def score(self, pairs: list[tuple[str, str]], batch_size: int = 64) -> list[tuple[float, float, float]]:
        """(premise, hypothesis) -> (p_entail, p_neutral, p_contra). Long premises are truncated, never hypotheses."""
        out = []
        for start in range(0, len(pairs), batch_size):
            chunk = pairs[start:start + batch_size]
            batch = self.tokenizer([p for p, _ in chunk], [h for _, h in chunk], truncation="only_first",
                                   max_length=self.max_length, padding=True, return_tensors="pt").to(self.device)
            with self.torch.no_grad():
                probs = self.model(**batch).logits.float().softmax(-1).cpu().tolist()
            out += [tuple(round(row[i], 5) for i in self.index) for row in probs]
        return out
