"""
================================================================================
 shorts_es.py - Etapa 6b: version en ESPANOL de los Shorts (solo para TikTok)
================================================================================

 TikTok reparte los videos por la region de la cuenta (Europa): en ingles le
 llegaban sobre todo a noruegos que pasaban de largo en 3 segundos (analisis del
 2026-11-29). En espanol el mismo Short llega a Espana y Latinoamerica.

 Por cada Short del dia (shorts_maker.py):
   1. Gemini traduce el texto y el titular (espanol neutro, cifras iguales)
   2. Voz en espanol (edge-tts, gratis; si falla, Kokoro)
   3. Mismo montaje (visuales de datos + b-roll) con subtitulos en espanol
   4. short_es_N_YYYY-MM-DD.mp4 y, en el manifest del dia, "filename_es",
      "title_es" y "text_es" (shorts_queue.py los guarda; social_publisher.py
      publica en TikTok la version espanola)

 Si algo falla, ese Short se queda solo en ingles (TikTok publica el ingles).
================================================================================
"""

import asyncio
import json
import random
import shutil
import time
from pathlib import Path

import llm
import timeline as tl
from shorts_maker import (AUDIO_DIR, BROLL_DIR, INPUT_DIR, MUSIC_DIR, MUSIC_VOLUME, OUTPUT_DIR, SIZE, TODAY,
                          _load, short_jobs)

TEMP_DIR   = Path("data/tmp_shorts_es")
EDGE_VOICE = "es-ES-AlvaroNeural"
KOKORO_ES  = "em_alex"
CTA_ES     = "SÍGUEME PARA NOTICIAS\\NDE BOLSA CADA DÍA"

PROMPT = """Translate this YouTube Short about the stock market into natural, punchy SPANISH (neutral Spanish
that sounds good in Spain and Latin America). It will be read aloud by a voice, so:
- keep every number, price, percentage and ticker EXACTLY the same, but write them as a Spanish speaker would
  say them ("$61,583" -> "61.583 dólares", "7%" -> "un 7 %", "Q3" -> "el tercer trimestre");
- company names stay as they are (Nvidia, Tesla, AMD...); "insider" -> "directivo" when it means a company
  executive;
- the first sentence must hook in the first 2 seconds, like the original;
- similar length to the original (it must fit in under 60 seconds).
Also write the on-screen headline in Spanish: MAX 6 WORDS, punchy (e.g. "LA FED NO SALVA TU HIPOTECA") and write a TikTok caption in Spanish (max 120 characters,
no hashtags).

Return ONLY JSON: {{"text": "...", "hook": "...", "caption": "..."}}

HEADLINE: {hook}
TEXT: {text}"""


def traducir(job: dict) -> dict:
    out = llm.generate_json(PROMPT.format(hook=job["hook"], text=job["text"]), temperature=0.4)
    if not out.get("text") or not out.get("hook"):
        raise ValueError(f"traduccion incompleta: {str(out)[:200]}")
    return out


def voz(texto: str, out: Path) -> Path:
    try:
        import edge_tts
        mp3 = out.with_suffix(".mp3")
        asyncio.run(edge_tts.Communicate(text=texto, voice=EDGE_VOICE, rate="+8%").save(str(mp3)))
        tl.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(mp3), "-ar", "44100", "-ac", "1", str(out)])
        return out
    except Exception as e:  # sin red o edge caido: Kokoro en espanol
        print(f"   ! edge-tts fallo ({e}); uso Kokoro")
        import numpy as np
        import soundfile as sf
        from kokoro import KPipeline
        pipe = KPipeline(lang_code="e", repo_id="hexgrad/Kokoro-82M")
        audio = np.concatenate([a for _g, _p, a in pipe(texto, voice=KOKORO_ES, speed=1.05,
                                                         split_pattern=r"(?<=[.!?])\s+")])
        sf.write(str(out), audio, 24000)
        return out


def main() -> None:
    t0 = time.time()
    random.seed()
    print(f"\n=== SHORTS EN ESPANOL (TikTok) . {TODAY} ===\n")
    man_path = OUTPUT_DIR / f"shorts_manifest_{TODAY}.json"
    if not man_path.exists():
        print("   . no hay Shorts de hoy, salto la etapa")
        return
    manifest = json.loads(man_path.read_text(encoding="utf-8"))
    script = _load("script", INPUT_DIR)
    audio = _load("audio_manifest", AUDIO_DIR)
    broll = _load("broll_manifest", BROLL_DIR)
    clips = [INPUT_DIR / c["filename"] for s in broll.get("sections", []) for c in s.get("clips", [])
             if (INPUT_DIR / c["filename"]).exists()]
    jobs = short_jobs(script, audio)
    TEMP_DIR.mkdir(parents=True, exist_ok=True)

    hechos = 0
    for n, (sh, job) in enumerate(zip(manifest["shorts"], jobs), 1):
        tag = f"_es{n}"
        print(f"\n--- Short {n} en espanol: {job['title'][:60]} ---")
        try:
            es = traducir(job)
            voice = voz(es["text"], TEMP_DIR / f"voice{tag}.wav")
            words = tl.transcribe_words(voice, es["text"], language="es")
            total = tl.ffprobe_duration(voice)
            if total > 59.5:   # TikTok acepta mas, pero el Short tiene que seguir siendo corto
                cut = next((w["end"] + 0.25 for w in reversed(words)
                            if w["word"].endswith((".", "!", "?")) and 20 <= w["end"] <= 59), 59.0)
                corto = TEMP_DIR / f"voice{tag}_cut.wav"
                tl.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(voice), "-t", f"{cut:.2f}",
                        "-af", f"afade=t=out:st={max(0, cut - 0.3):.2f}:d=0.3", str(corto)])
                voice, words = corto, [w for w in words if w["end"] <= cut + 0.05]
                total = tl.ffprobe_duration(voice)
            planned = tl.plan_beats([{"start": 0.0, "end": total, "visuals": job["visuals"]}], words, total)
            track, seg_log = tl.build_video_track(planned, lambda t: list(clips), total, SIZE, TEMP_DIR, tag)
            mixed = tl.mix_music(voice, total, MUSIC_DIR, MUSIC_VOLUME, TEMP_DIR / f"mix{tag}.wav",
                                 tl.sfx_events(seg_log))
            subs = tl.build_short_captions(words, TEMP_DIR / f"subs{tag}.ass", hook=es["hook"], total=total,
                                           cta=CTA_ES)
            out = tl.render_final(track, mixed, subs, total, OUTPUT_DIR / f"short_es_{n}_{TODAY}.mp4",
                                  crf=20, vertical=True)
        except Exception as e:
            print(f"   ! Short {n} en espanol fallo (TikTok publicara el ingles): {e}")
            continue
        sh.update({"filename_es": out.name, "title_es": es["hook"], "text_es": es["text"],
                   "caption_es": es.get("caption", es["hook"])})
        hechos += 1
        print(f"   -> {out.name} ({total:.1f}s)")

    shutil.rmtree(TEMP_DIR, ignore_errors=True)
    man_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\n  Listo en {time.time() - t0:.1f}s: {hechos}/{len(manifest['shorts'])} Shorts en espanol")


if __name__ == "__main__":
    main()
