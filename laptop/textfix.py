"""Free, offline clean-up of English subtitles before translation:
1) fix OCR misspellings (SymSpell, e.g. 'nere' -> 'here', 'pulE' -> 'pull')
2) turn GTA street slang into plain English so Google translates the meaning, not the words."""
from __future__ import annotations

import re
import threading

_lock = threading.Lock()
_sym = None

# OCR look-alikes the spell checker can't guess (too short / letter swaps)
OCR_FIX = {
    "lt": "it", "ln": "in", "lf": "if", "ls": "is", "l": "I", "Il": "I'll", "l'm": "I'm", "l've": "I've",
    "l'll": "I'll", "Im": "I'm", "Ive": "I've", "Ill": "I'll", "Id": "I'd", "dont": "don't", "cant": "can't",
    "wont": "won't", "didnt": "didn't", "doesnt": "doesn't", "isnt": "isn't", "thats": "that's",
    "whats": "what's", "youre": "you're", "theyre": "they're", "lets": "let's", "aint": "ain't",
}

# street slang -> plain English (order matters: longer phrases first)
SLANG = [
    (r"\bain'?t got no\b", "don't have any"), (r"\bain'?t got\b", "don't have"), (r"\bain'?t\b", "isn't"),
    (r"\bstep on it\b", "faster"), (r"\bfloor it\b", "faster"), (r"\bhit the gas\b", "faster"),
    (r"\bcan't get enough\b", "never get bored of it"), (r"\bshut up\b", "be quiet"),
    (r"\bget in\b(?= *[.,!?]|$)", "get in the car"), (r"\bspill it\b", "tell me"),
    (r"\bwhat the hell\b", "what is this"), (r"\bholy shit\b", "oh my god"),
    (r"\bcomin'", "coming"), (r"\bgoin'", "going"), (r"\bdoin'", "doing"), (r"\btalkin'", "talking"),
    (r"\bnothin'", "nothing"), (r"\bsomethin'", "something"), (r"\bfuckin'", "damn"),
    (r"\bgonna\b", "going to"), (r"\bwanna\b", "want to"), (r"\bgotta\b", "have to"),
    (r"\bgimme\b", "give me"), (r"\blemme\b", "let me"), (r"\bdunno\b", "don't know"),
    (r"\bkinda\b", "kind of"), (r"\bsorta\b", "sort of"), (r"\boutta\b", "out of"),
    (r"\blotta\b", "a lot of"), (r"\bc'?mon\b", "come on"), (r"\by'?all\b", "you all"),
    (r"\b'em\b", "them"), (r"\bya\b", "you"), (r"\bcuz\b", "because"), (r"\b'cause\b", "because"),
    (r"\bhomies\b", "friends"), (r"\bhomie\b", "buddy"), (r"\bhomeboy\b", "buddy"), (r"\bdawg\b", "buddy"),
    (r"\bbruh\b", "bro"), (r"\bnah\b", "no"), (r"\byeah\b", "yes"), (r"\byep\b", "yes"), (r"\bnope\b", "no"),
    (r"\bcops\b", "police"), (r"\bcop\b", "police officer"), (r"\bfive-o\b", "police"), (r"\bpigs\b", "police"),
    (r"\bdough\b", "money"), (r"\bbucks\b", "dollars"), (r"\bgrand\b(?= *[.,!?]|$)", "thousand dollars"),
    (r"\bride\b(?= *[.,!?]|$)", "car"), (r"\bwhip\b", "car"), (r"\bstrapped\b", "armed"),
    (r"\bpiece\b(?= *[.,!?]|$)", "gun"), (r"\bhood\b", "neighborhood"), (r"\bcrib\b", "house"),
    (r"\bmy bad\b", "sorry"), (r"\bno way\b", "impossible"), (r"\bfor real\b", "seriously"),
    (r"\bhella\b", "very"), (r"\bdope\b", "awesome"), (r"\bsick\b(?= *[.,!?]|$)", "awesome"),
    (r"\bchill out\b", "calm down"), (r"\bchill\b(?= *[.,!?]|$)", "relax"), (r"\bbail\b(?= *[.,!?]|$)", "leave"),
    (r"\blet's roll\b", "let's go"), (r"\bget lost\b", "go away"), (r"\bscrew you\b", "damn you"),
    (r"\bwhat's up\b", "how are you"), (r"\bsup\b", "how are you"), (r"\byo\b", "hey"),
]
_SLANG = [(re.compile(p, re.I), r) for p, r in SLANG]
_TOKEN = re.compile(r"^([^A-Za-z']*)([A-Za-z][A-Za-z']*)([^A-Za-z']*)$")


def _load():
    global _sym
    with _lock:
        if _sym is None:
            import importlib.resources as res

            from symspellpy import SymSpell
            s = SymSpell(max_dictionary_edit_distance=2, prefix_length=7)
            s.load_dictionary(str(res.files("symspellpy") / "frequency_dictionary_en_82_765.txt"), 0, 1)
            for w in ("homie", "homies", "dawg", "bruh", "gonna", "wanna", "gotta", "ain't", "y'all",
                      "lamar", "franklin", "trevor", "michael", "lester", "lucia", "jason", "vice", "leonida"):
                s.create_dictionary_entry(w, 10**9)
            _sym = s
    return _sym


def warm() -> None:
    """Load the dictionary in the background (takes ~3 s once)."""
    threading.Thread(target=_load, daemon=True).start()


def _case_like(src: str, word: str) -> str:
    if src.isupper() and len(src) > 1:
        return word.upper()
    if src[:1].isupper():
        return word[:1].upper() + word[1:]
    return word


def fix_ocr(text: str) -> str:
    sym = _load()
    from symspellpy import Verbosity
    out = []
    for tok in text.split():
        m = _TOKEN.match(tok)
        if not m:
            out.append(tok)
            continue
        pre, core, post = m.groups()
        if core in OCR_FIX:
            out.append(pre + OCR_FIX[core] + post)
            continue
        low = core.lower()
        if "'" in core or len(core) < 3 or low in sym.words:
            out.append(tok)
            continue
        sugg = sym.lookup(low, Verbosity.TOP, max_edit_distance=1 if len(core) <= 4 else 2)
        if sugg and sugg[0].count > 1000:
            out.append(pre + _case_like(core, sugg[0].term) + post)
        else:
            out.append(tok)
    return " ".join(out)


def plain_english(text: str) -> str:
    for rx, rep in _SLANG:
        text = rx.sub(lambda m, rep=rep: _case_like(m.group(0), rep), text)
    return text


def prepare(text: str) -> str:
    """OCR fix + slang -> plain English. Never raises."""
    try:
        return plain_english(fix_ocr(text))
    except Exception:  # noqa: BLE001
        return text
