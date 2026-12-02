import io
import os
import re
import base64
import logging
import threading
import requests
import numpy as np
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple
from PIL import Image
from django.conf import settings

logger = logging.getLogger(__name__)

MATERIAL_CATEGORIES = [
    "Plastic",
    "Glass",
    "Metal",
    "Biodegradable",
    "Rubber",
]

AI_MODELS_DIR = Path(__file__).resolve().parent / "ai_models"
VISION_MODEL_PATH = AI_MODELS_DIR / "vision_model.onnx"
PROMPTS_EMBED_PATH = AI_MODELS_DIR / "waste_prompts.npz"
MOBILECLIP_VISION_URL = (
    "https://huggingface.co/plhery/mobileclip2-onnx/resolve/main/onnx/s0/vision_model.onnx"
)

_SESSION_LOCK = threading.Lock()
_VISION_SESSION = None
_PROMPT_CACHE: Optional[Tuple[np.ndarray, np.ndarray, np.ndarray]] = None

LABEL_MAP: Dict[str, str] = {
    "plastic": "Plastic",
    "glass": "Glass",
    "metal": "Metal",
    "wood": "Biodegradable",
    "cardboard": "Biodegradable",
    "paper": "Biodegradable",
    "biodegradable": "Biodegradable",
    "organic": "Biodegradable",
    "compost": "Biodegradable",
    "trash": "Biodegradable",
    "rubbish": "Biodegradable",
    "waste": "Biodegradable",
    "aluminium": "Metal",
    "aluminum": "Metal",
    "steel": "Metal",
    "iron": "Metal",
    "hdpe": "Plastic",
    "pet": "Plastic",
    "timber": "Biodegradable",
    "lumber": "Biodegradable",
    "log": "Biodegradable",
    "logs": "Biodegradable",
    "carton": "Biodegradable",
    "rubber": "Rubber",
    "tyre": "Rubber",
    "tire": "Rubber",
    "tires": "Rubber",
    "tyres": "Rubber",
    "wheel": "Rubber",
    "wheels": "Rubber",
    "hose": "Rubber",
    "hoses": "Rubber",
    "tube": "Rubber",
    "tubes": "Rubber",
    "tubing": "Rubber",
    "gasket": "Rubber",
    "foam": "Rubber",
    "barrel": "Plastic",
    "drum": "Plastic",
    "jerrycan": "Plastic",
}

IMAGENET_RULES: List[Tuple[re.Pattern, str]] = [
    (
        re.compile(
            r"\b(car wheel|tire|tyre|tires|tyres|rubber eraser|balloon|rubber|wheel|wheels|unicycle|mountain bike|moped|go[- ]?kart|disk brake|disc brake|plunger|hose|hoses|tube|tubes|tubing|gasket|seal|foam|insulation)\b",
            re.IGNORECASE,
        ),
        "Rubber",
    ),
    (
        re.compile(r"\b(barrel|drum|jerrycan|jerry can|water jug)\b", re.IGNORECASE),
        "Plastic",
    ),
    (
        re.compile(r"\b(water bottle|pop bottle|pill bottle|plastic bag|lotion|soap dispenser)\b", re.IGNORECASE),
        "Plastic",
    ),
    (
        re.compile(r"\b(beer bottle|wine bottle|vase|goblet|beer glass|shot glass|perfume|car mirror|sunglasses|loupe)\b", re.IGNORECASE),
        "Glass",
    ),
    (
        re.compile(r"\b(tin can|beer can|oil filter|hook|chain|nail|screw|hard disc|cd player|stove|radiator|safe|cannon|revolver|assault rifle|hammer|hatchet|cleaver|can opener)\b", re.IGNORECASE),
        "Metal",
    ),
    (
        re.compile(
            r"\b(carton|envelope|packet|book jacket|notebook|menu|paper towel|crossword|file|binder|crate|chest|wooden spoon|lumber|log|logs|timber|wood|wooden|cardboard|paper|ashcan|trash can|garbage|compost|banana|orange|apple|broccoli|mushroom|bolete|agaric|head cabbage|birdhouse|thatch|park bench|picket fence|worm fence)\b",
            re.IGNORECASE,
        ),
        "Biodegradable",
    ),
]

