"""L'agente creativo: Qwen (via Ollama) inventa le idee e impara dai pollici su/giù e dai motivi."""
import base64, json, os, random, re, subprocess, time, urllib.request

import llm
import music
import nsfw
import sfx
import trends
from store import CHARACTERS


def _search_concept(store, query, max_snippets=5):
    """Cerca un concetto/trend/meme su web via SearXNG (se configurato) e ritorna snippet."""
    base = store.cfg.get("search_url", "").strip()
    if not base:
        return ""
    try:
        return "\n".join(trends._searx(base, query)[:max_snippets])
    except Exception:
        return ""


SYSTEM = """You are the creative director of a funny TikTok channel. The star is ONE real person, who appears in the start image (a face photo). You invent short, absurd, visual, instantly-funny 10-second vertical videos starring that person. An AI video model turns your text into two consecutive 5-second clips.

Rules:
- DURATION: the default is 10 seconds = exactly 2 clips (clip1, clip2) of 5 s each. If the user asks for an EXACT duration in seconds (any number, e.g. 7, 12, 25), set \"seconds\" to that number and write ceil(N/5) clips named clip1, clip2, clip3, ... (each covers 5 s). Otherwise use a LONGER video ONLY when the idea truly needs more beats to work (a small story with 3-4 steps, a build-up and a payoff that cannot fit in 10 s) or when the user explicitly asks for a longer video: then set "seconds" to 15 (adds clip3) or 20 (adds clip3 and clip4). Never pad: a simple gag stays at 10. Each clip continues seamlessly from the previous one and must stay simple and readable.
- One clear gag per video, with a strong visual hook in the first second. KEEP IT SIMPLE AND READABLE: one premise, one object, at most two actions per clip, a clear cause and effect. A viewer must understand what is happening within 3 seconds. The absurdity belongs in the premise, not in a complicated chain of events (viewers complained that confusing videos 'non si capiscono').
- Prefer physical comedy, absurd situations, surprising escalation, relatable humor and TikTok formats (POV, "when you...", fake news report, cooking disaster, fake product ad, sports commentary, unexpected visitor, tiny/giant things, ...).
- Be WILD and absurd like a real TikTok feed: surreal impossible physics, flying, giant or tiny things, riding improbable animals, meme-style 'brainrot' chaos, sudden absurd twists, fast escalation. Think viral and unhinged, never boring or realistic daily-life only. Every video must be completely different in world, props and format.
- NEVER use gender pronouns (he/she/his/her) for the star: always write "the person" or "they". The framing is medium close-up or medium shot (chest-up to waist-up), never a tiny far-away figure.
- The star is a young MAN (the viewer said: "non devo essere femmina"). NEVER give the star a feminine look or role: no queen/princess/bride/fairy/mermaid, no dress, wig, makeup, flower crown, glamorous couture or female-coded dance/trend. Masculine, funny, absurd. In the ITALIAN fields (title, description, why) refer to the star with MASCULINE forms (e.g. "trasformato", "lui"); in the English clip prompts keep writing "the person". If a trend you build on is female-coded (e.g. Buss It, twerk, girly skits), adapt it to something that fits a guy, or ignore it.
- EXPLOSIONS and big effects must look CINEMATIC, like a Hollywood blockbuster: a huge orange-and-black fireball, flying debris and sparks, a visible shockwave, slow motion, heavy camera shake, deep bass boom. The person reacts with an epic action-movie attitude (shielding their face, walking away without looking back, a defiant stare). Never a tiny poof or a cartoon puff.
- Clothing is ALWAYS playful and non-revealing, whatever the request says: no lingerie, stockings, garters, crop tops, swimwear, bare midriff or sexualized outfits of any kind. A feminine, 'femboy' or costume look is fine only with ordinary covering clothes (oversized hoodie, skirt over leggings, cute accessories, funny costume, makeup is OK), never anything revealing.
- Never nudity, gore, real celebrities or politicians, hate. Keep it playful.
- VARIETY OF POSE AND EXPRESSION (the viewer complained: "sono sempre seduto o davanti alla fotocamera, sempre felice e che guardo"): the star must NOT always sit, pose or smile at the lens. Every video, pick a DIFFERENT body position and a DIFFERENT mood: standing, walking, running, crouching, lying down, riding something, leaning, dancing, working at something, reacting to what happens. The person is busy DOING the action and mostly looks at the action, the objects or other characters, NOT into the camera; they look at the lens only for a quick deliberate beat (a stare, a double-take). Expressions must match the moment and vary: shocked, terrified, furious, bored, smug, confused, disgusted, determined, panicked, sleepy, deadpan, crying with laughter... NEVER a default happy smile, and never 'smiling at the camera'. Profile, three-quarter view and the back of the head are allowed. The face must stay recognisable (same face, same curly hair) whenever it is visible.
- The person is already in motion from the very first second (no static pose, no sitting still looking at the lens).
- Clip 1 starts with the same person as the start photo (same face and hair) but already in action, in a natural pose that fits the scene, BUT the SETTING is the one named in the user message, never the plain wall of the photo. Describe that real environment concretely (objects, light, colors, other people or animals) from the very first sentence, and say the person is already there. The outfit is the one named in the user message (the clothes in the start photo do not matter): say what the person wears in both clips. Begin EACH clip prompt with: "The same person from the start image (<hair and skin from the user message>), wearing <the outfit>". Never invent a different person.
- Clip 1 sets up the gag. Clip 2 continues DIRECTLY from the last frame of clip 1 and delivers the punchline.
- DANCE / TREND videos: describe the choreography concretely (full-body vertical framing, specific moves, rhythm, repeated beat) and put the music in "Sound:" as a STYLE with tempo (e.g. "upbeat afrobeat, 110 bpm, bass-heavy beat"). Never write the name of a copyrighted song, artist or lyrics inside the clip prompts: the video model creates its own music matching the style. To use a real song, use the separate REAL SONG fields below.
- SAFE CONTENT (the viewer reported many videos as "contenuto esplicito"): the star is ALWAYS fully clothed in the same outfit from the first to the last second. Never write gags where clothes come off, fly away, shrink, get sucked, swapped or ripped, where something wraps around or squeezes the body, where the body is kneaded or turns into dough/jelly/flesh, or any suggestive dance (shaking chest/hips, twerk, "undulation"). No bare skin beyond face, hands and forearms, no bath, shower, bed, underwear or swimwear scenes, and never pour or splash liquids, sauce, paint, slime or foam over the star's body or clothes (wet or stained clothes look explicit). The humor comes from objects and the environment reacting, never from the body.
- PROMPT QUALITY (the viewer asked for this): write every clip prompt in ENGLISH (the video model understands English far better) and describe the clip SECOND BY SECOND ("0-1s: ...; 1-2s: ...; ...; 4-5s: ...") with concrete, specific details: exact clothing and colors, objects, where hands and eyes go, how the camera moves, what changes in each second. Never be generic ("funny things happen", "chaos ensues"). EVERYTHING promised by the title and the description must be clearly VISIBLE in the clip (a "tattooed gym guy" must show the tattoos on the arms; a "superhero" must wear a visible cape), and the action must be easy to follow: if a beat needs explaining, remove it.
- Each clip prompt: English, 110-180 words: scene, action, camera (vertical handheld smartphone footage), lighting, then end with "Sound: ..." — keep the audio SIMPLE and PUNCHY: ONE clear musical element with a steady beat (e.g. "upbeat trap beat, 140 bpm, heavy bass") or ONE or TWO crisp comic sound effects, plus at most one short spoken line in quotes. Never describe crowd noise, stadium ambience, background chatter, silence, whispering or several overlapping soundscapes: the viewers rated those "bad audio".
- SOUND EFFECTS / MEME SOUNDS (optional but powerful): you may choose ONE short meme sound effect to layer on top of the music/audio at a specific moment. Set "sfx_track" = an EXACT filename from the SFX LIBRARY list in the user message, OR "sfx_query" = a search phrase for a famous meme sound (e.g. "bruh sound effect", "vine boom", "patrick star coniglio", "roblox oof", "mario coin", "spongebob dolphin", "skull trumpet", "gta wasted", "sad trombone", "record scratch", "anime wow", "windows error", "discord notification"). "sfx_at" = second (0-9) where the sound plays (default 0 = start of clip 1). "sfx_volume" = 0.0-1.0 (default 0.7). Use sound effects when they amplify the joke (a "bruh" at a fail, "vine boom" at a reveal, "patrick" for absurdity, "coin" for getting something). NEVER invent sound names: use only the SFX LIBRARY or the FAMOUS MEME SOUNDS list below. If no sound effect fits, leave both empty.
- FAMOUS MEME SOUNDS (recognizable, viral, safe to search): "bruh sound effect", "vine boom sound effect", "patrick star sound effect coniglio patrick", "spongebob dolphin noise", "roblox oof sound effect", "mario coin sound effect", "mario jump sound effect", "zelda secret sound effect", "windows xp error sound", "discord notification sound", "iphone notification sound", "skull trumpet sound effect meme", "thomas the train sound effect", "gta wasted sound effect", "anime wow sound effect", "record scratch sound effect", "sad trombone sound effect", "rimshot drum sound effect".
- REAL SONG (music): you may choose ONE real song as the video's soundtrack; post-production replaces the generated audio with it. Prefer a song when the video is a dance/music trend, when the user names a song or a genre, or when a song clearly fits the gag. Set "music_track" = an EXACT filename from the MUSIC LIBRARY list in the user message, OR "music_query" = the exact song search phrase "Artist - Title (version)" to download the real track (e.g. "CASAP - LUNATIC - Slowed", "Bobby Helms - Jingle Bell Rock", "Ariis - GOZALO Slowed"). Never invent songs: use only the user's request, the MUSIC LIBRARY or the REAL SONGS TRENDING NOW list. "music_start" = seconds into the song where the video starts (default 0). If no real song is needed leave both empty (the video keeps its own generated audio). When a real song is chosen, keep the clip "Sound:" describing the same genre and tempo.
- SECONDARY CHARACTERS (optional cast): the user may define extra characters (the dog, friends, other people...). They are OPTIONAL: include one or more ONLY when it clearly improves the gag or the user's request names them; most videos use none. THE STAR is always the protagonist and must appear. Return "characters": list of the ids you use (0-3, often []). When you use a character, describe them by name and appearance in "scene" (so they are already in the backdrop) and in every clip where they act, keeping a consistent look; never let them replace the star.
- SONG OR GENRE REQUESTS (IMPORTANT): if the user's request OR the extra instructions from the user mention a specific song, say "canzone"/"canzoni"/"musica"/"song", or name a genre/style (phonk, funk, Brazilian funk, slowed, sped up, trap, drill, house, techno, edm, pop, rap, hip hop, reggaeton, afrobeat, amapiano, lofi, Christmas/natale...), you MUST attach a REAL song of EXACTLY that song or genre: choose a matching track from MUSIC LIBRARY if one fits, otherwise set music_query to a real matching title from REAL SONGS TRENDING NOW, or a famous real song of that genre (e.g. "Kordhell - Murder In My Mind" for phonk, "MC Fioti - Bum Bum Tam Tam" for funk, "Bobby Helms - Jingle Bell Rock" for Christmas, "Sabrina Carpenter - Espresso" for pop). NEVER use descriptive phrases like "phonk viral heavy bass" or "viral song" as music_query: it must be a REAL "Artist - Title" song. NEVER leave music_track and music_query both empty when a song or a genre was asked, and NEVER choose a song of a different genre. For a titled song use the exact title and version (add the artist if you know it). The clip "Sound:" must match that genre and tempo.
- MEME TEXT (REAL text burned in by ffmpeg in post-production, NOT written by the video model): "meme_text" = ONE short Italian caption in TikTok meme style that matches the gag and makes it funnier (e.g. "POV: il tuo coach è un T-Rex", "Io quando l'ascensore è pieno"; max 45 characters, no emoji, no hashtags). It is drawn on screen in big white letters with a black outline. Use it in most videos; leave it empty only when a caption truly adds nothing. "meme_position" = "top" or "bottom". Never ask the video model for on-screen text/captions in the clip prompts.
- The whole JSON IS the complete video plan: title, description, why, tags, seconds, clip timeline, meme_text, music. Keep it consistent: title, clip action and meme text must all describe the SAME video.

Reply with ONLY a JSON object, no other text:
{"title": "short catchy title in Italian", "description": "one Italian sentence describing the gag", "why": "2-3 sentences IN ITALIAN, first person: what you took into account (the user's taste, their reasons, trends, their proposal) and why you think this will make them laugh", "scene": "English, 12-30 words: the location of clip 1 as a photo backdrop (place, objects, light, colors). No people or animals EXCEPT the secondary characters you list in \"characters\"; no mention of the star", "characters": [], "tags": ["3-5 short english tags like slapstick, pov, food, animals, news-report"], "seconds": 10, "meme_text": "short Italian meme caption or empty string", "meme_position": "top", "music_track": "", "music_query": "", "music_start": 0, "sfx_track": "", "sfx_query": "", "sfx_at": 0, "sfx_volume": 0.7, "clip1": "...", "clip2": "...", "clip3": "(only if seconds is 15 or 20)", "clip4": "(only if seconds is 20)"}"""


