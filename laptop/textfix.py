"""Free, offline clean-up of English subtitles before translation.
Built from the real translation log of the game (see git history):
1) repair OCR punctuation slips ('fuckl' -> 'fuck!', 'you:re' -> "you're", 'damn. girl' -> 'damn, girl')
2) drop sound captions like '[cat meows]'
3) fix OCR misspellings (SymSpell: 'nere' -> 'here', 'pulE' -> 'pull')
4) turn street slang + profanity into plain English so Google translates the meaning
5) fixed Saudi translations for very common short lines (OVERRIDES)
6) is_junk(): reject HUD/menu text and OCR garbage so it never reaches the TV."""
from __future__ import annotations

import re
import threading

_lock = threading.Lock()
_sym = None

# ---------------------------------------------------------------- OCR repairs
OCR_FIX = {
    "lt": "it", "ln": "in", "lf": "if", "ls": "is", "l": "I", "Il": "I'll", "l'm": "I'm", "l've": "I've",
    "l'll": "I'll", "Im": "I'm", "Ive": "I've", "Ill": "I'll", "Id": "I'd", "dont": "don't", "cant": "can't",
    "wont": "won't", "didnt": "didn't", "doesnt": "doesn't", "isnt": "isn't", "thats": "that's",
    "whats": "what's", "youre": "you're", "theyre": "they're", "lets": "let's", "aint": "ain't",
    "yean": "yeah", "brinq": "bring", "fueking": "fucking", "fuckingj": "fucking", "bitcm": "bitch",
}
# words that OCR often ends with a fake 'l'/'i'/'j' instead of '!'
_BANG_WORDS = {"fuck", "shit", "hey", "no", "god", "damn", "psycho", "go", "stop", "run", "help", "yes",
               "yeah", "wait", "her", "him", "now", "up", "out", "move", "down", "real", "you", "me", "it"}
_ELISIONS = ("in'", "'em", "'bout", "'til", "'cause", "'sup", "'scuse", "'ey", "yo'", "o'", "an'", "ol'", "lil'")

