import re
import unicodedata

WORD = re.compile(r"[^\W\d_]+")


def words(text):
    return WORD.findall(unicodedata.normalize("NFC", text).lower())


def candidates(text, synonyms):
    counts = {}
    for word in words(text):
        if word in synonyms:
            counts[word] = counts.get(word, 0) + 1
    return sorted(counts, key=lambda word: (-counts[word], word))


def replace(text, word, alternative):
    text = unicodedata.normalize("NFC", text)
    count = 0
    for match in reversed(list(WORD.finditer(text))):
        old = match.group()
        if old.lower() != word:
            continue
        new = alternative
        if len(old) > 1 and old.isupper():
            new = alternative.upper()
        elif old[0].isupper():
            new = alternative.capitalize()
        text = text[:match.start()] + new + text[match.end():]
        count += 1
    return text, count