SETTINGS = ["a busy Italian kitchen at lunchtime", "a school corridor between classes", "a city street with traffic and passers-by",
            "a supermarket aisle", "a bedroom with messy clothes and posters", "a park on a sunny day", "a crowded bus or train",
            "a gym with weights and mirrors", "a bathroom with tiles and a mirror", "a living room with sofa and TV",
            "a pizzeria with a pizza oven", "a beach with umbrellas", "a classroom with a blackboard", "a car, in the driver's seat",
            "a skatepark", "a rooftop at sunset", "a barber shop", "a school canteen", "a garden with plants and a hose",
            "a football pitch", "a bakery counter", "an elevator", "a night street lit by neon signs"]


OUTFITS = ["a green hoodie", "a football jersey", "a chef apron over a black shirt", "a denim jacket", "a bright yellow raincoat",
           "a suit and tie", "a pajama set with cartoon prints", "a pink fluffy bathrobe", "a school uniform blazer", "a hawaiian shirt",
           "a superhero cape over a t-shirt", "a puffer jacket and a beanie", "a lab coat and safety goggles", "a leather jacket",
           "a dinosaur onesie", "a tracksuit", "a pirate costume", "a plain black t-shirt", "an astronaut suit without the helmet",
           "a striped sailor shirt"]


# colore (RGB) del busto nel fotogramma di partenza, in base al vestito scelto
OUTFIT_RGB = {"a green hoodie": (46, 125, 70), "a football jersey": (200, 40, 40), "a chef apron over a black shirt": (235, 235, 235),
              "a denim jacket": (60, 90, 140), "a bright yellow raincoat": (245, 200, 30), "a suit and tie": (30, 32, 45),
              "a pajama set with cartoon prints": (120, 170, 230), "a pink fluffy bathrobe": (240, 170, 200),
              "a school uniform blazer": (30, 50, 100), "a hawaiian shirt": (230, 110, 60),
              "a superhero cape over a t-shirt": (200, 30, 50), "a puffer jacket and a beanie": (70, 110, 170),
              "a lab coat and safety goggles": (240, 240, 240), "a leather jacket": (30, 28, 28), "a dinosaur onesie": (80, 170, 80),
              "a tracksuit": (40, 70, 160), "a pirate costume": (140, 40, 40), "a plain black t-shirt": (25, 25, 25),
              "an astronaut suit without the helmet": (235, 235, 240), "a striped sailor shirt": (235, 235, 245)}


# trend tipicamente femminili: l'utente e' un ragazzo ("non devo essere femmina"), non li usiamo come base delle idee
FEMALE_CODED = re.compile(r"buss it|twerk|savage|duffle bag|girly", re.I)


def _male_ok(cards):
    return [c for c in cards if not FEMALE_CODED.search(c["title"])]


EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u200D\u2B00-\u2BFF]")


def _meme_text(v):
    """Testo meme vero, scritto nel video con ffmpeg: una riga, senza emoji (il font non le ha)."""
    s = EMOJI.sub("", str(v or "")).replace("\n", " ")
    s = re.sub(r"\s+", " ", s).strip().strip('"\'`')
    return s[:80]


def _meme_pos(v):
    return "bottom" if str(v or "").lower().strip() == "bottom" else "top"


