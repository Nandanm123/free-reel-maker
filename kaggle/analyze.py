"""Shot planner for the reel engine. Runs on its own GPU inside the Kaggle notebook.

    python analyze.py analyze_in.json plan.json

Input: {"prompt", "theme", "n", "moves", "frames": [jpg paths of the optional reference video]}
Output: {"shots": [{"prompt", "move"}], "sound", "style_notes", "raw"}
Model: Qwen/Qwen2.5-VL-7B-Instruct (Apache-2.0), loaded 4-bit so it fits a 16 GB T4.
"""
import json
import re
import sys

import torch
from qwen_vl_utils import process_vision_info
from transformers import AutoProcessor, BitsAndBytesConfig, Qwen2_5_VLForConditionalGeneration

a = json.load(open(sys.argv[1]))
MID = "Qwen/Qwen2.5-VL-7B-Instruct"
model = Qwen2_5_VLForConditionalGeneration.from_pretrained(
    MID, device_map="cuda:0", torch_dtype=torch.float16,
    quantization_config=BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_compute_dtype=torch.float16, bnb_4bit_quant_type="nf4"))
proc = AutoProcessor.from_pretrained(MID, min_pixels=128 * 28 * 28, max_pixels=320 * 28 * 28)


def ask(content, n=400):
    msgs = [{"role": "user", "content": content}]
    text = proc.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True)
    images, videos = process_vision_info(msgs)
    inp = proc(text=[text], images=images, videos=videos, padding=True, return_tensors="pt").to("cuda:0")
    out = model.generate(**inp, max_new_tokens=n, do_sample=False)
    return proc.batch_decode(out[:, inp.input_ids.shape[1]:], skip_special_tokens=True)[0].strip()


style_notes = ""
if a.get("frames"):
    style_notes = ask([
        {"type": "video", "video": ["file://" + f for f in a["frames"]]},
        {"type": "text", "text": "These frames come from a short vertical reel. In under 70 words describe its visual style: "
                                 "colour palette, lighting, camera movement, framing, pacing and mood. No story, only style."}], 160)

req = (f"You plan shots for a {a['n']}-shot vertical 9:16 Instagram reel. Theme: {a['theme']}.\n"
       f"User request: {a['prompt']}\n"
       + (f"Copy this reference style: {style_notes}\n" if style_notes else "")
       + 'Return ONLY JSON: {"shots":[{"prompt":"one vivid image description, 25-45 words, subject first, no text or logos in the image",'
       + f'"move":"one of {", ".join(a["moves"])}"}}],"sound":"10-word description of background sound, no lyrics"}}. '
       + "The first shot must grab attention in under 2 seconds. Keep one consistent look across shots.")
raw = ask([{"type": "text", "text": req}], 700)
m = re.search(r"\{.*\}", raw, re.S)
plan = json.loads(m.group(0)) if m else {}
plan["style_notes"] = style_notes
plan["raw"] = raw[:2000]
json.dump(plan, open(sys.argv[2], "w"))
print("PLAN_OK")