# ---------------------------------------------------------------- slang / profanity -> plain English
SLANG = [
    # profanity that Google mangles ("asshole" -> "silly on the beach", "fucking" -> "silly")
    (r"\bthe fuck (?:are )?you doing\b", "what are you doing"), (r"\bwhat the fuck\b", "what the hell"),
    (r"\bis yo'? dumbass blind\b", "are you blind, idiot"), (r"^down,", "get on the ground,"), (r"^night,", "good night,"),
    (r"\bgo fuck yourself\b", "get lost"), (r"\bfuck you\b", "damn you"), (r"\bfuck me\b", "damn it"),
    (r"\bthe fuck\b", "the hell"), (r"\bfucked up\b", "ruined"), (r"\bfucked\b", "screwed"),
    (r"\b(?:fucking|fuckin'?|goddamn|goddamned|freaking|frickin'?)\s+(?=[a-z])", ""),  # intensifiers: drop
    (r"\bfuck(?:ing)?!", "damn!"), (r"\bfuck\b", "damn"), (r"\bgoddammit\b", "damn it"),
    (r"\bmotherfuckers?\b", "bastard"), (r"\bassholes?\b", "idiot"), (r"\bdumbass\b", "idiot"),
    (r"\bshit(?:bag|head|stain)\b", "scumbag"), (r"\bpiece of shit\b", "trash"), (r"\bbullshit\b", "nonsense"),
    (r"\boh shit\b", "oh no"), (r"\bholy shit\b", "oh my god"), (r"\bgive a shit\b", "care"),
    (r"\bdon't know shit\b", "don't know anything"), (r"\b(this|that|some) shit\b", r"\1 stuff"),
    (r"\bwent to shit\b", "fell apart"), (r"\bshitty\b", "lousy"), (r"\bi fuck with\b", "I like"),
    (r"\bdicks\b", "idiots"), (r"\bdick\b", "idiot"), (r"\bshit!", "damn!"), (r"\bshit\.\.\.", "damn..."), (r"\bshit\b", "stuff"), (r"\bpussy-?ass\b", "coward"), (r"\bbitch-?ass\b", "coward"),
    (r"\bsucks ass\b", "is terrible"), (r"\byo' ass\b", "yourself"), (r"\byour ass\b", "yourself"),
    (r"\bthat ass\b", "yourself"), (r"\bkinda fucked in the head\b", "kind of crazy"),
    # street talk
    (r"\bain'?t got no\b", "don't have any"), (r"\bain'?t got\b", "don't have"), (r"\bain'?t\b", "isn't"),
    (r"\bstep on it\b", "faster"), (r"\bfloor it\b", "faster"), (r"\bhit the gas\b", "faster"),
    (r"\bcan't get enough\b", "never get bored of it"), (r"\bshut up\b", "be quiet"),
    (r"\bget in\b(?= *[.,!?]|$)", "get in the car"), (r"\bspill it\b", "tell me"),
    (r"\bwhat the hell\b", "what is this"), (r"\bback up\b", "step back"), (r"\bmove it\b", "move"),
    (r"\bofficer down\b", "an officer has been shot"), (r"\bshots fired\b", "they are shooting"),
    (r"\bgood lookin'? out\b", "thanks for the help"), (r"\bcatch you later\b", "see you later"),
    (r"\bi'?ll catch you\b", "see you later"), (r"\bhave a good one\b", "have a nice day"),
    (r"\bsituationship\b", "boyfriend"), (r"\btlc\b", "care"), (r"\bdude\b", "man"),
    (r"\bi'?mma\b", "I'm going to"), (r"\bimma\b", "I'm going to"), (r"\ba'?ight\b", "alright"),
    (r"\b'?scuse\b", "excuse"), (r"'?\bsup\b", "what's up"), (r"'ey\b", "hey"), (r"\bay!", "hey!"),
    (r"\byo'", "your"), (r"\by'know\b", "you know"), (r"'bout\b", "about"), (r"'til\b", "until"),
    (r"\b(\w+)in'(?=\W|$)", r"\1ing"),  # doin' talkin' comin' -> doing talking coming
    (r"\bgonna\b", "going to"), (r"\bwanna\b", "want to"), (r"\bgotta\b", "have to"),
    (r"\bgimme\b", "give me"), (r"\blemme\b", "let me"), (r"\bdunno\b", "don't know"),
    (r"\bkinda\b", "kind of"), (r"\bsorta\b", "sort of"), (r"\boutta\b", "out of"),
    (r"\blotta\b", "a lot of"), (r"\bc'?mon\b", "come on"), (r"\by'?all\b", "you all"),
    (r"'em\b", "them"), (r"\bya\b", "you"), (r"\bcuz\b", "because"), (r"'cause\b", "because"),
    (r"\bhomies\b", "friends"), (r"\bhomie\b", "buddy"), (r"\bhomeboy\b", "buddy"), (r"\bdawg\b", "buddy"),
    (r"\bbruh\b", "bro"), (r"\bnah\b", "no"), (r"\byeah\b", "yes"), (r"\byep\b", "yes"), (r"\bnope\b", "no"),
    (r"\buh[- ]huh\b", "yes"), (r"\bcops\b", "police"), (r"\bcop\b", "police officer"), (r"\bfive-o\b", "police"),
    (r"\bpigs\b", "police"), (r"\bdough\b", "money"), (r"\bbucks\b", "dollars"),
    (r"\bgrand\b(?= *[.,!?]|$)", "thousand dollars"), (r"\bride\b(?= *[.,!?]|$)", "car"), (r"\bwhip\b", "car"),
    (r"\bstrapped\b", "armed"), (r"\bpiece\b(?= *[.,!?]|$)", "gun"), (r"\bhood\b", "neighborhood"),
    (r"\bcrib\b", "house"), (r"\bmy bad\b", "sorry"), (r"\bno way\b", "impossible"), (r"\bfor real\b", "seriously"),
    (r"\bhella\b", "very"), (r"\bdope\b", "awesome"), (r"\b(that's|that is|so) sick\b", r"\1 awesome"),
    (r"\bsweet\b(?= *[.!]|$)", "great"), (r"\bchill out\b", "calm down"), (r"\bchill\b(?= *[.,!?]|$)", "relax"),
    (r"\bbail\b(?= *[.,!?]|$)", "leave"), (r"\blet's roll\b", "let's go"), (r"\bget lost\b", "go away"),
    (r"\bscrew you\b", "damn you"), (r"\bwhat's up\b", "how are you"), (r"\byo\b", "hey"),
    (r"\b(?:a+h+|o+h+)\b(?=[,.!]|\s|$)", "ah"), (r"\bwo+\b(?=[!:.]|$)", "wow"), (r"\boo+wee\b", "wow"),
    (r"\buhp\b,?\s*", ""), (r"\bbaby cakes\b", "darling"),
]
_SLANG = [(re.compile(p, re.I), r) for p, r in SLANG]

