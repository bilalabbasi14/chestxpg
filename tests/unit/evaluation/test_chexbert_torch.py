"""The CheXbert model adapter on PyTorch and transformers (decision 0015), with a tiny random
BERT built here: no real weights, no download. It checks the adapter's loading (the
checkpoint's `module.` prefix, a strict state-dict fit), CheXbert's input rule and the decoding
of each head's argmax. Skipped without the evaluators extra; CI never installs it."""

from pathlib import Path
from typing import Any

import pytest

torch = pytest.importorskip("torch")
transformers = pytest.importorskip("transformers")

from chestxpg.evaluation import (  # noqa: E402
    CheXbertHeads,
    EvaluationError,
    LabelTables,
    LabelValue,
    load_chexbert_model,
)
from tests.unit.evaluation.test_chexbert_heads import heads_file  # noqa: E402

VOCAB = ["[PAD]", "[UNK]", "[CLS]", "[SEP]", "[MASK]", "there", "is", "a", "lung", "spot", "."]
TEXTS = ["There is a lung spot.", "", "spot " * 600, "There is a lung spot."]


@pytest.fixture
def bert_dir(tmp_path: Path) -> Path:
    directory = tmp_path / "bert"
    directory.mkdir()
    (directory / "vocab.txt").write_text("\n".join(VOCAB) + "\n", encoding="utf-8")
    transformers.BertConfig(
        vocab_size=len(VOCAB),
        hidden_size=16,
        num_hidden_layers=1,
        num_attention_heads=2,
        intermediate_size=32,
        max_position_embeddings=512,
    ).save_pretrained(directory)
    transformers.BertTokenizer(str(directory / "vocab.txt"), do_lower_case=True).save_pretrained(
        directory
    )
    return directory


@pytest.fixture
def heads(tmp_path: Path, tables: LabelTables) -> CheXbertHeads:
    return CheXbertHeads.from_file(heads_file(tmp_path / "heads.yaml"), tables)


def _reference_model(bert_dir: Path, heads: CheXbertHeads) -> Any:
    torch.manual_seed(0)
    config = transformers.BertConfig.from_pretrained(str(bert_dir))
    model = torch.nn.ModuleDict(
        {
            "bert": transformers.BertModel(config),
            "linear_heads": torch.nn.ModuleList(
                [torch.nn.Linear(config.hidden_size, h.classes) for h in heads.heads]
            ),
        }
    )
    return model.eval()


def _checkpoint(
    path: Path, model: Any, *, extra: dict[str, Any] | None = None, drop: str = ""
) -> Path:
    """As CheXbert saves it: under `model_state_dict`, with DataParallel's `module.` prefix."""
    state = {f"module.{k}": v for k, v in model.state_dict().items() if k != drop}
    state.update(extra or {})
    torch.save({"model_state_dict": state, "epoch": 1}, path)
    return path


def _expected(model: Any, bert_dir: Path, heads: CheXbertHeads, text: str) -> dict[str, LabelValue]:
    """CheXbert's own steps, one text at a time."""
    from chestxpg.evaluation.chexbert import normalise_report, truncate_ids

    tokenizer = transformers.BertTokenizer.from_pretrained(str(bert_dir))
    tokens = tokenizer.tokenize(normalise_report(text))
    ids = (
        truncate_ids(tokenizer.encode_plus(tokens)["input_ids"], 512, tokenizer.sep_token_id)
        if tokens
        else [tokenizer.cls_token_id, tokenizer.sep_token_id]
    )
    with torch.no_grad():
        hidden = model["bert"](torch.tensor([ids]), attention_mask=torch.ones(1, len(ids)))[0]
        cls = hidden[:, 0, :]
        indices = [int(head(cls).argmax(dim=1)[0]) for head in model["linear_heads"]]
    return heads.decode(indices)


def test_the_adapter_labels_as_chexbert_s_own_steps_do(
    tmp_path: Path, bert_dir: Path, heads: CheXbertHeads
) -> None:
    reference = _reference_model(bert_dir, heads)
    checkpoint = _checkpoint(tmp_path / "chexbert.pth", reference)

    model = load_chexbert_model(checkpoint, bert_dir=bert_dir, heads=heads)
    out = model.label(TEXTS)

    assert out == [_expected(reference, bert_dir, heads, t) for t in TEXTS]
    assert out[0] == out[3]
    assert all(set(o) == {h.label for h in heads.heads} for o in out)


def test_batching_does_not_change_the_labels(
    tmp_path: Path, bert_dir: Path, heads: CheXbertHeads
) -> None:
    checkpoint = _checkpoint(tmp_path / "chexbert.pth", _reference_model(bert_dir, heads))
    model = load_chexbert_model(checkpoint, bert_dir=bert_dir, heads=heads)

    assert model.label(TEXTS) == [model.label([t])[0] for t in TEXTS]


def test_an_older_checkpoint_with_position_ids_still_loads(
    tmp_path: Path, bert_dir: Path, heads: CheXbertHeads
) -> None:
    reference = _reference_model(bert_dir, heads)
    old = {"module.bert.embeddings.position_ids": torch.arange(512).unsqueeze(0)}
    checkpoint = _checkpoint(tmp_path / "chexbert.pth", reference, extra=old)

    model = load_chexbert_model(checkpoint, bert_dir=bert_dir, heads=heads)

    assert model.label(TEXTS[:1]) == [_expected(reference, bert_dir, heads, TEXTS[0])]


def test_a_checkpoint_that_does_not_fit_the_heads_is_refused(
    tmp_path: Path, bert_dir: Path, heads: CheXbertHeads
) -> None:
    checkpoint = _checkpoint(
        tmp_path / "chexbert.pth", _reference_model(bert_dir, heads), drop="linear_heads.6.bias"
    )

    with pytest.raises(EvaluationError, match="does not fit"):
        load_chexbert_model(checkpoint, bert_dir=bert_dir, heads=heads)


def test_a_file_that_is_not_a_checkpoint_is_refused(
    tmp_path: Path, bert_dir: Path, heads: CheXbertHeads
) -> None:
    checkpoint = tmp_path / "chexbert.pth"
    checkpoint.write_bytes(b"not a checkpoint")

    with pytest.raises(EvaluationError, match="cannot be loaded") as caught:
        load_chexbert_model(checkpoint, bert_dir=bert_dir, heads=heads)

    assert str(tmp_path) not in str(caught.value)


def test_the_model_says_what_ran_it(tmp_path: Path, bert_dir: Path, heads: CheXbertHeads) -> None:
    checkpoint = _checkpoint(tmp_path / "chexbert.pth", _reference_model(bert_dir, heads))

    description = load_chexbert_model(checkpoint, bert_dir=bert_dir, heads=heads).description

    assert description.simulated is False
    assert f"torch {torch.__version__}" in description.implementation
    assert f"transformers {transformers.__version__}" in description.implementation
    assert description.device in {"cpu", "cuda:0"}
