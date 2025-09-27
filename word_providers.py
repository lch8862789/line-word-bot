# word_providers.py — API 取詞 + 去重機制支援
import random
import requests
import json
from pathlib import Path
from typing import List, Dict

HISTORY_SCHEMA_VERSION = 1

def read_history(path: Path) -> dict:
    try:
        if not Path(path).exists():
            return {}
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
    except Exception:
        pass
    return {}

def write_history(path: Path, data: dict):
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

def _safe(text, default=""):
    return text if isinstance(text, str) and text else default

def translate_zh(text: str) -> str:
    try:
        r = requests.get("https://api.mymemory.translated.net/get",
                         params={"q": text, "langpair": "en|zh-TW"}, timeout=6)
        if r.status_code == 200:
            return r.json().get("responseData", {}).get("translatedText", "") or ""
    except Exception:
        pass
    return ""

def pick_phonetic(entry: dict, dialect: str = "us"):
    ipa = ""
    audio = ""
    phos = entry.get("phonetics", []) or []
    for p in phos:
        t = p.get("text") or ""
        a = p.get("audio") or ""
        if (dialect == "us" and "us" in a) or (dialect == "uk" and "uk" in a):
            ipa = ipa or t
            audio = audio or a
            if ipa and audio:
                return ipa, audio
    for p in phos:
        if not ipa and p.get("text"): ipa = p["text"]
        if not audio and p.get("audio"): audio = p["audio"]
        if ipa and audio: break
    return ipa, audio

TOPIC_KEYWORDS = {
    "travel": ["travel","airport","hotel","ticket","luggage","tour","visa","currency","accommodation","itinerary"],
    "business": ["business","meeting","budget","project","revenue","contract","client","invoice","marketing","deadline"],
    "campus": ["school","university","lesson","degree","lecture","library","homework","exam","professor","laboratory"],
    "general": ["family","friend","food","music","coffee","internet","market","language","movie","weather"],
}

def guess_words_from_topic(topic: str, max_words: int = 60) -> List[str]:
    kw = ",".join(TOPIC_KEYWORDS.get(topic, TOPIC_KEYWORDS["general"]))
    words = []
    try:
        r = requests.get("https://api.datamuse.com/words", params={"topics": kw, "max": max_words}, timeout=6)
        if r.status_code == 200:
            for item in r.json():
                w = item.get("word", "")
                if w.isalpha() and 3 <= len(w) <= 20:
                    lw = w.lower()
                    if lw not in words:
                        words.append(lw)
    except Exception:
        pass
    if not words:
        words = TOPIC_KEYWORDS.get(topic, TOPIC_KEYWORDS["general"])
    return words

def lookup_word(word: str, dialect: str = "us") -> Dict:
    try:
        r = requests.get(f"https://api.dictionaryapi.dev/api/v2/entries/en/{word}", timeout=8)
        if r.status_code != 200:
            return {}
        arr = r.json()
        if not isinstance(arr, list) or not arr:
            return {}
        entry = arr[0]
        meanings = entry.get("meanings", []) or []
        pos = meanings[0].get("partOfSpeech","") if meanings else ""
        en_def = ""
        example = ""
        for m in meanings:
            defs = m.get("definitions", []) or []
            for d in defs:
                if not en_def and d.get("definition"):
                    en_def = d["definition"]
                if not example and d.get("example"):
                    example = d["example"]
            if en_def and example:
                break
        ipa, audio = pick_phonetic(entry, dialect=dialect)
        zh = translate_zh(en_def) if en_def else translate_zh(word)
        syns = []
        try:
            rs = requests.get("https://api.datamuse.com/words", params={"rel_syn": word, "max": 6}, timeout=5)
            if rs.status_code == 200:
                syns = [i.get("word") for i in rs.json() if i.get("word")]
        except Exception:
            pass
        return {
            "word": (entry.get("word","") or word).capitalize(),
            "pos": pos,
            "phonetic": ipa,
            "definition_en": en_def,
            "definition_zh": zh,
            "synonyms": syns,
            "example": example,
            "audio": audio,
        }
    except Exception:
        return {}

def fetch_words(n: int = 5, topic: str = "general", dialect: str = "us", avoid_words=None) -> List[Dict]:
    """Fetch up to n unique words not in avoid_words (set-like)."""
    avoid = set(avoid_words or [])
    candidates = guess_words_from_topic(topic, max_words=80)
    random.shuffle(candidates)
    results = []
    for w in candidates:
        if w in avoid:
            continue
        card = lookup_word(w, dialect=dialect)
        if card and card.get("word","").lower() not in avoid:
            results.append(card)
            avoid.add(card.get("word","").lower())
        if len(results) >= n:
            break
    return results

def to_flex_bubble(card: Dict, topic_label: str = "日常", dialect_label: str = None) -> Dict:
    header = [
        {"type":"text","text":topic_label,"weight":"bold","size":"sm","color":"#666666"},
        {"type":"text","text":_safe(card.get('word','')).lower(), "weight":"bold","size":"xl","margin":"md"}
    ]
    body_contents = []

    if card.get("phonetic"):
        ipa_line = f"{card.get('pos','')}. {card['phonetic']}"
        body_contents.append({"type":"text","text":ipa_line,"size":"sm","color":"#555555","margin":"sm"})
        if dialect_label:
            body_contents.append({"type":"text","text":f"英標（{dialect_label}）：{card['phonetic']}", "size":"sm","color":"#666666"})

    if card.get("definition_zh"):
        body_contents.append({"type":"text","text":"中文："+card["definition_zh"],"wrap":True,"margin":"md"})
    if card.get("definition_en"):
        body_contents.append({"type":"text","text":"英文解釋："+card["definition_en"],"wrap":True,"margin":"sm"})
    if card.get("synonyms"):
        body_contents.append({"type":"separator","margin":"md"})
        body_contents.append({"type":"text","text":"相近詞："+", ".join(card["synonyms"]), "wrap":True,"size":"sm","color":"#666666"})
    if card.get("example"):
        body_contents.append({"type":"text","text":"例句："+card["example"], "wrap":True,"size":"sm","color":"#666666","margin":"sm"})

    bubble = {
        "type":"bubble",
        "header":{"type":"box","layout":"vertical","contents": header},
        "body":{"type":"box","layout":"vertical","spacing":"sm","contents": body_contents},
    }

    # footer: 發音（postback -> AudioSendMessage）
    audio_url = card.get("audio")
    if audio_url:
        bubble["footer"] = {
            "type":"box",
            "layout":"horizontal",
            "contents":[{
                "type":"button",
                "style":"link",
                "height":"sm",
                "action":{"type":"postback","label":"🔊 發音","data": f"AUDIO::{audio_url}", "displayText": f"播放 {card.get('word','')}"}
            }]
        }
    return bubble

def to_flex_carousel(cards: List[Dict], topic_label: str = "日常", dialect_label: str = None) -> Dict:
    bubbles = [to_flex_bubble(c, topic_label=topic_label, dialect_label=dialect_label) for c in cards]
    if not bubbles:
        bubbles = [{
            "type":"bubble",
            "body":{"type":"box","layout":"vertical","contents":[{"type":"text","text":"暫無單字","align":"center"}]}
        }]
    return {
        "type":"flex",
        "altText": f"Words: {', '.join([c['word'] for c in cards if c.get('word')][:3])}",
        "contents":{"type":"carousel","contents":bubbles}
    }