# ---------------------------------------------------------------- fixed Saudi translations (whole line)
OVERRIDES = {
    "you good?": "تمام؟", "you okay?": "تمام؟", "you alright?": "انت بخير؟", "are you okay?": "انت بخير؟",
    "right.": "صح.", "right?": "صح؟", "right...": "صح...", "trust.": "صدقني.", "trust me.": "صدقني.",
    "hey.": "هيه.", "hey!": "هيه!", "hey...": "هيه...", "hey there.": "هلا والله.", "hey, hey!": "هيه هيه!",
    "what's up?": "وش الأخبار؟", "sup.": "وش الأخبار.", "'sup.": "وش الأخبار.", "how you doing?": "كيفك؟",
    "okay.": "طيب.", "ok.": "طيب.", "alright.": "تمام.", "alright!": "تمام!", "yes.": "إيه.", "yeah.": "إيه.",
    "no.": "لا.", "nah.": "لا.", "sure.": "أكيد.", "maybe.": "يمكن.", "thanks.": "مشكور.", "thank you.": "مشكور.",
    "let's go!": "يلا!", "let's go.": "يلا.", "come on!": "يلا!", "come on.": "يلا.", "c'mon.": "يلا.",
    "c'mon!": "يلا!", "go! go! go!": "يلا يلا يلا!", "move!": "تحرّك!", "move it.": "تحرّك.", "move it!": "تحرّك!",
    "back up!": "ارجع ورا!", "get back!": "ارجع ورا!", "get down!": "انبطح!", "hands up!": "ارفع يدينك!",
    "freeze!": "لا تتحرك!", "don't move!": "لا تتحرك!", "stop!": "وقّف!", "stop right there!": "وقّف مكانك!",
    "hold on.": "لحظة.", "wait.": "انتظر.", "wait!": "انتظر!", "wait, what?": "لحظة، وش؟", "what?": "وش؟",
    "what?!": "وشو؟!", "huh?": "هاه؟", "why?": "ليش؟", "really?": "جد؟", "seriously?": "جد تتكلم؟",
    "my bad.": "آسف، غلطتي.", "sorry.": "آسف.", "excuse me!": "لو سمحت!", "'scuse me!": "لو سمحت!",
    "see ya.": "أشوفك.", "see you.": "أشوفك.", "see ya!": "أشوفك!", "bye.": "مع السلامة.", "bye...": "مع السلامة...",
    "damn!": "يا ساتر!", "damn.": "يا ساتر.", "shit!": "تبًا!", "fuck!": "تبًا!", "fuck.": "تبًا.",
    "oh shit.": "يا ساتر.", "oh shit!": "يا ساتر!", "holy shit!": "يا ساتر!", "nice!": "حلو!", "nice.": "حلو.",
    "sweet.": "حلو.", "sweet!": "حلو!", "cool.": "حلو.", "great.": "ممتاز.", "perfect.": "ممتاز.",
    "morning.": "صباح الخير.", "mornin'.": "صباح الخير.", "night.": "تصبح على خير.",
    "true.": "صح.", "true!": "صح!", "shit...": "تبًا...", "uh-oh...": "أوه لا...", "nope.": "لا.",
    "yes, sir.": "حاضر يا سيدي.", "got it.": "فهمت.", "understood.": "مفهوم.", "you're fine.": "انت بخير.", "be patient.": "اصبر.", "i'm done.": "خلاص، طفشت.", "whatever.": "مو فارقة.",
    "babe...": "حبيبي...", "baby.": "حبيبي.", "honey.": "عزيزي.", "uh huh.": "إيه.", "uh huh..": "إيه..",
    "ugh.": "أفّ.", "ugh..": "أفّ..", "ah.": "آه.", "ahh.": "آه.", "ooh.": "أوه.", "wow.": "واو.", "woo!": "ووو!",
}

# ---------------------------------------------------------------- junk / HUD detection
_HUD = re.compile(
    r"recenter|set destination|add marker|2d view|photo ?studio|\bselect\b.*\bback\b|\bstocks\b|"
    r"\bdialing\b|call ended|currently sold out|range mods|\bbuy a gun\b|"
    r"\b(?:select|back|exit|close|remove|confirm|cancel)\s*$",
    re.I)
_SOUND = re.compile(r"\[[^\]]{0,40}\]?|^[^\[]{0,40}\]")  # "[cat meows]" (also half-captured)


def _load():
    global _sym
    with _lock:
        if _sym is None:
            import importlib.resources as res

            from symspellpy import SymSpell
            s = SymSpell(max_dictionary_edit_distance=2, prefix_length=7)
            s.load_dictionary(str(res.files("symspellpy") / "frequency_dictionary_en_82_765.txt"), 0, 1)
            for w in ("homie", "homies", "dawg", "bruh", "gonna", "wanna", "gotta", "ain't", "y'all", "imma",
                      "lamar", "franklin", "trevor", "michael", "lester", "lucia", "jason", "vice", "leonida",
                      "vicki", "cal", "boobie", "dre'quan", "raul", "brian", "wade", "andy", "lori", "mo",
                      "oh", "uh", "um", "hmm", "ah", "eh", "huh", "ugh", "whoa", "wow", "ok", "okay", "yo", "hey",
                      "ha", "haha", "mm", "aw", "oops", "ow", "dumbass", "shitbag", "shithead", "asshole",
                      "motherfucker", "fuckin'", "bitch", "bro", "babe", "nah", "yep", "nope", "sup"):
                s.create_dictionary_entry(w, 10**9)
            _sym = s
    return _sym