RUBBER_HINT = re.compile(
    r"\b(tire|tyre|tires|tyres|rubber|wheel|wheels|car wheel|disk brake|disc brake|plunger|hose|hoses|tube|tubes|tubing|gasket|foam|insulation)\b",
    re.IGNORECASE,
)

PLASTIC_HINT = re.compile(
    r"\b(barrel|drum|jerrycan|jerry can|water bottle|pop bottle|pill bottle|plastic bag|soap dispenser)\b",
    re.IGNORECASE,
)

BIO_HINT = re.compile(
    r"\b(wood|wooden|timber|lumber|log|logs|bark|cardboard|carton|paper|crate|pallet|pallets|compost|organic|leaf|leaves|grass|mushroom|bolete|agaric|birdhouse|thatch|worm fence|picket fence|park bench|chopping|firewood|sawdust)\b",
    re.IGNORECASE,
)

LOW_CONFIDENCE = 0.60


def normalize_label(raw: str) -> Optional[str]:
    cleaned = raw.strip().lower().replace("_", " ").replace("-", " ")
    if cleaned in LABEL_MAP:
        return LABEL_MAP[cleaned]

    for key, value in LABEL_MAP.items():
        if len(key) < 3:
            continue
        if re.search(rf"\b{re.escape(key)}\b", cleaned, re.IGNORECASE):
            return value

    for cat in MATERIAL_CATEGORIES:
        if cleaned == cat.lower():
            return cat

    for pattern, material in IMAGENET_RULES:
        if pattern.search(cleaned):
            return material

    return None


def boost_from_hint(raw: List[Dict[str, Any]], hint: re.Pattern, floor: float = 0.55) -> float:
    hits = [r["score"] for r in raw if hint.search(r["label"])]
    if not hits:
        return 0.0
    return max([floor] + hits)


def map_predictions(raw: List[Dict[str, Any]], model_id: str) -> Dict[str, Any]:
    by_material: Dict[str, float] = {}

    for item in raw:
        mat = normalize_label(item["label"])
        if not mat:
            continue
        score = float(item["score"])
        by_material[mat] = max(by_material.get(mat, 0.0), score)

    joined = " ".join([r["label"] for r in raw])

    if PLASTIC_HINT.search(joined):
        score = boost_from_hint(raw, PLASTIC_HINT, 0.60)
        by_material["Plastic"] = max(by_material.get("Plastic", 0.0), score)

    if RUBBER_HINT.search(joined):
        score = boost_from_hint(raw, RUBBER_HINT, 0.55)
        by_material["Rubber"] = max(by_material.get("Rubber", 0.0), score)

    if BIO_HINT.search(joined):
        score = boost_from_hint(raw, BIO_HINT, 0.72)
        by_material["Biodegradable"] = max(by_material.get("Biodegradable", 0.0), score)
        metal = by_material.get("Metal", 0.0)
        if 0 < metal < 0.9:
            by_material["Metal"] = min(metal, 0.30)
        plastic = by_material.get("Plastic", 0.0)
        if 0 < plastic < 0.9 and not PLASTIC_HINT.search(joined):
            by_material["Plastic"] = min(plastic, 0.25)

    if raw:
        top_raw = raw[0]
        top_mat = normalize_label(top_raw["label"])
        if top_mat and float(top_raw["score"]) >= 0.15:
            by_material[top_mat] = max(by_material.get(top_mat, 0.0), float(top_raw["score"]))

    if BIO_HINT.search(joined) and by_material.get("Biodegradable", 0.0) >= 0.4:
        by_material["Biodegradable"] = max(by_material.get("Biodegradable", 0.0), 0.70)

    ranked = [
        {"label": mat, "score": score, "pct": round(score * 100)}
        for mat, score in by_material.items()
    ]
    ranked.sort(key=lambda x: x["score"], reverse=True)

    unmapped = len(ranked) == 0
    if unmapped:
        return {
            "material": "Plastic",
            "recognized": False,
            "notWaste": True,
            "warning": "This image does not match EcoLoop's five industrial waste categories. Please upload a clearer material photo or select the category manually.",
            "confidence": 0.0,
            "confidencePct": 0,
            "alternatives": [],
            "rawLabels": raw[:6],
            "modelId": model_id,
            "lowConfidence": True,
        }

    top = ranked[0]
    return {
        "material": top["label"],
        "recognized": True,
        "notWaste": False,
        "confidence": top["score"],
        "confidencePct": top["pct"],
        "alternatives": ranked[1:4],
        "rawLabels": raw[:6],
        "modelId": model_id,
        "lowConfidence": top["score"] < LOW_CONFIDENCE,
    }


