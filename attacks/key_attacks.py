from attacks.common import candidates, replace
from detector import score, word_color


def forge(text, key, threshold, synonyms):
    changes = []
    for word in candidates(text, synonyms):
        if score(text, key, threshold)["flagged"]:
            break
        if word_color(word, key) == 1:
            continue
        for alternative in synonyms[word]:
            if word_color(alternative, key) == 1:
                text, count = replace(text, word, alternative)
                changes.append({"before": word, "after": alternative, "occurrences": count})
                break
    return text, changes
