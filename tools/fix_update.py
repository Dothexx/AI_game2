"""修掉 update.py 里被 shell 引号吃掉的字符串字面量。"""

PATH = "narrative/update.py"
source = open(PATH, encoding="utf-8").read()

start = source.index("def loss_and_grads(")
end = source.index("class Adam:")
fixed = '''def loss_and_grads(params, batch, positive_weight: float = 6.0):
    out = forward(params, batch)
    ops, values = batch["ops"], batch["values"]
    fi, ci = batch["fact_idx"], batch["cand_idx"]
    n_facts = max(len(ops), 1)

    prob_op = _softmax(out["logits_op"])
    loss_op = -np.log(prob_op[np.arange(len(ops)), ops] + 1e-12).sum() / n_facts

    set_rows = np.where(ops == 1)[0]
    prob_val = _softmax(out["logits_val"])
    loss_val = (-np.log(prob_val[set_rows, values[set_rows]] + 1e-12).sum()
                / max(len(set_rows), 1)) if len(set_rows) else 0.0

    add_label = batch["cand_label"]
    logit_add = out["logits_add"]
    prob_add = 1.0 / (1.0 + np.exp(-logit_add))
    weights = np.where(add_label > 0, positive_weight, 1.0)
    wsum = max(weights.sum(), 1.0)
    loss_add = (-(add_label * np.log(prob_add + 1e-12)
                  + (1 - add_label) * np.log(1 - prob_add + 1e-12)) * weights).sum() / wsum

    total = loss_op + 0.5 * loss_val + loss_add
    grads = {key: np.zeros_like(value) for key, value in params.items()
             if isinstance(value, np.ndarray)}
    h = params["hidden"]
    d_slot = np.zeros_like(out["slot"])
    d_e = np.zeros_like(out["e"])

    owner = np.repeat(np.arange(batch["n_samples"]),
                      np.diff(np.append(batch["fact_starts"], len(fi)))) if len(fi) else []
    c_owner = np.repeat(np.arange(batch["n_samples"]),
                        np.diff(np.append(batch["cand_starts"], len(ci)))) if len(ci) else []

    d_op = prob_op.copy()
    d_op[np.arange(len(ops)), ops] -= 1.0
    d_op /= n_facts
    grads["Wop"] = out["h2"].T @ d_op
    grads["bop"] = d_op.sum(0)
    d_h2 = d_op @ params["Wop"].T

    if len(set_rows):
        d_val = prob_val.copy()
        d_val[np.arange(len(prob_val)), values] -= 1.0
        keep_rows = np.zeros(len(ops))
        keep_rows[set_rows] = 1.0
        d_val *= (keep_rows / max(len(set_rows), 1))[:, None] * 0.5
        grads["Wv"] = out["h2"].T @ d_val
        grads["bv"] = d_val.sum(0)
        d_h2 = d_h2 + d_val @ params["Wv"].T

    d_add = (prob_add - add_label) * weights / wsum
    grads["Wad"] = out["h3"].T @ d_add[:, None]
    grads["bad"] = np.array([d_add.sum()])
    d_h3 = np.outer(d_add, params["Wad"][:, 0])

    d_pre2 = d_h2 * (out["h2"] > 0)
    grads["W2"] = out["x2"].T @ d_pre2
    grads["b2"] = d_pre2.sum(0)
    d_x2 = d_pre2 @ params["W2"].T
    if len(fi):
        np.add.at(d_slot, fi[:, 0], d_x2[:, h:2 * h])
        np.add.at(d_slot, fi[:, 2], d_x2[:, 2 * h:3 * h])
        np.add.at(d_e, owner, d_x2[:, 3 * h:])

    d_pre3 = d_h3 * (out["h3"] > 0)
    grads["W3"] = out["x3"].T @ d_pre3
    grads["b3"] = d_pre3.sum(0)
    d_x3 = d_pre3 @ params["W3"].T
    dim = params["dim"]
    d_rel_extra = np.zeros_like(params["rel_emb"])
    if len(ci):
        np.add.at(d_slot, ci[:, 0], d_x3[:, :h])
        np.add.at(d_rel_extra, ci[:, 1], d_x3[:, h:2 * h])
        np.add.at(d_slot, ci[:, 2], d_x3[:, 2 * h:3 * h])
        np.add.at(d_e, c_owner, d_x3[:, 3 * h:])

    d_h1 = np.zeros_like(out["h1"])
    if len(fi):
        d_h1 += d_x2[:, :h]
        count = np.zeros(batch["max_slots"])
        for col in (0, 2):
            np.add.at(count, fi[:, col], 1.0)
        inv = 1.0 / np.maximum(count, 1.0)
        d_h1 += d_slot[fi[:, 0]] * inv[fi[:, 0]][:, None]
        d_h1 += d_slot[fi[:, 2]] * inv[fi[:, 2]][:, None]

    d_pre1 = d_h1 * (out["h1"] > 0)
    concat_input = np.concatenate([params["rel_emb"][fi[:, 1]],
                                   params["val_emb"][batch["fact_val"]]], axis=1)
    grads["W1"] = concat_input.T @ d_pre1
    grads["b1"] = d_pre1.sum(0)
    d_concat = d_pre1 @ params["W1"].T
    if len(fi):
        np.add.at(grads["rel_emb"], fi[:, 1], d_concat[:, :dim])
        np.add.at(grads["val_emb"], batch["fact_val"], d_concat[:, dim:])
    grads["rel_emb"] += d_rel_extra
    grads["We"] = batch["event"].T @ d_e

    return total, grads, {"op": float(loss_op), "val": float(loss_val),
                          "add": float(loss_add)}, out


'''

source = source[:start] + fixed + source[end:]
open(PATH, "w", encoding="utf-8").write(source)
print("repaired loss_and_grads")

# 其余被吃掉引号的整行，逐行检查
broken = [line for line in source.splitlines()
          if "[" in line and any(tok in line for tok in
                                 ("batch[", "out[", "params[", "grads["))
          and '"' not in line and "'" not in line]
print("仍然可疑的行：", len(broken))
for line in broken[:20]:
    print("   ", line.strip())