def prepare_image_bytes(image_bytes: bytes) -> bytes:
    """Downscale large images to max 768px JPEG (85% quality)."""
    try:
        img = Image.open(io.BytesIO(image_bytes))
        img = img.convert("RGB")
        img.thumbnail((768, 768), Image.Resampling.LANCZOS)
        out = io.BytesIO()
        img.save(out, format="JPEG", quality=85)
        return out.getvalue()
    except Exception:
        return image_bytes


def ensure_vision_model() -> Path:
    """Ensure the MobileCLIP2-S0 ONNX vision model is cached locally."""
    if VISION_MODEL_PATH.exists() and VISION_MODEL_PATH.stat().st_size > 1_000_000:
        return VISION_MODEL_PATH
    AI_MODELS_DIR.mkdir(parents=True, exist_ok=True)
    tmp_path = VISION_MODEL_PATH.with_suffix(".onnx.tmp")
    res = requests.get(MOBILECLIP_VISION_URL, stream=True, timeout=120)
    res.raise_for_status()
    with open(tmp_path, "wb") as handle:
        for chunk in res.iter_content(chunk_size=1024 * 1024):
            if chunk:
                handle.write(chunk)
    os.replace(tmp_path, VISION_MODEL_PATH)
    return VISION_MODEL_PATH


def _get_onnx_resources():
    global _VISION_SESSION, _PROMPT_CACHE
    if _VISION_SESSION is not None and _PROMPT_CACHE is not None:
        return _VISION_SESSION, _PROMPT_CACHE

    with _SESSION_LOCK:
        if _VISION_SESSION is None:
            import onnxruntime as ort

            model_path = ensure_vision_model()
            opts = ort.SessionOptions()
            opts.intra_op_num_threads = 2
            _VISION_SESSION = ort.InferenceSession(
                str(model_path), sess_options=opts, providers=["CPUExecutionProvider"]
            )
        if _PROMPT_CACHE is None:
            data = np.load(str(PROMPTS_EMBED_PATH), allow_pickle=False)
            _PROMPT_CACHE = (data["labels"], data["texts"], data["embeds"])
    return _VISION_SESSION, _PROMPT_CACHE


def _preprocess_clip_image(image_bytes: bytes) -> np.ndarray:
    img = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    w, h = img.size
    if w < h:
        nw, nh = 256, max(256, int(round(256 * h / max(w, 1))))
    else:
        nw, nh = max(256, int(round(256 * w / max(h, 1)))), 256
    img = img.resize((nw, nh), Image.Resampling.BICUBIC)
    left = (nw - 256) // 2
    top = (nh - 256) // 2
    img = img.crop((left, top, left + 256, top + 256))
    arr = np.asarray(img, dtype=np.float32) / 255.0
    return np.transpose(arr, (2, 0, 1))[None, ...]


