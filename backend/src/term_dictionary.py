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
        self.the_terms = set()  # spellings whose leading "The" is optional ("The Barrens")
        # first two sound-key characters -> compact length -> [(compact, key, spelling, matchers)]
        self.buckets = {}
        for term in data.get("terms", []):
            if term.startswith("The "):
                # Match without "the"; a spoken "the" stays as the speaker said it.
                term = term[4:]
                self.the_terms.add(term)
            words = tuple(filter(None, map(_norm, term.split())))
            self.terms[words] = term
            compact = "".join(words)
            key = _sound(compact)
            # Matchers keep each term's precomputed side, so a comparison only indexes the span.
            matchers = (difflib.SequenceMatcher(None, "", compact), difflib.SequenceMatcher(None, "", key))
            self.buckets.setdefault(key[:2], {}).setdefault(len(compact), []).append(
                (compact, key, term, matchers))
        self.protected = {_norm(word): word for word in data.get("protected", [])}
        self.mishearings = {}
        for entry in data.get("mishearings", []):
            if entry["term"].startswith("The "):
                entry = {**entry, "term": entry["term"][4:]}  # Same optional "the" as terms.
                self.the_terms.add(entry["term"])
            self.mishearings[tuple(map(_norm, entry["heard"].split()))] = entry
        self.max_words = max(map(len, [*self.terms, *self.mishearings]), default=1) + 2
        # Misheard first words that select a chat channel ("guide" -> guild).
        self.first_word_channels = {_norm(word): channel
                                    for word, channel in data.get("first_word_channels", {}).items()}

    @classmethod
    def load(cls, path):
        with open(path, encoding="utf-8") as handle:
            return cls(json.load(handle))

    def correct(self, text, casing="game"):
        """Return text with game terms in their game spelling ("game"), lowercased ("lower"), or unchanged ("off")."""
        if casing not in ("game", "lower", "off"):
            raise ValueError(f"Unknown term casing: {casing!r}")
        if casing == "off" or not text:
            return text
        tokens, words, possessive = self._tokens(text)
        replacements, conditional_found, term_count = [], [], 0
        i = 0
        while i < len(tokens):
            match = self._match(words, possessive, i)
            if match is None:
                i += 1
                continue
            size, spelling, conditional = match
            first, last = tokens[i], tokens[i + size - 1]
            if casing == "lower":
                spelling = spelling.lower()
            elif spelling.islower():
                spelling = first[3]  # A lowercase game spelling (prot) keeps the speaker's capital.
            if conditional:
                conditional_found.append(len(replacements))
            else:
                term_count += 1
            replacements.append((first[0] + len(first[2]), last[1] - len(last[4]), spelling))
            i += size
        # A mishearing rule that needs context only applies when the message has two other game terms.
        if term_count < 2:
            replacements = [r for n, r in enumerate(replacements) if n not in conditional_found]
        for begin, end, spelling in reversed(replacements):
            text = text[:begin] + spelling + text[end:]
        return text

    @staticmethod
    def _tokens(text):
        """(start, end, lead, core, trail) per whitespace token, normalized cores, and possessive flags."""
        tokens = []
        for token in re.finditer(r"\S+", text):
            value = token.group()
            lead = re.match(r"^\W*", value).group()
            trail = re.search(r"(?:['\u2019]s)?\W*$", value[len(lead):]).group()  # A possessive 's is trail.
            tokens.append((token.start(), token.end(), lead, value[len(lead):len(value) - len(trail)], trail))
        words = [_norm(core) for _, _, _, core, _ in tokens]
        possessive = [bool(re.match(r"['\u2019]s", trail)) for *_, trail in tokens]
        return tokens, words, possessive

    def starts_with_term(self, text):
        """Whether text begins with a game term in its game spelling ("Elwynn Forest's ...", "The Barrens ...")."""
        tokens, words, possessive = self._tokens(text)
        start = 1 if words[:1] == ["the"] and len(words) > 1 and tokens[0][3] == "The" else 0
        match = words and self._match(words, possessive, start)
        return (bool(match) and not match[2] and (not start or match[1] in self.the_terms)
                and tokens[start][3] == match[1].split()[0])

    def _match(self, words, possessive, start):
        """Best (size, spelling, needs_context) for a span starting at start, or None."""
        if not words[start]:
            return None
        limit = min(self.max_words, len(words) - start)
        for size in range(1, limit + 1):
            if not words[start + size - 1]:
                limit = size - 1
                break
            if possessive[start + size - 1]:
                limit = size  # A possessive ends a name.
                break
        # An exact multi-word term beats a shorter protected word or mishearing at the same start.
        for size in range(limit, 1, -1):
            span = tuple(words[start:start + size])
            if span in self.terms:
                return size, self.terms[span], False
        if words[start] in self.protected:
            return 1, self.protected[words[start]], False
        best = None
        for size in range(1, limit + 1):
            span = tuple(words[start:start + size])
            if any(word in self.protected for word in span):
                break
            if span in self.mishearings:
                entry = self.mishearings[span]
                return size, entry["term"], bool(entry.get("needs_context"))
            if span in self.terms:
                best = (1.0, size, self.terms[span])
                continue
            compact = "".join(span)
            key = _sound(compact)
            lengths = self.buckets.get(key[:2], {})
            # Beyond a quarter length gap the penalty alone keeps a candidate below the threshold.
            for length in range(-(-len(compact) * 3 // 4), len(compact) * 4 // 3 + 1):
                gap = abs(len(compact) - length) / max(len(compact), length)
                penalty = 0.6 * gap + (0.1 if length < 6 else 0)  # Short names need stronger evidence.
                # Upper bound of the spelling ratio from lengths alone.
                spelling_bound = 2 * min(len(compact), length) / (len(compact) + length)
                for term_compact, term_key, spelling, matchers in lengths.get(length, ()):
                    sound_bound = 2 * min(len(key), len(term_key)) / (len(key) + len(term_key) or 1)
                    if (spelling_bound + sound_bound) / 2 - penalty < _THRESHOLD:
                        continue
                    # A tie goes to the longer span ("storm wind city" is Stormwind City).
                    score = self._score(span, compact, key, term_compact, spelling, matchers,
                                        penalty, best and best[0], bool(best) and size > best[1])
                    if score is not None:
                        best = (score, size, spelling)
        return best and (best[1], best[2], False)

    @staticmethod
    def _score(span, compact, key, term_compact, spelling, matchers, penalty, best, wins_tie):
        """Fuzzy score of a span against a term, or None unless it reaches the threshold and beats best."""
        def reaches(spelling_ratio, sound_ratio):
            score = (spelling_ratio + sound_ratio) / 2 - penalty
            return score >= _THRESHOLD and (best is None or score > best or (wins_tie and score == best))
        if compact.endswith("s") and not term_compact.endswith("s"):
            return None  # Never drop a plural s ("iron forges" is not Ironforge).
        term_words = spelling.lower().split()
        if ((span[0] in _EDGE_WORDS and term_words[0] != span[0])
                or (span[-1] in _EDGE_WORDS and term_words[-1] != span[-1])):
            return None
        spelling_match, sound_match = matchers
        spelling_match.set_seq1(compact)
        sound_match.set_seq1(key)
        # Each ratio starts as an upper bound (quick_ratio) and is refined only while the
        # candidate can still win, so results match computing both ratios outright.
        spelling_ratio = 1.0
        sound_ratio = sound_match.quick_ratio()
        if not reaches(spelling_ratio, sound_ratio):
            return None
        spelling_ratio = spelling_match.quick_ratio()
        if not reaches(spelling_ratio, sound_ratio):
            return None
        sound_ratio = sound_match.ratio()
        if not reaches(spelling_ratio, sound_ratio):
            return None
        spelling_ratio = spelling_match.ratio()
        if not reaches(spelling_ratio, sound_ratio):
            return None
        # The last spoken word must sound like the term's ending, so a match never swallows a
        # different word ("storm winds gate" is not Stormwind City).
        if len(span) > 1 and difflib.SequenceMatcher(
                None, span[-1], term_compact[-len(span[-1]):]).ratio() <= 0.5:
            return None
        return (spelling_ratio + sound_ratio) / 2 - penalty