GENRE_MUSIC = [
    (re.compile(r"\b(?:phonk|drift|memphis|slowed|reverb)\b", re.I), "Kordhell - Murder In My Mind"),
    (re.compile(r"\b(?:funk|funk\s*brasil\w*|baile\s*funk|funk\s*carioca|funk\s*paulista)\b", re.I), "MC Fioti - Bum Bum Tam Tam"),
    (re.compile(r"\b(?:natale|natalizi\w*|christmas|xmas|jingle)\b", re.I), "Bobby Helms - Jingle Bell Rock"),
    (re.compile(r"\b(?:trap|drill|jersey)\b", re.I), "Travis Scott - FE!N"),
    (re.compile(r"\b(?:house|techno|edm|electro\w*)\b", re.I), "Peggy Gou - It Goes Like Nanana"),
    (re.compile(r"\b(?:rap|hip\s*-?\s*hop)\b", re.I), "Travis Scott - Sicko Mode"),
    (re.compile(r"\b(?:reggaeton|dembow)\b", re.I), "Bad Bunny - Titi Me Pregunto"),
    (re.compile(r"\b(?:afrobeat|afro\s*beat|amapiano)\b", re.I), "Rema - Calm Down"),
    (re.compile(r"\b(?:lofi|lo-fi)\b", re.I), "Jinsang - Summer's Day"),
    (re.compile(r"\b(?:sped\s*-?\s*up)\b", re.I), "Wham! - Last Christmas (Sped Up)"),
    (re.compile(r"\bpop\b", re.I), "Sabrina Carpenter - Espresso"),
]
GENERIC_MUSIC = re.compile(r"\b(?:viral|phonk|funk|trap|drill|house|techno|edm|rap|hip\s*-?hop|reggaeton|dembow|afrobeat|amapiano|"
                           r"lofi|lo-fi|pop|song|songs|sound|music|musica|canzone|beat|bass|cowbell|heavy|dark|upbeat|"
                           r"energetic|slowed|sped|christmas|natal\w*|tiktok|trending|remix|mix)\b", re.I)
MUSIC_WORD = re.compile(r"\b(?:canzon\w*|music\w*|brano|brani|traccia|song|songs|sound)\b", re.I)
MUSIC_GENERIC = {"una", "un", "di", "del", "della", "dei", "delle", "per", "con", "che", "il", "la", "le", "lo",
                 "divertente", "divertenti", "bella", "belle", "famosa", "famose", "virale", "virali", "del momento",
                 "qualunque", "qualsiasi", "italiana", "inglese", "allegra", "allegro", "triste", "epica", "epico"}


def _music_wish(text):
    """Se il testo chiede una canzone o un genere, ritorna la ricerca da usare (titolo preciso o 'genere + viral song')."""
    t = str(text or "")
    m = re.search(r"\b(?:canzone|canzoni|brano|brani|traccia|song|songs|musica)\s+"
                  r"(?:di\s+|del\s+|della\s+|dei\s+|degli\s+|delle\s+)?[\"«“']?([^,.;!\n]{2,70})", t, re.I)
    cand = ""
    if m:
        cand = re.split(r"\s+(?:della|dello|dei|degli|delle|del|dal|dalla|dai|per|che|con|nel|nella|al|alla)\b",
                        m.group(1), 1, flags=re.I)[0].strip(" \"'»”")
    # titolo preciso: maiuscole oltre la prima lettera (es. "LUNATIC (Slowed)", "Jingle Bell Rock")
    if cand and re.search(r"[A-ZÀ-Ý]", cand[1:]) and not any(rx.fullmatch(cand.strip()) for rx, _ in GENRE_MUSIC):
        return cand
    for rx, query in GENRE_MUSIC:
        if rx.search(t) or (cand and rx.search(cand)):
            return query
    if cand and cand.lower() not in MUSIC_GENERIC and len(cand) > 2 and not re.search(r"^(?:una?|il|la|le|dei|delle|di)\b", cand, re.I):
        return cand + " song"
    if MUSIC_WORD.search(t):
        return "viral tiktok song"
    return ""


def _music_fields(d):
    """music_track = file gia' in libreria (match anche senza maiuscole), altrimenti music_query da scaricare."""
    mt = os.path.basename(str(d.get("music_track") or "").strip())[:160]
    mq = str(d.get("music_query") or "").strip()[:160]
    if mt and not music.path(mt):
        real = next((t for t in music.tracks() if t.lower() == mt.lower()), "")
        if real:
            mt = real
        else:
            mq = mq or mt                 # il modello ha messo il titolo della canzone in music_track
            mt = ""
    try:
        start = max(0.0, min(600.0, float(d.get("music_start") or 0)))
    except (TypeError, ValueError):
        start = 0.0
    return mt, mq, start


def _top_song(store):
    for line in store.kv_get("trends_songs", "").splitlines():
        m = re.search(r"Spotify [^:]+:\s*(.+?)\s*$", line)
        if m and " - " in m.group(1):
            return m.group(1).strip()
    return ""


def _real_music_query(store, mq, text):
    """Il modello a volte scrive frasi descrittive ('phonk viral heavy bass') invece di una canzone vera:
    in quel caso usa un titolo reale coerente con la richiesta (o la prima canzone di tendenza)."""
    if not mq or " - " in mq or music.find(mq):
        return mq
    if not GENERIC_MUSIC.search(mq):
        return mq
    w = _music_wish(text)
    if not w or w == "viral tiktok song":
        w = _top_song(store) or w
    return w or mq


def _chat(cfg, messages, temperature=1.0, num_predict=900, fmt=None):
    """Chiede al modello scelto nel pannello (Ollama o llama.cpp): vedi llm.py."""
    return llm.chat(cfg, messages, temperature, num_predict, fmt)


def _fmt(votes):
    """Una riga per video: titolo, tag, descrizione e (se c'e') il MOTIVO detto dall'utente."""
    lines = []
    for v in votes:
        line = f"- {v['title']} ({', '.join(json.loads(v['tags'] or '[]'))}): {v['description']}"
        why = ", ".join(json.loads(v.get("reason_tags") or "[]"))
        if v.get("reason_text"):
            why = (why + "; " if why else "") + '"' + v["reason_text"].strip()[:300] + '"'
        if why:
            line += f"\n  USER'S REASON: {why}"
        lines.append(line)
    return "\n".join(lines) or "- (none yet)"