def classify_with_mobileclip(image_bytes: bytes) -> Dict[str, Any]:
    """Run local zero-shot industrial waste classification with MobileCLIP2-S0 ONNX."""
    session, (labels, texts, text_embeds) = _get_onnx_resources()
    pixel_values = _preprocess_clip_image(image_bytes)
    img_emb = session.run(["image_embeds"], {"pixel_values": pixel_values})[0]
    norm = np.linalg.norm(img_emb, axis=-1, keepdims=True)
    img_emb = img_emb / np.maximum(norm, 1e-8)

    sims = (img_emb @ text_embeds.T)[0]
    all_cats = MATERIAL_CATEGORIES + ["NonWaste"]
    cat_sims: Dict[str, float] = {}
    for cat in all_cats:
        mask = labels == cat
        cat_sims[cat] = float(np.max(sims[mask]))

    vals = np.array([cat_sims[c] for c in all_cats], dtype=np.float32)
    exp = np.exp((vals - np.max(vals)) * 25.0)
    probs = exp / np.sum(exp)
    prob_by_cat = {cat: float(p) for cat, p in zip(all_cats, probs)}

    # Top raw prompt labels for explainability
    top_indices = np.argsort(sims)[::-1][:6]
    raw_labels = [
        {"label": str(texts[idx]), "score": round(float(sims[idx]), 4)}
        for idx in top_indices
    ]

    waste_ranked = sorted(
        [
            {
                "label": cat,
                "score": round(prob_by_cat[cat], 4),
                "pct": round(prob_by_cat[cat] * 100),
            }
            for cat in MATERIAL_CATEGORIES
        ],
        key=lambda x: x["score"],
        reverse=True,
    )

    non_waste_prob = prob_by_cat["NonWaste"]
    top_waste = waste_ranked[0]
    top_waste_cos = cat_sims[top_waste["label"]]
    non_waste_cos = cat_sims["NonWaste"]

    # Reject unrelated/random images when NonWaste clearly beats all waste categories
    # or when cosine similarity to every industrial waste prompt is too weak.
    is_not_waste = (
        non_waste_prob > top_waste["score"] and non_waste_cos >= top_waste_cos
    ) or top_waste_cos < 0.16

    if is_not_waste:
        return {
            "material": top_waste["label"],
            "recognized": False,
            "notWaste": True,
            "warning": (
                "This photo does not appear to show an industrial waste material "
                "(plastic, metal, glass, rubber, or wood/cardboard). "
                "Please upload a clearer photo of the material or select the category manually."
            ),
            "confidence": round(top_waste["score"], 4),
            "confidencePct": top_waste["pct"],
            "alternatives": waste_ranked[1:4],
            "rawLabels": raw_labels,
            "modelId": "mobileclip2-s0-onnx (zero-shot)",
            "lowConfidence": True,
        }

    return {
        "material": top_waste["label"],
        "recognized": True,
        "notWaste": False,
        "confidence": top_waste["score"],
        "confidencePct": top_waste["pct"],
        "alternatives": waste_ranked[1:4],
        "rawLabels": raw_labels,
        "modelId": "mobileclip2-s0-onnx (zero-shot)",
        "lowConfidence": top_waste["score"] < LOW_CONFIDENCE,
    }


def _classify_via_hf_api(prepared: bytes) -> Optional[Dict[str, Any]]:
    token = getattr(settings, "HF_TOKEN", "")
    if not token:
        return None
    model_id = getattr(settings, "HF_VIT_MODEL", "") or "google/vit-base-patch16-224"
    url = f"https://router.huggingface.co/hf-inference/models/{model_id}"
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "image/jpeg"}
    try:
        res = requests.post(url, headers=headers, data=prepared, timeout=20)
        if res.status_code == 200:
            json_data = res.json()
            if isinstance(json_data, list):
                raw = [
                    {"label": str(row.get("label", "")), "score": float(row.get("score", 0.0))}
                    for row in json_data
                    if "label" in row and "score" in row
                ]
                raw.sort(key=lambda x: x["score"], reverse=True)
                return map_predictions(raw, f"{model_id} (ImageNet → EcoLoop)")
    except Exception as exc:
        logger.warning("HF inference call failed: %s", exc)
    return None


def classify_image_bytes(image_bytes: bytes) -> Dict[str, Any]:
    """Classify waste material images using local MobileCLIP2-S0 ONNX, with HF fallback."""
    if PROMPTS_EMBED_PATH.exists():
        try:
            return classify_with_mobileclip(image_bytes)
        except Exception as exc:
            logger.warning("Local MobileCLIP2 classification failed, trying fallback: %s", exc)

    prepared = prepare_image_bytes(image_bytes)
    hf_result = _classify_via_hf_api(prepared)
    if hf_result is not None:
        return hf_result

    return {
        "material": "Plastic",
        "recognized": False,
        "notWaste": False,
        "warning": "Automated classification is temporarily unavailable. Please select the material category manually.",
        "confidence": 0.0,
        "confidencePct": 0,
        "alternatives": [],
        "rawLabels": [],
        "modelId": "manual-fallback",
        "lowConfidence": True,
    }
