"""OpenCLIP helper: what is in a frame. Used to label footage and reference shots with the
brand profile's categories (grinding, pouring, final reveal, ...) and to spot near-duplicates."""
import functools
import numpy as np

MODEL, WEIGHTS = "ViT-B-32", "laion2b_s34b_b79k"

@functools.lru_cache(None)
def _model():
    import torch, open_clip
    torch.set_num_threads(4)
    model, _, prep = open_clip.create_model_and_transforms(MODEL, pretrained=WEIGHTS)
    model.eval()
    return model, prep, open_clip.get_tokenizer(MODEL)

def embed_images(images, batch=32):
    """PIL images -> unit vectors (N, 512)."""
    import torch
    model, prep, _ = _model()
    out = []
    with torch.no_grad():
        for i in range(0, len(images), batch):
            x = torch.stack([prep(im.convert("RGB")) for im in images[i:i + batch]])
            out.append(model.encode_image(x).float().numpy())
    v = np.concatenate(out) if out else np.zeros((0, 512), np.float32)
    return v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-8)

@functools.lru_cache(None)
def _embed_text(prompts):
    import torch
    model, _, tok = _model()
    with torch.no_grad():
        v = model.encode_text(tok(list(prompts))).float().numpy()
    return v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-8)

def classify(vecs, categories):
    """vecs (N, 512), categories {name: description} -> list of {name: probability}, best first."""
    if not categories or len(vecs) == 0: return [{} for _ in range(len(vecs))]
    names = list(categories)
    t = _embed_text(tuple(f"a photo of {categories[n]}" for n in names))
    logits = 100.0 * vecs @ t.T
    p = np.exp(logits - logits.max(axis=1, keepdims=True)); p /= p.sum(axis=1, keepdims=True)
    return [dict(sorted(((names[j], round(float(r[j]), 3)) for j in range(len(names))), key=lambda kv: -kv[1]))
            for r in p]
