"""Train a shared character CNN with separate address and page-backed heads.

Only training and validation partitions are opened here. Checkpoints are plain
numeric arrays. Calibration, threshold selection and testing are separate stages.
"""

import argparse
import math
import time
from pathlib import Path

import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

from backend.app.services.ml.page_features import transform
from backend.app.services.ml.url_cnn import ROLE_COUNT, ROLE_NAME, VOCAB_SIZE

from .dual_data import SEED, dump, load


class DualCNN(nn.Module):
    def __init__(self):
        super().__init__()
        self.char = nn.Embedding(VOCAB_SIZE, 24, padding_idx=0)
        self.role = nn.Embedding(ROLE_COUNT, 24, padding_idx=0)
        self.layers = nn.ModuleList(
            [
                nn.Conv1d(24, 48, 3, padding=1),
                nn.Conv1d(48, 48, 3, padding=2, dilation=2),
                nn.Conv1d(48, 48, 3, padding=4, dilation=4),
            ]
        )
        self.shared = nn.Linear(144, 64)
        self.host = nn.Linear(64, 1)
        self.struct = nn.Linear(10, 32)
        self.joined = nn.Linear(96, 48)
        self.page = nn.Linear(48, 1)
        self.drop = nn.Dropout(0.20)

    def forward(self, seq, features):
        chars, roles = seq.unbind(dim=1)
        valid = (chars != 0).unsqueeze(1)
        name = (roles == ROLE_NAME).unsqueeze(1) & valid
        x = (self.char(chars) + self.role(roles)).transpose(1, 2)
        h = F.relu(self.layers[0](x)) * valid
        for conv in self.layers[1:]:
            h = F.relu(conv(h) + h) * valid
        pooled = torch.cat(
            (
                h.amax(2),
                h.sum(2) / valid.sum(2).clamp_min(1),
                (h * name).sum(2) / name.sum(2).clamp_min(1),
            ),
            1,
        )
        z = F.relu(self.shared(self.drop(pooled)))
        address = self.host(self.drop(z))
        observations = F.relu(self.struct(features))
        fused = F.relu(self.joined(torch.cat((self.drop(z), observations), 1)))
        return torch.cat((address, self.page(self.drop(fused))), dim=1)


def tensors(data):
    # Preserve unsliced sequences on disk. Cut only the all-pad prefix of each batch.
    return (
        torch.from_numpy(data["seq"]),
        torch.from_numpy(transform(data["pages"][:, 2:12]).astype(np.float32)),
        torch.from_numpy(data["labels"].astype(np.float32)),
    )


def batches(seq, size, seed=None):
    lengths = np.count_nonzero(seq[:, 0].numpy(), axis=1)
    rng = np.random.default_rng(seed or 0)
    order = np.argsort(lengths + (rng.random(len(seq)) * 5 if seed is not None else 0))
    batches = [order[i : i + size] for i in range(0, len(order), size)]
    if seed is not None:
        rng.shuffle(batches)
    for idx in batches:
        yield torch.from_numpy(idx), int(lengths[idx].max())


@torch.no_grad()
def predict(model, ds):
    seq, page, _ = ds
    model.eval()
    out = torch.empty((len(seq), 2))
    for idx, length in batches(seq, 512):
        out[idx] = model(seq[idx, :, -length:].long(), page[idx])
    return out


def train(data, output, epochs=10, threads=4, seed=SEED):
    torch.set_num_threads(threads)
    torch.use_deterministic_algorithms(True)
    torch.manual_seed(seed)
    output.mkdir(parents=True, exist_ok=False)
    seq, page, y = tensors(load(data, "train"))
    val = tensors(load(data, "validation"))
    model = DualCNN()
    batch = 384
    opt = torch.optim.AdamW(model.parameters(), lr=0.003, weight_decay=0.001)
    schedule = torch.optim.lr_scheduler.OneCycleLR(
        opt, max_lr=0.003, epochs=epochs, steps_per_epoch=math.ceil(len(y) / batch), pct_start=0.15
    )
    settings = {
        "version": "dual-cnn-1",
        "seed": seed,
        "torch": str(torch.__version__),
        "threads": threads,
        "epochs": epochs,
        "parameters": sum(p.numel() for p in model.parameters()),
        "batch_size": batch,
        "optimizer": "AdamW",
        "max_lr": 0.003,
        "weight_decay": 0.001,
        "loss": "sum of two unweighted binary cross-entropies with logits",
        "selection": "lowest validation sum BCE",
    }
    print(settings, flush=True)
    dump(output / "training.json", settings)
    best = math.inf
    history = []
    for epoch in range(1, epochs + 1):
        model.train()
        start = time.perf_counter()
        running = 0
        for idx, length in batches(seq, batch, seed + epoch):
            opt.zero_grad(set_to_none=True)
            preds = model(seq[idx, :, -length:].long(), page[idx])
            loss = F.binary_cross_entropy_with_logits(preds, y[idx, None].expand_as(preds)) * 2
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 2.0, error_if_nonfinite=True)
            opt.step()
            schedule.step()
            running += loss.item() * len(idx)
        logits = predict(model, val)
        target = val[2][:, None].expand_as(logits)
        losses = F.binary_cross_entropy_with_logits(logits, target, reduction="none").mean(0)
        valid = float(losses.sum())
        if not math.isfinite(valid):
            raise ValueError("Nonfinite validation loss")
        stats = {
            "epoch": epoch,
            "total_train_loss": running / len(y),
            "val_bce": losses.tolist(),
            "val_accuracy_at_zero_logit": ((logits >= 0) == target.bool()).float().mean(0).tolist(),
            "seconds": round(time.perf_counter() - start, 3),
        }
        history.append(stats)
        if valid < best:
            best = valid
            np.savez(
                output / "best.npz",
                **{k: v.detach().cpu().numpy() for k, v in model.state_dict().items()},
            )
            dump(output / "best.json", stats)
        dump(output / "history.json", history)
        print(stats, flush=True)
    print("Done.", flush=True)


def restored(folder):
    model = DualCNN()
    with np.load(folder / "best.npz", allow_pickle=False) as checkpoint:
        model.load_state_dict({k: torch.from_numpy(v) for k, v in checkpoint.items()})
    return model.eval()


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("data", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--epochs", default=10, type=int)
    cli.add_argument("--threads", default=4, type=int)
    args = cli.parse_args()
    train(args.data, args.output, args.epochs, args.threads)
