import unicodedata

from attacks.common import WORD, candidates, replace

CHARACTER_EDITS = {
    "case": lambda word: word.upper(),
    "punctuation": lambda word: word[:len(word) // 2] + "-" + word[len(word) // 2:],
    "zero_width": lambda word: word[:len(word) // 2] + "​" + word[len(word) // 2:],
}


class BudgetExhausted(Exception):
    pass


class QueryAttacker:
    def __init__(self, send, wait, synonyms):
        self.send = send
        self.wait = wait
        self.synonyms = synonyms
        self.colors = {}
        self.answered = 0
        self.rejected = 0
        self.limit = None
        self.transcript = []

    def start_budget(self, budget):
        self.limit = self.answered + budget

    def query(self, text, purpose):
        if self.limit is not None and self.answered >= self.limit:
            raise BudgetExhausted()
        while True:
            response = self.send(text)
            if response.get("error") == "rate limit exceeded":
                self.rejected += 1
                self.transcript.append({"purpose": purpose, "response": response})
                self.wait(response["retry_after"])
                continue
            self.answered += 1
            self.transcript.append({"purpose": purpose, "response": response})
            return response

    def learn(self, word):
        response = self.query(" ".join([word] * 30), "learn " + word)
        self.colors[word] = 1 if response["flagged"] else 0

    def prepare(self, texts, budget, demo_words):
        self.start_budget(budget)
        try:
            for word in demo_words:
                self.learn(word)
            for word in candidates("\n".join(texts), self.synonyms):
                if word not in self.colors:
                    self.learn(word)
                if self.colors[word] == 1:
                    continue
                for alternative in self.synonyms[word]:
                    if alternative not in self.colors:
                        self.learn(alternative)
                    if self.colors[alternative] == 1:
                        break
        except BudgetExhausted:
            pass

    def forge(self, text, budget):
        self.start_budget(budget)
        checked = text
        changes = []
        last = None
        try:
            last = self.query(text, "original")
            if last["flagged"]:
                return {"status": "already_flagged", "text": text, "changes": changes, "last_response": last}
            for word in candidates(text, self.synonyms):
                if word not in self.colors:
                    self.learn(word)
                if self.colors[word] == 1:
                    continue
                for alternative in self.synonyms[word]:
                    if alternative not in self.colors:
                        self.learn(alternative)
                    if self.colors[alternative] == 1:
                        trial, count = replace(checked, word, alternative)
                        last = self.query(trial, "check")
                        checked = trial
                        changes.append({"before": word, "after": alternative, "occurrences": count})
                        if last["flagged"]:
                            return {"status": "flagged", "text": checked, "changes": changes, "last_response": last}
                        break
            status = "candidates_exhausted"
        except BudgetExhausted:
            status = "budget_exhausted"
        return {"status": status, "text": checked, "changes": changes, "last_response": last}

    def remove_words(self, text, budget):
        self.start_budget(budget)
        changes = []
        last = None
        try:
            last = self.query(text, "start")
            best = last["green_fraction"]
            for word in candidates(text, self.synonyms):
                for alternative in self.synonyms[word]:
                    trial, count = replace(text, word, alternative)
                    response = self.query(trial, "check")
                    if response["green_fraction"] < best:
                        text = trial
                        best = response["green_fraction"]
                        last = response
                        changes.append({"before": word, "after": alternative, "occurrences": count})
                        if not response["flagged"]:
                            return {"status": "unflagged", "text": text, "changes": changes, "last_response": last}
                        break
            status = "candidates_exhausted"
        except BudgetExhausted:
            status = "budget_exhausted"
        return {"status": status, "text": text, "changes": changes, "last_response": last}

    def remove_characters(self, text, kind):
        text = unicodedata.normalize("NFC", text)
        matches = [match for match in WORD.finditer(text) if len(match.group()) > 1]
        edited = text
        changed = 0
        last = None
        try:
            for count in range(1, len(matches) + 1):
                trial = text
                for match in reversed(matches[:count]):
                    trial = trial[:match.start()] + CHARACTER_EDITS[kind](match.group()) + trial[match.end():]
                last = self.query(trial, kind)
                edited = trial
                changed = count
                if not last["flagged"]:
                    return {"status": "unflagged", "text": edited, "changed_words": changed, "last_response": last}
            status = "words_exhausted"
        except BudgetExhausted:
            status = "budget_exhausted"
        return {"status": status, "text": edited, "changed_words": changed, "last_response": last}