def warm() -> None:
    """Load the dictionary in the background (takes ~3 s once)."""
    threading.Thread(target=_load, daemon=True).start()


def _case_like(src: str, word: str) -> str:
    if not word:
        return word
    if src.isupper() and len(src) > 1:
        return word.upper()
    if src[:1].isupper():
        return word[:1].upper() + word[1:]
    return word


_TOKEN = re.compile(r"^([^A-Za-z']*)([A-Za-z][A-Za-z']*)([^A-Za-z']*)$")


def repair_punctuation(text: str) -> str:
    text = _SOUND.sub(" ", text)
    text = re.sub(r"\btyping\.*\s*$", "", text, flags=re.I)  # phone chat "typing..." indicator
    # phone call/chat leftovers: caller name + timer ("dunk 00:17", "dunk ooo", "dunk 000 hey")
    text = re.sub(r"\s+[A-Za-z']+\s+(?:[oO0]{2,3}[a-zA-Z0-9]?|\d{1,2}:\d{1,2})\s*$", "", text)
    text = re.sub(r"^[A-Za-z']+\s+(?:[oO0]{3}|\d{1,2}:\d{1,2})\s+", "", text)
    text = re.sub(r"(?<=[A-Za-z]):(?=[A-Za-z])", "'", text)          # you:re -> you're
    text = re.sub(r"(?<=[A-Za-z]);(?=\s)", ",", text)                  # word; word -> word, word
    text = re.sub(r"(?<=[a-z])[.:]\s+(?=[a-z])", ", ", text)           # damn. girl -> damn, girl
    out = []
    for tok in text.split():
        m = re.match(r"^(\W*)([A-Za-z]+)([lij])(\W*)$", tok)          # fuckl / heyl / heri -> fuck! hey! her!
        if m and m.group(2).lower() in _BANG_WORDS and not m.group(4).startswith("'"):
            tok = m.group(1) + m.group(2) + "!" + m.group(4).lstrip("!")
        if tok.endswith("'") and not tok.lower().endswith(_ELISIONS):  # sick' boys' -> sick! boys!
            tok = tok[:-1] + "!"
        out.append(tok)
    text = " ".join(out)
    text = re.sub(r":\s*$", "!", text)                                 # trailing ':' is a misread '!'
    return re.sub(r"\s+", " ", text).strip(" -")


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
        if core in OCR_FIX or core.lower() in OCR_FIX:
            out.append(pre + _case_like(core, OCR_FIX.get(core) or OCR_FIX[core.lower()]) + post)
            continue
        low = core.lower()
        if len(low) > 3 and low[-1] in "lij" and low not in sym.words and low[:-1] in sym.words and not post:
            out.append(pre + core[:-1] + "!")  # OCR read '!' as l/i/j: "bitchl" -> "bitch!"
            continue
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
        text = rx.sub(lambda m, rep=rep: _case_like(m.group(0), m.expand(rep)), text)
    return re.sub(r"\s+", " ", text).strip()


def override(text: str) -> str | None:
    """Fixed Saudi translation for very common short lines."""
    return OVERRIDES.get(" ".join(repair_punctuation(text).lower().split()))


def is_junk(text: str) -> bool:
    """HUD/menu labels and OCR garbage: never translate or send these."""
    t = repair_punctuation(text)
    if not t or _HUD.search(t):
        return True
    words = re.findall(r"[A-Za-z][A-Za-z']*", t)
    if not words:
        return True
    if len(words) == 1 and not re.search(r"[!?.…]", t):
        return True  # a lone word without punctuation is a button/label ("trunk", "warn", "greet")
    try:
        sym = _load()
    except Exception:  # noqa: BLE001
        return False
    known = sum(1 for w in words if w.lower().strip("'") in sym.words or w in OCR_FIX
                or w.lower().endswith(("in'", "'s", "'re", "'ll", "'ve", "'m", "'d", "n't"))
                or w.lower() in ("yo'", "'ey", "'em", "'bout", "'sup", "y'all", "a'ight"))
    return known / len(words) < 0.7


def prepare(text: str) -> str:
    """punctuation repair + OCR spell fix + slang -> plain English. Never raises."""
    try:
        return plain_english(fix_ocr(repair_punctuation(text)))
    except Exception:  # noqa: BLE001
        return text
