"""CheXbert on PyTorch and transformers (decision 0015). Imported only by
`adapters.load_chexbert_model`, after it has set the offline switches; never at package import.

As CheXbert's own code (stanfordmlgroup/CheXbert, `bert_labeler`, `bert_tokenizer.tokenize`,
`label.py`): a BERT encoder, one linear head per label on the [CLS] state, each head's argmax;
reports normalised, tokenized, cut to 512 ids, padded with 0 and masked, in batches of 18. The
architecture comes from the local BERT directory's configuration and every weight from the
checkpoint, loaded strictly. Nothing is downloaded.
"""

from collections.abc import Sequence
from pathlib import Path
from typing import Any

import torch
import transformers

from chestxpg.evaluation.chexbert import CheXbertHeads, normalise_report, truncate_ids
from chestxpg.evaluation.errors import EvaluationError
from chestxpg.evaluation.labels import LabelValue
from chestxpg.evaluation.protocol import ModelDescription

STATE_KEY = "model_state_dict"
_PREFIX = "module."  # nn.DataParallel's, with which CheXbert saves its checkpoint
_PAD_ID = 0  # CheXbert's PAD_IDX
_IMPLEMENTATION = "CheXbert bert_labeler (stanfordmlgroup/CheXbert), reimplemented"


class TorchCheXbertModel:
    def __init__(self, checkpoint: Path, bert_dir: Path, heads: CheXbertHeads) -> None:
        self._heads = heads
        self._device = torch.device("cuda:0" if torch.cuda.is_available() else "cpu")
        try:
            config = transformers.BertConfig.from_pretrained(str(bert_dir), local_files_only=True)
            self._tokenizer = transformers.BertTokenizer.from_pretrained(
                str(bert_dir), local_files_only=True
            )
        except (OSError, ValueError) as error:
            raise EvaluationError(
                f"chexbert: the BERT directory cannot be loaded ({type(error).__name__})"
            ) from None
        model = torch.nn.ModuleDict(
            {
                "bert": transformers.BertModel(config),
                "linear_heads": torch.nn.ModuleList(
                    [torch.nn.Linear(config.hidden_size, h.classes) for h in heads.heads]
                ),
            }
        )
        state = _load_state(checkpoint)
        expected = set(model.state_dict())
        # transformers keeps position_ids out of the state dict now; older checkpoints hold it
        state = {k: v for k, v in state.items() if k in expected or not k.endswith("position_ids")}
        try:
            model.load_state_dict(state, strict=True)
        except RuntimeError:
            raise EvaluationError(
                "chexbert: the checkpoint does not fit the model and its heads"
            ) from None
        self._model = model.to(self._device).eval()
        self.description = ModelDescription(
            simulated=False,
            implementation=(
                f"{_IMPLEMENTATION}; torch {torch.__version__}; "
                f"transformers {transformers.__version__}"
            ),
            device=str(self._device),
        )

    def label(self, texts: Sequence[str]) -> list[dict[str, LabelValue]]:
        encoded = [self._encode(text) for text in texts]
        size = self._heads.batch_size
        out: list[dict[str, LabelValue]] = []
        for start in range(0, len(encoded), size):
            batch = encoded[start : start + size]
            width = max(len(ids) for ids in batch)
            input_ids = torch.full((len(batch), width), _PAD_ID, dtype=torch.long)
            mask = torch.zeros((len(batch), width), dtype=torch.float)
            for row, ids in enumerate(batch):
                input_ids[row, : len(ids)] = torch.tensor(ids, dtype=torch.long)
                mask[row, : len(ids)] = 1
            with torch.no_grad():
                hidden = self._model["bert"](
                    input_ids.to(self._device), attention_mask=mask.to(self._device)
                )[0]
                cls = hidden[:, 0, :]
                classes = [head(cls).argmax(dim=1).tolist() for head in self._model["linear_heads"]]
            out.extend(self._heads.decode([c[row] for c in classes]) for row in range(len(batch)))
        return out

    def _encode(self, text: str) -> list[int]:
        tokens = self._tokenizer.tokenize(normalise_report(text))
        if not tokens:  # an empty report
            return [self._tokenizer.cls_token_id, self._tokenizer.sep_token_id]
        ids: list[int] = self._tokenizer.encode_plus(tokens)["input_ids"]
        return truncate_ids(ids, self._heads.max_tokens, self._tokenizer.sep_token_id)


def _load_state(checkpoint: Path) -> dict[str, Any]:
    try:
        data = torch.load(str(checkpoint), map_location="cpu", weights_only=True)
    except Exception as error:  # torch raises several kinds for a file that is not a checkpoint
        raise EvaluationError(
            f"chexbert: the checkpoint cannot be loaded ({type(error).__name__})"
        ) from None
    if not isinstance(data, dict) or not isinstance(data.get(STATE_KEY), dict):
        raise EvaluationError(f"chexbert: the checkpoint has no {STATE_KEY}")
    return {str(k).removeprefix(_PREFIX): v for k, v in data[STATE_KEY].items()}
