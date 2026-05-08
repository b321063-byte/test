from sentence_transformers import CrossEncoder
from pathlib import Path

save_path = Path("/app/app/open_source_models/cross_encoder_ms_marco_minilm_l6_v2_dir")
save_path.mkdir(parents=True, exist_ok=True)

model = CrossEncoder("cross-encoder/ms-marco-MiniLM-L-6-v2")
model.save(str(save_path))
print("CrossEncoder saved to", save_path)