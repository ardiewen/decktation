"""Correct misrecognized game terms in a transcript using a static per-game dictionary."""
import difflib
import json
import re

# Words a fuzzy match may not absorb at its edges unless the term itself starts or ends with them.
_EDGE_WORDS = {"a", "an", "and", "at", "by", "for", "from", "i", "in", "into", "is", "it",
               "me", "my", "of", "on", "or", "the", "to", "we", "with", "you"}
_THRESHOLD = 0.8


def _norm(word):
    return re.sub(r"[^a-z0-9]", "", word.lower())


def _sound(text):
    """Rough English sound key: similar-sounding spellings collapse to the same consonants."""
    text = re.sub(r"[^a-z]", "", text.lower())
    for pattern, sound in (("ph", "f"), ("ck", "k"), ("c(?=[eiy])", "s"), ("c", "k"),
                           ("q", "k"), ("z", "s"), ("x", "ks"), ("y", "i")):
        text = re.sub(pattern, sound, text)
    text = re.sub(r"(.)\1+", r"\1", text)
    if not text:
        return ""
    return ("A" if text[0] in "aeiou" else text[0]) + re.sub(r"[aeiou]", "", text[1:])


class TermDictionary:
    def __init__(self, data):
        self.terms = {}  # normalized words tuple -> game spelling
        self.buckets = {}  # first two sound-key characters -> [(compact, key, spelling)]
        for term in data.get("terms", []):
            words = tuple(filter(None, map(_norm, term.split())))
            self.terms[words] = term
            compact = "".join(words)
            key = _sound(compact)
            self.buckets.setdefault(key[:2], []).append((compact, key, term))
        self.protected = {_norm(word): word for word in data.get("protected", [])}
        self.mishearings = {
            tuple(map(_norm, entry["heard"].split())): entry for entry in data.get("mishearings", [])
        }
        self.max_words = max(map(len, [*self.terms, *self.mishearings]), default=1) + 2

    @classmethod
    def load(cls, path):
        with open(path, encoding="utf-8") as handle:
            return cls(json.load(handle))

    def correct(self, text, casing="game"):
        """Return text with game terms in their game spelling ("game"), lowercased ("lower"), or unchanged ("off")."""
        if casing == "off" or not text:
            return text
        tokens = text.split()
        words = [_norm(token) for token in tokens]
        out, needs_context, found_term = [], [], False
        i = 0
        while i < len(tokens):
            match = self._match(words, i)
            if match is None:
                out.append(tokens[i])
                i += 1
                continue
            size, spelling, conditional = match
            lead = re.match(r"^[^\w']*", tokens[i]).group()
            trail = re.search(r"[^\w']*$", tokens[i + size - 1]).group()
            spelling = spelling.lower() if casing == "lower" else spelling
            if conditional:
                needs_context.append((len(out), " ".join(tokens[i:i + size])))
            else:
                found_term = True
            out.append(lead + spelling + trail)
            i += size
        # A mishearing rule that needs context only applies when the message has another game term.
        if not found_term:
            for position, original in needs_context:
                out[position] = original
        return " ".join(out)

    def _match(self, words, start):
        """Best (size, spelling, needs_context) for a span starting at start, or None."""
        if not words[start]:
            return None
        if words[start] in self.protected:
            return 1, self.protected[words[start]], False
        best = None
        for size in range(1, min(self.max_words, len(words) - start) + 1):
            span = tuple(words[start:start + size])
            if not all(span) or any(word in self.protected for word in span):
                break
            if span in self.mishearings:
                entry = self.mishearings[span]
                return size, entry["term"], bool(entry.get("needs_context"))
            if span in self.terms:
                best = (1.0, size, self.terms[span])
                continue
            compact = "".join(span)
            key = _sound(compact)
            for term_compact, term_key, spelling in self.buckets.get(key[:2], ()):
                term_words = spelling.lower().split()
                if ((span[0] in _EDGE_WORDS and term_words[0] != span[0])
                        or (span[-1] in _EDGE_WORDS and term_words[-1] != span[-1])):
                    continue
                length_gap = abs(len(compact) - len(term_compact)) / max(len(compact), len(term_compact))
                if length_gap > 1 / 3:
                    continue  # The length penalty alone keeps it below the threshold.
                score = (difflib.SequenceMatcher(None, compact, term_compact).ratio()
                         + difflib.SequenceMatcher(None, key, term_key).ratio()) / 2
                score -= 0.6 * length_gap
                if len(term_compact) < 6:
                    score -= 0.1  # Short names need stronger evidence.
                if score >= _THRESHOLD and (best is None or score > best[0]):
                    best = (score, size, spelling)
        return best and (best[1], best[2], False)
