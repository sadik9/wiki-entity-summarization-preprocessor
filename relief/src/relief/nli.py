"""NLI scoring (R6, and the template checks of Phase 2): P(entailment), P(neutral), P(contradiction) per pair."""
from __future__ import annotations

NLI_MODEL = "MoritzLaurer/DeBERTa-v3-large-mnli-fever-anli-ling-wanli"
NLI_REVISION = "b3546ea6b0346eb6f8d5d68b13c7dc6d0376b3d7"


class NliScorer:
    def __init__(self, model: str = NLI_MODEL, revision: str = NLI_REVISION, device: str = "auto",
                 max_length: int = 256):
        import torch
        from transformers import AutoModelForSequenceClassification, AutoTokenizer

        self.torch = torch
        self.device = ("cuda" if torch.cuda.is_available() else "cpu") if device == "auto" else device
        self.tokenizer = AutoTokenizer.from_pretrained(model, revision=revision)
        dtype = torch.float16 if self.device.startswith("cuda") else torch.float32
        self.model = AutoModelForSequenceClassification.from_pretrained(model, revision=revision,
                                                                        dtype=dtype).to(self.device).eval()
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
