"""Voce narrante dei film SwipeTube con Qwen3-TTS, tutto in locale (la voce non esce dal PC).

  ~/.local/share/castvoice/clone-env-qwen/bin/python tube_voice.py <cartella-voce> <lavori.json>

<cartella-voce> è una voce salvata da CastVoice (sample.wav + meta.json con ref_text).
<lavori.json> è [{"text": "...", "out": "file.wav"}]. I file già pronti non si rifanno.
"""
import glob, json, os, sys

os.environ["HF_HUB_OFFLINE"] = "1"                  # il modello è già sul disco: niente rete

import soundfile as sf
import torch
from qwen_tts import Qwen3TTSModel

voice, jobs = sys.argv[1], json.load(open(sys.argv[2], encoding="utf8"))
jobs = [j for j in jobs if not os.path.isfile(j["out"])]
if jobs:
    ref_text = json.load(open(os.path.join(voice, "meta.json"), encoding="utf8"))["ref_text"]
    local = sorted(glob.glob(os.path.expanduser("~/.cache/huggingface/hub/models--Qwen--Qwen3-TTS-12Hz-1.7B-Base/snapshots/*")))[-1]
    model = Qwen3TTSModel.from_pretrained(local, device_map="cuda:0", dtype=torch.bfloat16)
    prompt = model.create_voice_clone_prompt(ref_audio=os.path.join(voice, "sample.wav"), ref_text=ref_text)
    for i, j in enumerate(jobs, 1):
        torch.manual_seed(j.get("seed", 2027 + i))
        wavs, rate = model.generate_voice_clone(text=j["text"], language="Italian", voice_clone_prompt=prompt)
        sf.write(j["out"] + ".part.wav", wavs[0], rate)
        os.replace(j["out"] + ".part.wav", j["out"])
        print(f"voce {i}/{len(jobs)}: {len(wavs[0]) / rate:.1f} s", flush=True)