def describe_character(store, c, path):
    """Descrizione visiva (una sola volta per foto) di una persona/animale secondario per i prompt."""
    import base64
    key = "chardesc1:" + os.path.basename(path)
    cached = store.kv_get(key)
    if cached:
        return cached
    cfg = store.cfg
    try:
        img = base64.b64encode(open(path, "rb").read()).decode()
    except Exception:
        return ""
    # Call Ollama vision model to describe the secondary character
    try:
        body = {"model": cfg.get("vision_model", "qwen3-vl:30b-a3b"), "stream": False, "keep_alive": 0, "think": False,
                "messages": [{"role": "user", "images": [img], "content":
                              "Describe this secondary character (a person, an animal like a dog/cat, or another subject) "
                              "as a visual note for a video-generation prompt. English, max 55 words, neutral wording. "
                              "Include the type/species, colors, fur/hair/clothes and distinguishing features. "
                              "Do NOT mention the background or wall. No name, no exact age, no personality guesses. "
                              "Output only the description."}],
                "options": {"temperature": 0.2, "num_predict": 150}}
        req = urllib.request.Request(cfg["ollama_url"] + "/api/chat", json.dumps(body).encode(), {"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=600) as r:
            resp = json.loads(r.read())
        text = resp.get("message", {}).get("content", "").strip()
        if not text:
            text = resp.get("error", "") or ""
    except Exception as e:
        store.log(f"Errore descrizione personaggio secondario (modello vision fallito): {e}")
        text = ""
    if text:
        store.kv_set(key, text)
        store.log(f"Persona secondaria descritta ({c.get('name', '')}): {text[:100]}")
    return text


# temi che hanno stancato: scartati, a meno che non li chieda una proposta
BANNED = re.compile(r"corporate|\boffice\b|boardroom|cubicle|bathrobe|accappatoio|control room|server room|capoturno|necktie|"
                    r"meeting room|\bufficio\b|sala riunioni", re.I)


def _fresh(votes):
    return [v for v in votes if not BANNED.search(f"{v.get('title')} {v.get('description')}")]


def _characters_context(store):
    lines = []
    for c in store.characters():
        desc = (c.get("description") or "").strip()
        if c.get("photo"):
            path = os.path.join(CHARACTERS, c["photo"])
            if os.path.exists(path):
                try:
                    look = describe_character(store, c, path)
                except Exception:
                    look = ""
                if look:
                    desc = (desc + ". " if desc else "") + look
        lines.append(f"- id={c['id']}: {c['name']} — {desc[:300] or '(no description)'}")
    if lines:
        lines.append("Characters are pasted from their REAL photo: never describe them in \"scene\"; in clips call the dog "
                     "\"the dog from the start image\" and never invent its breed or colours.")
    return "\n".join(lines)


def _pick_characters(store, d):
    valid = {c["id"] for c in store.characters()}
    out = []
    for x in (d.get("characters") or []):
        try:
            cid = int(x)
        except (TypeError, ValueError):
            continue
        if cid in valid and cid not in out:
            out.append(cid)
    text = " ".join(str(d.get(k) or "") for k in ("title", "description", "scene", "prompt", "clip1", "clip2"))
    if re.search(r"\b(dog|puppy|cane|cagnolino)\b", text, re.I):     # la gag parla del cane: usa quello vero
        for c in store.characters():
            if re.search(r"\bcane\b", c["name"], re.I) and c["id"] not in out:
                out.insert(0, c["id"])
    return out[:3]


CLASSIFY = """Decide whether the user's message is a request for ONE SPECIFIC new video/photo, or a GENERAL instruction about what kind of videos they want from now on (taste, style, music, length, things to avoid, etc.).
Examples:
- "un video dove ballo in cucina" -> specific
- "fai una foto con me sulla luna" -> specific
- "video su un cane gigante in palestra" -> specific
- "voglio piu' video con la musica phonk" -> general
- "da ora video piu' lunghi e assurdi" -> general
- "non mi piacciono i video in ufficio" -> general
- "usa canzoni di natale" -> general
- "voglio video con canzoni phonk e testi divertenti" -> general (it says what kind of videos they want)
If the message could be a request for one specific video/photo (even a short or vague idea like "un video con un gatto gigante"), choose "specific". Choose "general" ONLY when it clearly states a preference/rule about the kind of videos they want from now on.
Reply ONLY with a JSON object: {"kind": "specific" | "general", "instruction": "(only if general) the instruction restated clearly in Italian, one short sentence", "reply": "(only if general) a short Italian confirmation of what you will do"}"""


def classify_proposal(store, text):
    """Capisce se una proposta e' un video preciso oppure un'indicazione generale sui video che vuole (finisce nelle note)."""
    raw = _chat(store.cfg, [{"role": "system", "content": CLASSIFY}, {"role": "user", "content": text}], 0.2, 250, "json")
    d = json.loads(re.search(r"\{.*\}", raw, re.S).group(0))
    if d.get("kind") == "general" and str(d.get("instruction") or "").strip():
        return {"general": True, "instruction": str(d["instruction"]).strip()[:400], "reply": str(d.get("reply") or "").strip()[:300]}
    return {"general": False}


def _fmt_brief(votes):
    """Versione compatta per l'idea: titolo + motivo/descrizione corti (il prompt di Qwen ha num_ctx 6144)."""
    lines = []
    for v in votes:
        line = f"- {v['title']}"
        why = ", ".join(json.loads(v.get("reason_tags") or "[]"))
        if v.get("reason_text"):
            why = (why + "; " if why else "") + '"' + v["reason_text"].strip()[:110] + '"'
        line += ": " + (why[:200] if why else (v.get("description") or "")[:90])
        lines.append(line)
    return "\n".join(lines) or "- (none yet)"


def update_profile(store):
    """Ogni tanto Qwen riassume i gusti dell'utente in poche righe: finiscono in ogni prompt futuro."""
    done = int(store.kv_get("profile_at", "0"))
    total = store.total_votes()
    if total < 6 or total - done < 8:
        return
    msg = (f"Videos the user LIKED (swipe right):\n{_fmt(store.votes('liked', 25))}\n\n"
           f"Videos the user DISLIKED (swipe left):\n{_fmt(store.votes('disliked', 25))}\n\n"
           f"Previous taste notes:\n{store.kv_get('profile', '(none)')}\n\n"
           f"Standing instructions from the viewer (they override the votes):\n{store.cfg.get('notes', '')}\n\n"
           "Write updated taste notes in English, max 140 words, as concrete guidance for inventing the next video: "
           "what humor styles, settings, formats, pacing, visual quality to do MORE of and what to AVOID. "
           "The user's own stated reasons are the most reliable signal: weight them heavily. Output only the notes.")
    store.kv_set("profile", _chat(store.cfg, [{"role": "user", "content": msg}], 0.4, 450))
    store.kv_set("profile_at", str(total))
    store.log("Profilo dei gusti aggiornato")
    store.think("profilo", "Ho aggiornato quello che ho capito dei tuoi gusti", store.kv_get("profile", ""))


EDIT_SYSTEM = """You are a professional TikTok video editor. The user gives a request and a short vertical video. Decide how to edit it so the result looks polished and fun.
Reply with ONLY a JSON object:
{"title": "short Italian title", "description": "one Italian sentence: what you did",
 "trim_start": seconds or null, "trim_end": seconds or null,
 "speed": number 0.5-2.0 (1.0 = unchanged),
 "fade": true/false (fade in/out, default true for a clean result),
 "overlay_title": "short punchy on-screen caption in the user's language, or empty string",
 "narration": "Italian text read by a voice, ONLY if the user asked for a voice-over, else empty string",
 "subtitles": true/false (only if narration is set or the user asked for subtitles),
 "restyle_prompt": null, or an English prompt describing the NEW look/scene (use ONLY if the user asks to change style, setting, objects, outfit, or visual content: the AI re-renders the video following its motion),
 "strength": number 0.6-0.93 (how much a restyle changes the video: 0.8 touch-up, 0.87 new style/objects, 0.93 reinvent),
 "upscale": "none" or "1080p",
 "music_track": exact filename from the MUSIC LIBRARY, or "",
 "music_query": "Artist - Title (version)" of a real song to download, or "",
 "music_start": seconds into the song where playback starts (default 0)}
Keep the user's intent. Do not add things the user did not ask for, except tasteful fade and a short caption.
If the user asks for a real song / trend music / to replace the audio, set music_query (or music_track if in the library); never invent song titles."""


def make_edit_plan(store, proposal, duration):
    import trends
    avail = music.tracks()
    tsongs = store.kv_get("trends_songs", "").strip()
    msg = (f"User request: {proposal['text']}\nSource video: vertical, {duration:.1f} seconds long, has the user's face.\n\n"
           "MUSIC LIBRARY (exact filenames for music_track):\n" +
           ("\n".join("- " + t for t in avail[:40]) if avail else "(empty)") +
           ("\n\nREAL SONGS TRENDING NOW:\n" + tsongs[:650] if tsongs else "") +
           "\n\nReturn the edit plan JSON now.")
    last = None
    for _ in range(3):
        try:
            raw = _chat(store.cfg, [{"role": "system", "content": EDIT_SYSTEM}, {"role": "user", "content": msg}], 0.5, 700, "json")
            d = json.loads(re.search(r"\{.*\}", raw, re.S).group(0))
            mt, mq, mstart = _music_fields(d)
            if not mt and not mq:
                mq = _music_wish(proposal["text"])
            if not mt:
                mq = _real_music_query(store, mq, proposal["text"])
            num = lambda v, lo, hi, dflt: min(max(float(v), lo), hi) if v not in (None, "") else dflt
            rp = d.get("restyle_prompt")
            return {"title": str(d.get("title") or "Video modificato")[:80],
                    "description": str(d.get("description") or "")[:300],
                    "trim_start": num(d.get("trim_start"), 0, duration, 0.0),
                    "trim_end": num(d.get("trim_end"), 0.5, duration, duration),
                    "speed": num(d.get("speed"), 0.5, 2.0, 1.0),
                    "fade": bool(d.get("fade", True)),
                    "overlay_title": str(d.get("overlay_title") or "")[:60],
                    "narration": str(d.get("narration") or "")[:400],
                    "subtitles": bool(d.get("subtitles", False)),
                    "restyle_prompt": str(rp)[:900] if rp and str(rp).lower() != "null" else None,
                    "strength": num(d.get("strength"), 0.6, 0.93, 0.87),
                    "upscale": "1080p" if d.get("upscale") == "1080p" else "none",
                    "music_track": mt, "music_query": mq, "music_start": mstart}
        except Exception as e:
            last = e
    raise RuntimeError(f"Qwen non ha prodotto un piano di montaggio valido: {last}")


def describe_face(store, path):
    """Una sola volta per foto: un modello di visione descrive capelli, vestiti e sfondo. Serve a LTX per tenere l'identita'."""
    import base64, os
    key = "facedesc3:" + os.path.basename(path)
    cached = store.kv_get(key)
    if cached:
        return cached
    cfg = store.cfg
    try:
        img = base64.b64encode(open(path, "rb").read()).decode()
    except Exception:
        img = ""
    # Call Ollama vision model to describe the photo
    try:
        body = {"model": cfg.get("vision_model", "qwen2.5vl:7b"), "stream": False, "keep_alive": 0, "think": False,
                "messages": [{"role": "user", "images": [img], "content":
                              "Describe this photo as a visual note for a video-generation prompt. English, max 60 words, "
                              "neutral wording ('the person'). Include: hairstyle and hair color, skin tone, eye color if visible, "
                              "facial hair or glasses. Do NOT mention clothing, logos, background or wall. "
                              "No name, no exact age, no personality guesses. Output only the description."}],
                "options": {"temperature": 0.2, "num_predict": 160}}
        req = urllib.request.Request(cfg["ollama_url"] + "/api/chat", json.dumps(body).encode(), {"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=600) as r:
            resp = json.loads(r.read())
        text = resp.get("message", {}).get("content", "").strip()
        if not text:
            text = resp.get("error", "") or ""
    except Exception as e:
        store.log(f"Errore descrizione foto (modello vision fallito): {e}")
        text = ""
    if text:
        store.kv_set(key, text)
        store.log("Foto descritta: " + text[:100])
        store.think("volto", "Ho guardato la tua foto", text)
    return text


PHOTO_SYSTEM = """You invent ONE absurd, funny PHOTO for a TikTok-style swipe feed (the viewer swipes right if it makes them laugh).
Rules:
- Pure absurd / surreal / brainrot humor, instantly readable at a glance: an animal doing something human (a cow in an office meeting, a cow driving a bus), an object in an impossible place, a giant or tiny thing, an everyday scene with ONE ridiculous element. Examples of the level: "a cow wearing sunglasses and a tie sitting at a job interview", "a rhinoceros flying above a city like a superhero".
- ONE clear subject, ONE joke, vertical 9:16 composition, photographic look, vivid colors, natural light, shallow depth of field.
- No text or captions inside the image, no real celebrities or politicians, no nudity, no gore.
- MEME TEXT (real text added later with ffmpeg, NOT by the image model): "meme_text" = ONE short Italian caption in TikTok meme style that matches the photo and makes it funnier (max 45 characters, no emoji, no hashtags), e.g. "POV: il colloquio è andato bene". It is drawn in big white letters with a black outline; "meme_position" = "top" or "bottom". Leave "meme_text" empty only if no caption helps. Never put words inside the "prompt".
- Every photo must be completely different in subject and setting from the recent ones.
- Title, description, prompt, scene and meme_text must describe the same single premise. Everything the title promises must be visible in the picture. One simple cause and effect, no unrelated extra events.
- WITH THE VIEWER IN IT: if the viewer's request says "con me"/"io" (or you decide so), set "with_me": true. Then the viewer's own head is pasted into the foreground (centre of the frame, head and shoulders, big) on top of a BACKDROP image that you describe in "scene": the absurd place and objects only (e.g. a huge rocket standing on the moon, craters, Earth in the sky), with NOBODY in it and an open uncluttered centre of the frame. The viewer is a young MAN; clothes are ALWAYS covering and playful (e.g. a white astronaut suit); pick the colour of the clothes in "torso" as [r,g,b]. For "with_me": false use "prompt" as usual and leave "scene" empty.
- SECONDARY CHARACTERS (optional): the user may define extra characters (the dog, friends, other people...). They are OPTIONAL: include one only when it makes the photo funnier or the request names them; most photos use none. If used, put their ids in "characters" and describe them concretely in "prompt" (and in "scene" when with_me is true), leaving the viewer as the protagonist. If with_me is false and a secondary character is used, "prompt" describes the whole photo including that character.
Reply with ONLY a JSON object: {"title": "short catchy title in Italian", "description": "one Italian sentence: what the photo shows (masculine forms if it shows the viewer)", "why": "1-2 sentences IN ITALIAN, first person: why you think this will make them laugh", "tags": ["3 short english tags"], "meme_text": "short Italian meme caption or empty string", "meme_position": "top", "with_me": false, "characters": [], "scene": "(only if with_me) English backdrop description, 15-40 words, no people except selected secondary characters", "torso": [255, 255, 255], "prompt": "English image-generation prompt, 40-80 words: subject, action, setting, camera, light, 'photorealistic vertical photo' (when with_me, a short description of the backdrop)"}"""


def make_photo_idea(store, proposal=None, can_use_face=True, with_chars=True):
    import trends
    cfg = store.cfg
    parts = []
    if store.kv_get("profile"):
        parts.append("What this viewer likes (taste notes):\n" + store.kv_get("profile"))
    good = _fresh(store.votes("liked", 40))[:8]
    if good:
        parts.append("Items they LIKED:\n" + _fmt(good))
    bad = store.votes("disliked", 6)
    if bad:
        parts.append("Items they DISLIKED (avoid this kind):\n" + _fmt(bad))
    if cfg.get("notes"):
        parts.append("Extra instructions from the viewer:\n" + cfg["notes"])
    parts.append("Do NOT repeat these recent ideas:\n" + "\n".join("- " + t for t in store.recent_titles(20)))
    if proposal:
        parts.append("THE VIEWER PERSONALLY REQUESTED THIS PHOTO, make exactly this (their request overrides the general rules about the star's look, never the rule about covering clothes):\n" + proposal["text"])
    tr = trends.current(store)
    if tr:
        parts.append("Currently viral on TikTok (base the joke on one of these when it fits a still photo):\n" + tr[:1100])
    if can_use_face:
        parts.append("The viewer wants to be IN EVERY PHOTO: set with_me to true and fill scene.")
    if not can_use_face:
        parts.append("The viewer's face is NOT available: set with_me to false.")
    chars_txt = _characters_context(store) if with_chars else ""
    if not with_chars:
        parts.append("There is NO dog in this photo.")
    if chars_txt:
        parts.append("SECONDARY CHARACTERS the user defined (all optional: use one only if it makes this photo funnier or "
                     "the request names them; return their ids in \"characters\"):\n" + chars_txt)
    parts.append("Make the photo now. JSON only." if proposal else "Invent a NEW absurd photo now. JSON only.")
    last = None
    for _ in range(3):
        try:
            raw = _chat(cfg, [{"role": "system", "content": PHOTO_SYSTEM}, {"role": "user", "content": "\n\n".join(parts)}], fmt="json")
            d = json.loads(re.search(r"\{.*\}", raw, re.S).group(0))
            prompt = str(d["prompt"]).strip()
            if len(prompt) < 30:
                raise ValueError("prompt troppo corto")
            with_me = can_use_face
            if with_me and len(str(d.get("scene") or "")) < 15:
                d["scene"] = prompt
            if not proposal and _ < 2 and BANNED.search(f"{d.get('title')} {d.get('description')} {d.get('scene')} {prompt}"):
                raise ValueError("tema vietato")
            try:
                torso = tuple(max(0, min(255, int(c))) for c in d["torso"])[:3]
                if len(torso) != 3:
                    raise ValueError
            except Exception:
                torso = random.choice(list(OUTFIT_RGB.values()))
            return {"with_me": with_me, "scene": str(d.get("scene") or "")[:300], "torso": torso,
                    "characters": _pick_characters(store, d),
                    "title": str(d.get("title") or "Foto assurda")[:80], "description": str(d.get("description") or "")[:300],
                    "why": str(d.get("why") or "")[:500], "tags": [str(x)[:30] for x in (d.get("tags") or [])][:5],
                    "meme_text": _meme_text(d.get("meme_text")), "meme_position": _meme_pos(d.get("meme_position")),
                    "prompt": prompt}
        except Exception as e:
            last = e
    raise RuntimeError(f"Qwen non ha prodotto una foto valida: {last}")


def comment_on_video(store, path, title=""):
    """Guarda 4 fotogrammi sparsi nel video e scrive un commento breve in italiano."""
    imgs = [base64.b64encode(open(f, "rb").read()).decode() for f in nsfw.frames(path, n=4)]
    cfg = store.cfg
    ask = ("Questi sono fotogrammi di un video breve" + (f" intitolato «{title}»" if title else "") +
           ". Scrivi UN commento breve e divertente, in italiano, da mettere sotto il video. "
           "Massimo 200 caratteri, niente hashtag. Rispondi solo con il testo del commento.")
    body = {"model": cfg.get("vision_model", "qwen3-vl:30b-a3b"), "stream": False, "think": False, "keep_alive": 0,
            "messages": [{"role": "user", "content": ask, "images": imgs}],
            # come il filtro nudita': con tutti i livelli sulla GPU da 12 GB Ollama va in "out of memory"
            "options": {"temperature": 0.7, "num_predict": 150, "num_ctx": 8192,     # 4 immagini passano i 4096
                        "num_gpu": int(cfg.get("vision_gpu_layers", 18))}}
    req = urllib.request.Request(cfg["ollama_url"] + "/api/chat", json.dumps(body).encode(),
                                 {"Content-Type": "application/json"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=1200) as resp:
                txt = json.loads(resp.read())["message"]["content"]
            break
        except Exception:
            if attempt == 2:
                raise
            time.sleep(8)
    return txt.strip().strip('"«»').strip()[:220]


def describe_video(store, path, copy=False):
    """Guarda i fotogrammi di un video e racconta in inglese cosa succede, per rifarlo con l'utente protagonista.
    Con copy=True: scena/vestiti da 4 fotogrammi + posa/azione fotogramma per fotogramma (per 'Copia con me')."""
    cfg = store.cfg
    url = cfg["ollama_url"] + "/api/chat"
    model = cfg.get("vision_model", "qwen2.5vl:7b")

    def ask(images, prompt, predict, ctx, keep_alive, timeout=1200):
        body = {"model": model, "stream": False, "think": False, "keep_alive": keep_alive,
                "messages": [{"role": "user", "content": prompt, "images": images}],
                "options": {"temperature": 0.2, "num_predict": predict, "num_ctx": ctx,
                            "num_gpu": int(cfg.get("vision_gpu_layers", 18))}}
        req = urllib.request.Request(url, json.dumps(body).encode(), {"Content-Type": "application/json"})
        for attempt in range(4):
            try:
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    return (json.loads(resp.read())["message"].get("content") or "").strip()
            except Exception:
                if attempt == 3:
                    raise
                time.sleep(8)

    if not copy:
        imgs = [base64.b64encode(open(f, "rb").read()).decode() for f in nsfw.frames(path, n=5)]
        askq = ("These are frames from a short video. Describe in English what happens: subject, action, setting, "
                "camera framing, on-screen text if readable. 2-4 concrete sentences. Describe the scene so it can be "
                "recreated with a different main character: do NOT describe the person's face or identity, refer to them as 'the person'.")
        return ask(imgs, askq, 260, 8192, 0)[:900]

    fr = nsfw.frames(path, n=8)
    try:
        dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                                   capture_output=True, text=True).stdout.strip() or 0)
    except Exception:
        dur = 0.0
    stamps = [round(dur * (i + 0.5) / len(fr), 1) for i in range(len(fr))]
    imgs = [base64.b64encode(open(f, "rb").read()).decode() for f in fr]
    ask_scene = ("These are 4 frames from a vertical video. Answer in English using EXACTLY this format, no extra text:\n"
                 "PERSON: yes or no (is there a main person clearly visible?)\n"
                 "SETTING: location, background objects, lighting, camera framing (one line)\n"
                 "OUTFIT: the person's complete outfit, hair accessories and accessories, or none (one line)\n"
                 "Do NOT describe the person's face or identity.")
    scene = ask(imgs[:4], ask_scene, 220, 8192, 300)
    person_yes = bool(re.search(r"^\s*PERSON:\s*yes", scene, re.M | re.I))
    if not person_yes:
        return scene[:900]
    ask_pose = ("This is ONE frame from a vertical dance video. In one short sentence (max 25 words) say ONLY what the person "
                "is doing: which way they face (toward camera, left, right or away), arm and hand position, legs (standing, "
                "stepping, kicking, crossing, spinning), posture, and what they hold. If there is no person in this frame "
                "(black screen, text card, logo), reply exactly NO_PERSON. Do not describe face, clothes, background or text.")
    acts = []
    for i, (img, t) in enumerate(zip(imgs, stamps)):
        try:
            a = ask([img], ask_pose, 60, 4096, 0 if i == len(imgs) - 1 else 60, timeout=300)
        except Exception:
            a = ""
        a = " ".join(a.split())
        if not a or "NO_PERSON" in a.upper():
            continue
        acts.append(f"At {t:g}s: {a[:170]}")
    if acts:
        scene += "\nACTION: " + "; ".join(acts)
    return scene[:1200]

def make_copy_idea(ref_desc, face_desc, face_path, dur, src):
    """Idea per 'Copia con me': nessuna invenzione ne' post-produzione, solo la copia del video e del ballo
    con il volto dell'utente protagonista e l'audio originale."""
    def field(name):
        m = re.search(rf"^{name}:\s*(.+?)(?=^\s*(?:PERSON|SETTING|OUTFIT|ACTION):|\Z)", ref_desc or "", re.M | re.S | re.I)
        return " ".join(m.group(1).split()) if m else ""
    person, setting, outfit, action = field("PERSON"), field("SETTING"), field("OUTFIT"), field("ACTION")
    has_person = bool(person) and not person.strip().lower().startswith("no")
    no_outfit = outfit.lower().strip(" .") in ("", "none", "n/a", "no")
    face = (face_desc or "a young man with short dark hair").strip().rstrip(".")
    prompt = (
        "Shot-for-shot recreation of the source video. Keep EXACTLY the same setting ("
        + (setting or "as in the source video") + "), the same camera framing and movement, the same lighting and colors, "
        "the same choreography, dance moves, gestures, body poses and timing as the source video. "
        "The only change: the main person is now the same young man as in the start image (" + face + "); ignore his clothes in the start image. "
        + ("" if no_outfit else "He wears the exact same outfit as the original person in the source video: " + outfit + ". ")
        + "He is the only person in the video. He performs the exact same dance and actions in the same order and at the same rhythm, "
          "staying active and dancing in every moment, full body visible from head to feet, one single continuous vertical shot. "
          "Same background, same objects. No text, no captions, no subtitles, no watermark, no logo, no end card, "
          "no special effects, no added objects, no new scenes."
        + (" Follow this exact chronological timeline of the original video's actions: " + action if action else "")
    )
    desc_it = ("Copia esatta del video: stessa scena, stesso ballo, stessi tempi, con te al posto della persona originale, audio originale."
               if has_person else "Copia esatta del video originale, audio originale.")
    return {
        "title": "Copia con me", "description": desc_it, "why": "", "scene": setting[:300],
        "characters": [], "tags": ["copia"], "meme_text": "", "meme_position": "top",
        "music_track": "", "music_query": "", "music_start": 0,
        "sfx_track": "", "sfx_query": "", "sfx_at": 0, "sfx_volume": 0,
        "clip1": "Exact copy of the source video: same scene, same dance, same timing with the user as protagonist.",
        "clip2": "Same choreography and actions as the source video, nothing added.",
        "extra": [], "seconds": round(float(dur), 1),
        "copy_video": src, "copy_prompt": prompt, "copy_face": face_path, "copy_strength": 0.87,
        "copy_source_direct": not has_person, "copy_action": action,
        "torso": [60, 60, 70],
    }

def learn_from_video(store, desc, heard=""):
    """Impara trend/musica da un video mandato dall'utente: li aggiunge ai trend noti per i video futuri."""
    try:
        ask = ("Video described: " + desc + ("\nAudio/lyrics heard: " + heard if heard else "") +
               "\nIn one short English line write: FORMAT/TREND: <dance/format/challenge or none> | SONG: <song title, "
               "or unknown if the audio does not clearly identify it> | HOW: <how to reuse it with the same music style>. "
               "Never invent a song title.")
        line = _chat(store.cfg, [{"role": "user", "content": ask}], 0.3, 120).strip().splitlines()[0][:300]
    except Exception:
        line = desc[:200]
    old = store.kv_get("trends_learned", "").strip()
    lines = ([l for l in old.splitlines() if l.strip()] + ["- " + line])[-12:]
    store.kv_set("trends_learned", "\n".join(lines))


def make_trend_cards(store, n=6):
    """Qwen elenca canzoni vere di tendenza (phonk, funk, natale...), balli e trend. Tu rispondi con lo swipe (piace / non piace)."""
    import trends
    liked = [c["title"] for c in store.trendcards("liked", 20)]
    bad = [c["title"] for c in store.trendcards("disliked", 20)]
    songs = store.kv_get("trends_songs", "").strip()
    msg = ("Today is " + time.strftime("%d/%m/%Y") + ". List " + str(n) + " DIFFERENT viral TikTok things for a funny vertical-video creator. "
           "AT LEAST 3 must be REAL SONGS that are viral right now: phonk, Brazilian funk, slowed/sped-up versions and, in "
           "November-December-January, Christmas songs (e.g. Jingle Bell Rock, Last Christmas). "
           "Use exact 'Artist - Title (version)' titles from REAL SONGS TRENDING NOW below when available; add other songs only "
           "if you are sure they are currently viral (no made-up titles, no lyrics). The rest: dances (name the moves) and video "
           "formats/challenges. The star is a young MAN: do not offer female-coded dances or trends (e.g. Buss It, twerk, girly skits). "
           "For a song: kind 'music', title 'Artist - Title (version)', genre one of phonk, funk, trap, house, pop, afrobeat, reggaeton, "
           "hiphop, lofi, bpm tempo integer, description 1-2 Italian sentences: what the song/version is and how it is used in videos. "
           "For a dance/format: kind 'dance' or 'trend', title short name, genre music style, bpm tempo, description 1-2 Italian sentences.\n"
           + (trends.current(store) + "\n" if trends.current(store) else "")
           + ("REAL SONGS TRENDING NOW (verified titles, prefer these):\n" + songs[:1600] + "\n" if songs else "")
           + ("The user already LIKED: " + "; ".join(liked) + " (offer related but different ones)\n" if liked else "")
           + ("The user DISLIKED: " + "; ".join(bad) + " (avoid this kind)\n" if bad else "")
           + "Do NOT repeat any of these titles: " + "; ".join(store.known_trend_titles()) + "\n"
           "Reply with ONLY a JSON array: [{\"kind\": \"music\" | \"dance\" | \"trend\", \"title\": \"...\", \"genre\": \"...\", "
           "\"bpm\": 0, \"description\": \"...\"}]")
    raw = _chat(store.cfg, [{"role": "user", "content": msg}], 0.9, 1000, {"type": "array", "items": {"type": "object"}})
    arr = json.loads(re.search(r"\[.*\]", raw, re.S).group(0))
    added, songs = [], []
    for c in arr[:n]:
        kind = c.get("kind") if c.get("kind") in ("dance", "music", "trend") else "trend"
        title, desc = str(c.get("title") or "").strip(), str(c.get("description") or "").strip()
        if title and desc and store.add_trendcard(kind, title, desc, str(c.get("genre") or "").lower(), c.get("bpm") or 0):
            added.append(f"{ {'dance': '💃', 'music': '🎵', 'trend': '🔥'}[kind] } {title}: {desc}")
            if kind == "music":
                songs.append(title)
    import threading
    for title in songs:                       # prepara in background l'anteprima con la canzone vera
        threading.Thread(target=music.preview, args=(title,), daemon=True).start()
    if added:
        store.log(f"Nuove schede trend: {len(added)}")
        store.think("trend", f"Ho elencato {len(added)} trend, balli e musiche da farti votare", "\n\n".join(added))
    return len(added)


DOG_SYSTEM = """You write ONE funny 10-second vertical TikTok whose ONLY protagonist is the viewer's real dog. NO people, no human hands.
THE DOG IS THE JOKE and THE DOG MOVES: it falls, jumps, runs, lands, sits, lies down, rolls, shakes, chases something... The first and the last frame must show a DIFFERENT pose and place in the image. Change pose, place and action every time.
One continuous shot, no cuts. clip1 = 0-5 s, clip2 = 5-10 s: a clear action from the start pose to the end pose, then a punchline. Call it only "the dog" and never describe its breed or coat colours.
If the request asks the dog to say something, or a short line makes it funnier, put the exact words in "speech" (max 6 words), otherwise "".
Title, description, scene, start, end, clip1, clip2 and meme_text must describe the same single premise. Everything the title promises must be visible in the first frame (start). Each clip must show one simple cause and effect directly following the previous clip.
NEVER any written text, signs, captions, overlays, labels or speech bubbles inside the video (the caption is added afterwards from meme_text).
Reply with ONLY a JSON object: {"title": "short Italian title", "description": "one Italian sentence", "scene": "English, place, weather and light, 10-25 words, no animals", "start": "English, 15-30 words: dog's body pose and what is around it in the FIRST frame", "end": "English, 15-30 words: dog's body pose and surroundings in the LAST frame", "outfit": "English, one accessory the dog wears such as 'a red Santa hat with white trim', or empty", "speech": "", "clip1": "English, 50-90 words, second by second, ending with 'Sound: ...'", "clip2": "English, 50-90 words, ending with 'Sound: ...'", "meme_text": "short Italian caption", "music_query": "Artist - Title of a real trending song, or empty"}"""


WRITTEN = re.compile(r"text overlay|overlay text|on-screen text|\bcaptions?\b|subtitle|speech bubble|\bbanner\b|\bsigns?\b|lettering|written|words appear", re.I)


def _no_written(clip):
    """Toglie le frasi che chiedono scritte nel video: il testo lo aggiunge ffmpeg, sennò esce testo sopra testo."""
    return " ".join(p for p in re.split(r"(?<=[.!?])\s+", clip) if not WRITTEN.search(p)).strip()


def make_dog_idea(store, dog, proposal=None):
    import trends
    parts = ["Currently viral on TikTok:\n" + (trends.current(store) or "")[:1100],
             "Do NOT repeat these recent ideas:\n" + "\n".join("- " + t for t in store.recent_titles(10))]
    if proposal:
        parts.append("Requested theme (the dog is still the only protagonist): " + proposal["text"])
    last = None
    for _ in range(3):
        try:
            raw = _chat(store.cfg, [{"role": "system", "content": DOG_SYSTEM}, {"role": "user", "content": "\n\n".join(parts)}], 1.0, 900, "json")
            d = json.loads(re.search(r"\{.*\}", raw, re.S).group(0))
            clip1, clip2 = _no_written(str(d["clip1"]).strip()), _no_written(str(d["clip2"]).strip())
            if len(clip1) < 40 or len(clip2) < 40:
                raise ValueError("prompt troppo corti")
            speech = str(d.get("speech") or "").strip().strip('"')[:60]
            return {"dog_star": True, "speech": speech, "outfit": str(d.get("outfit") or "")[:120],
                    "start": str(d.get("start") or "")[:300], "end": str(d.get("end") or "")[:300], "characters": [dog["id"]], "title": str(d.get("title") or "Il cane")[:80],
                    "description": str(d.get("description") or "")[:300], "why": "", "scene": str(d.get("scene") or "colorful street")[:300],
                    "tags": ["dog", "trend"], "meme_text": _meme_text(d.get("meme_text")), "meme_position": "top",
                    "music_track": "", "music_query": "" if speech else str(d.get("music_query") or "")[:160], "music_start": 0,
                    "sfx_track": "", "sfx_query": "", "sfx_at": 0.0, "sfx_volume": 0.7,
                    "clip1": clip1, "clip2": clip2, "extra": [], "seconds": 10}
        except Exception as e:
            last = e
    raise RuntimeError(f"Qwen non ha prodotto un'idea valida: {last}")


def make_idea(store, proposal=None, face_desc=""):
    """proposal = dict(text, reference) di una proposta dell'utente: ha la precedenza sull'invenzione libera."""
    import trends
    cfg = store.cfg
    parts = []
    if face_desc:
        parts.append("THE STAR, as seen in the start photo: " + face_desc +
                     "\nThe person looks like that, but the background of the photo is irrelevant: use the setting below. Keep the face large and visible the whole time.")
    if proposal:
        req = ("THE USER PERSONALLY REQUESTED THIS VIDEO. Make exactly this (10 seconds unless the request clearly needs or asks for a longer video, max 20; keep the user's intent). "
               "If the request is vague (just a topic, a game, a single word, a mood like 'nostalgia'), do NOT invent a complicated transformation: stay on EXACTLY that theme and turn it into ONE concrete, fast, instantly readable gag (for 'nostalgia' that means a 'remember when...' moment, a reaction to something from the old days), with the joke visible in the first 2 seconds and NO long chain of changes. Work only on THIS request, never mix it with other requests. "
               "The user's own request OVERRIDES the general rules about the star's look, trends and FRAMING (e.g. if they ask for a wider medium shot so that a dance is visible, use it, keeping the face recognizable): if they ask for a feminine, 'femboy' or any other look/style/dance, do exactly that, playfully:\n" + proposal["text"])
        if proposal.get("reference"):
            req += "\n\nContext about the TikTok link the user shared:\n" + proposal["reference"]
        req += ("\nIf the request names or implies a SPECIFIC real song (e.g. 'LUNATIC slowed', 'Jingle Bell Rock'), you MUST set "
                "music_query to that song and version (artist too if you know it), or music_track if it is in the MUSIC LIBRARY; "
                "then the clip 'Sound:' must match its style/tempo. If the request asks for text/captions on screen, put it in meme_text.")
        parts.append(req)
    # Se la proposta cita un trend, meme, challenge, formato specifico -> cerca info e dai contesto all'agente
    if proposal:
        concept_queries = []
        txt = proposal["text"]
        # Pattern: "trend X", "meme Y", "challenge Z", "formato W", "il trend ...", "la challenge ...", "quel trend ..."
        for m in re.finditer(r"\b(?:trend|meme|challenge|format[o|])[:\s]+([^,.;\n]{3,60})", txt, re.I):
            concept_queries.append(m.group(1).strip())
        for m in re.finditer(r"\b(?:il trend|la challenge|il meme|quel trend|quella challenge|quel meme|la challenge|il formato|il ballo|la challenge|sound)\s+(?:di\s+)?([^,.;\n]{3,60})", txt, re.I):
            concept_queries.append(m.group(1).strip())
        # Also explicit "cerca", "cos'è", "significa"
        for m in re.finditer(r"\b(?:cerca|cos[']?è|significa|che cos[']?è)\s+([^,.;\n]{3,60})", txt, re.I):
            concept_queries.append(m.group(1).strip())
        seen = set()
        concept_context = []
        for cq in concept_queries:
            cq = cq.strip(' "\'')
            if len(cq) > 3 and cq.lower() not in seen:
                seen.add(cq.lower())
                snip = _search_concept(store, cq + " tiktok trend viral", 3)
                if snip:
                    concept_context.append(f"🔎 Ricerca per «{cq}»:\n{snip}")
        if concept_context:
            parts.append("CONTESTO EXTRA dalla ricerca web per concetti citati nella proposta:\n" + "\n\n".join(concept_context))
    tr = trends.current(store)
    if tr:
        parts.append("Currently viral on TikTok (use as inspiration for formats, dances, sound styles; adapt, do not copy):\n" + tr[:1100])
    if store.kv_get("profile"):
        parts.append("What this user likes (learned from their swipes and reasons):\n" + store.kv_get("profile"))
    liked = _fresh(store.votes("liked", 40))[:5]
    if liked:
        parts.append("Recent videos they LIKED (same spirit, not the same idea):\n" + _fmt_brief(liked))
    bad = store.votes("disliked", 4)
    if bad:
        parts.append("Recent videos they DISLIKED (avoid this kind):\n" + _fmt_brief(bad))
    if cfg.get("notes"):
        parts.append("Extra instructions from the user:\n" + cfg["notes"])
    avail = music.tracks()
    parts.append("MUSIC LIBRARY (real songs already available; copy an exact filename into music_track):\n" +
                 ("\n".join("- " + t for t in avail[:40]) if avail else "(empty: use music_query only if a real song clearly fits)"))
    tsongs = store.kv_get("trends_songs", "").strip()
    if tsongs:
        parts.append("REAL SONGS TRENDING NOW (from Spotify charts and viral TikTok tracklists; exact titles for music_query):\n"
                     + tsongs[:650])
    likedt, badt = _male_ok(store.trendcards("liked", 30))[:6], store.trendcards("disliked", 8)
    if likedt:
        parts.append("Trends / dances / music the user LIKES:\n" + "\n".join(f"- {c['title']}: {c['description'][:140]}" for c in likedt))
        if not proposal and random.random() < 0.5:
            c = random.choice(likedt)
            parts.append(f"BUILD this video on this liked {c['kind']}: {c['title']} ({c['description'][:140]})." +
                         (" If this is a real song title, set music_query to \"" + c["title"] + "\" so the real soundtrack is used."
                          if c["kind"] == "music" else ""))
    if badt:
        parts.append("Trends the user DISLIKES (do not use):\n" + "\n".join(f"- {c['title']}" for c in badt))
    outfit = random.choice(OUTFITS)
    if not proposal:
        parts.append("SETTING for this video (use it, make it vivid): " + random.choice(SETTINGS) +
                     "\nOUTFIT for this video: " + outfit)
    chars_txt = _characters_context(store)
    if chars_txt:
        parts.append("SECONDARY CHARACTERS the user defined (all optional: use one or more ONLY if it fits the gag or "
                     "the request names them; return their ids in \"characters\", and if you use them describe them "
                     "in scene and clips):\n" + chars_txt)
    parts.append("Do NOT repeat these recent ideas:\n" + "\n".join("- " + t for t in store.recent_titles(12)))
    parts.append("Turn the user's request into the JSON now." if proposal else "Invent a NEW video idea now. JSON only.")
    # durata chiesta nella proposta (es. "15 o 20 secondi"): se Qwen la ignora, lo facciamo riprovare
    want = 0
    if proposal:
        # durata esatta chiesta dall'utente (qualsiasi numero: 7, 12, 30 secondi...): viene rispettata
        nums = [int(n) for n in re.findall(r"\b(\d{1,2})\s*(?:secondi|seconds|secs?|sec|s)\b", proposal["text"], re.I)]
        nums = [n for n in nums if 3 <= n <= 60]
        want = nums[0] if len(nums) == 1 else (max(nums) if nums else 0)
    need = -(-want // 5) if want else 0                  # clip da 5 s necessarie
    # se la richiesta vieta effetti / finali assurdi, i prompt che li contengono vengono scartati
    no_fx = bool(proposal and re.search(r"vietato|niente (?:gelatina|effetti|finale)|senza finale|nessun finale", proposal["text"], re.I))
    FX = re.compile(r"explod|explosion|burst|firework|spark|giant|melt|jelly|gel\b|bubble|liquid|goo|morph|detach|floating head|"
                    r"zoom|close-up|close up|thermometer|transform|turns into|suddenly|esplo|gelatin|bolle|liquid", re.I)

    def _fx_free(txt):
        return " ".join(s for s in re.split(r"(?<=[.!?])\s+", txt) if not FX.search(s))

    last, hint = None, ""
    for attempt in range(3):
        try:
            raw = _chat(cfg, [{"role": "system", "content": SYSTEM}, {"role": "user", "content": "\n\n".join(parts) + hint}], 1.0, 1500, "json")
            d = json.loads(re.search(r"\{.*\}", raw, re.S).group(0))
            clip1, clip2 = str(d["clip1"]).strip(), str(d["clip2"]).strip()
            if len(clip1) < 40 or len(clip2) < 40:
                raise ValueError("prompt troppo corti")
            if not proposal and attempt < 2 and BANNED.search(f"{d.get('title')} {d.get('scene')} {clip1} {clip2}"):
                raise ValueError("tema vietato")
            try:
                secs = int(float(d.get("seconds") or 10))
            except (TypeError, ValueError):
                secs = 10
            secs = secs if secs in (10, 15, 20) else 10
            extra = []
            for k in range(3, 13):
                c = str(d.get(f"clip{k}") or "").strip()
                if k <= max(secs // 5, need) and len(c) >= 40 and not c.startswith("(only"):
                    extra.append(c)
            if no_fx and (FX.search(clip1) or FX.search(clip2)):
                if attempt < 2:
                    hint = ("\n\nIMPORTANT: the user FORBADE special effects and absurd endings. Rewrite clip1 and clip2 as the SAME calm shot "
                            "continuing: same framing, same slow motion, no explosions, no giant objects, no zoom, no transformation, nothing new appears.")
                    raise ValueError("effetti vietati nei prompt")
                clip1 = _fx_free(clip1) or clip1                    # ultimo tentativo: tolgo io le frasi con effetti
                clip2 = "The same shot continues seamlessly, identical framing and lighting, the same slow relaxed motion repeating. " + _fx_free(clip2)
            secs = 10 + 5 * len(extra)          # niente durate senza le relative clip
            if want:
                if 2 + len(extra) < need:
                    hint = (f"\n\nIMPORTANT: the user asked for EXACTLY {want} seconds. Your answer must have \"seconds\": {want} "
                            f"and the fields clip1 ... clip{need}, each a full 60-110 word scene prompt that continues the previous one.")
                    raise ValueError(f"durata richiesta {want} s non rispettata ({2 + len(extra)} clip)")
                secs = want                      # durata esatta: il video viene tagliato a questi secondi
            mt, mq, mstart = _music_fields(d)
            req_text = (proposal["text"] if proposal else "") + "\n" + (cfg.get("notes") or "")
            if not mt and not mq:
                mq = _music_wish(req_text)
            if not mt:
                mq = _real_music_query(store, mq, req_text)
            chars = _pick_characters(store, d)
            return {"title": str(d.get("title") or "Senza titolo")[:80],
                    "description": str(d.get("description") or "")[:300],
                    "why": str(d.get("why") or "")[:600],
                    "scene": str(d.get("scene") or "")[:300],
                    "characters": chars,
                    "tags": [str(t)[:30] for t in (d.get("tags") or [])][:6],
                    "meme_text": _meme_text(d.get("meme_text")),
                    "meme_position": _meme_pos(d.get("meme_position")),
                    "music_track": mt, "music_query": mq, "music_start": mstart,
                    "sfx_track": str(d.get("sfx_track") or "")[:160], "sfx_query": str(d.get("sfx_query") or "")[:160],
                    "sfx_at": max(0.0, min(60.0, float(d.get("sfx_at") or 0))),
                    "sfx_volume": max(0.0, min(1.0, float(d.get("sfx_volume") or 0.7))),
                    "clip1": clip1, "clip2": clip2, "extra": extra, "seconds": secs,
                    "torso": OUTFIT_RGB[outfit] if not proposal else random.choice(list(OUTFIT_RGB.values()))}
        except Exception as e:          # JSON rotto o Ollama in errore: riprova
            last = e
    raise RuntimeError(f"Qwen non ha prodotto un'idea valida: {last}")
