import math
from collections import deque
from copy import deepcopy
import numpy as np
import pandas as pd
from .config import (INITIAL_QUESTIONS, DETAIL_QUESTIONS, TARGET_QUESTIONS, SOFT_LIMIT_QUESTIONS, MIN_ANSWERED,
                     SAME_ANSWER_LIMIT)
from .question_texts import QUESTION_TEXTS

PHASES = ("Pertanyaan awal", "Pendalaman", "Antisipasi")
INITIAL_KEYWORDS = ("turn_on", "wont_turn_on", "phone_dead", "cannot_charge", "does_not_charge", "screen_no_image", "system_lag")


def class_profile(X, y):
    """P(gejala = Ya | kelas) dengan smoothing Laplace. Baris = kelas, kolom = gejala."""
    X = pd.DataFrame(X)
    labels = np.asarray(y).astype(str)
    counts = X.groupby(labels).sum()
    sizes = pd.Series(labels).value_counts().reindex(counts.index)
    return counts.add(1).div(sizes + 2, axis=0)


class Questionnaire:
    """Pertanyaan mengerucut: 5 awal (luas) -> 10 pendalaman (membedakan kandidat teratas) -> 5 antisipasi
    (memeriksa kemungkinan lain). Tanpa profile, pertanyaan diurutkan sesuai kolom."""

    def __init__(self, feature_names, device_type, profile=None):
        self.feature_names = list(feature_names)
        self.device_type = device_type
        self.classes = []
        self.prob = []
        if profile is not None:
            self.classes = list(profile.index)
            self.prob = [[float(profile.loc[kelas, fitur]) for fitur in self.feature_names] for kelas in self.classes]
        self.answers = {}
        self.asked_order = []
        self.queue = deque(self._initial_features())
        self.snapshots = []

    @property
    def phase(self):
        asked = len(self.asked_order)
        if asked < INITIAL_QUESTIONS:
            return PHASES[0]
        if asked < INITIAL_QUESTIONS + DETAIL_QUESTIONS:
            return PHASES[1]
        return PHASES[2]

    def _initial_features(self):
        if not self.prob:
            ranked = [f for f in self.feature_names if any(k in f.lower() for k in INITIAL_KEYWORDS)]
            rest = [f for f in self.feature_names if f not in ranked]
            return (ranked + rest)[:INITIAL_QUESTIONS]
        n_class = len(self.classes)
        weight = [[1.0] * n_class for _ in range(n_class)]
        chosen = []
        while len(chosen) < INITIAL_QUESTIONS:
            best, best_gain = None, -1.0
            for j in range(len(self.feature_names)):
                if j in chosen:
                    continue
                gain = 0.0
                for a in range(n_class):
                    for b in range(a + 1, n_class):
                        gain += weight[a][b] * abs(self.prob[a][j] - self.prob[b][j])
                if gain > best_gain:
                    best, best_gain = j, gain
            chosen.append(best)
            for a in range(n_class):
                for b in range(a + 1, n_class):
                    weight[a][b] *= 1 - abs(self.prob[a][best] - self.prob[b][best])
        return [self.feature_names[j] for j in chosen]

    def posterior(self):
        logs = []
        for c in range(len(self.classes)):
            total = 0.0
            for feature, value in self.answers.items():
                if value is not None:
                    p = self.prob[c][self.feature_names.index(feature)]
                    total += math.log(p if value == 1 else 1 - p)
            logs.append(total)
        scores = [math.exp(x - max(logs)) for x in logs]
        return [x / sum(scores) for x in scores]

    def _best_unasked(self):
        post = self.posterior()
        ranking = sorted(range(len(post)), key=post.__getitem__, reverse=True)
        best, best_score = None, -1.0
        for j, feature in enumerate(self.feature_names):
            if feature in self.answers:
                continue
            score = 0.0
            if self.phase == PHASES[1]:
                top = ranking[:3]
                for x in range(len(top)):
                    for y in range(x + 1, len(top)):
                        score += (post[top[x]] + 0.05) * (post[top[y]] + 0.05) * abs(self.prob[top[x]][j] - self.prob[top[y]][j])
            else:
                for rank, c in enumerate(ranking[1:4], 1):
                    score = max(score, max(self.prob[c][j] - self.prob[ranking[0]][j], 0) / (rank + 1))
            if score > best_score:
                best, best_score = feature, score
        return best

    def question(self, feature):
        text, help_text, example = QUESTION_TEXTS.get(self.device_type, {}).get(feature, (feature + "?", "", ""))
        return {"feature": feature, "text": text, "help": help_text, "example": example}

    def available(self):
        if len(self.asked_order) >= SOFT_LIMIT_QUESTIONS:
            return None
        while self.queue and self.queue[0] in self.answers:
            self.queue.popleft()
        if self.queue:
            return self.queue[0]
        if len(self.answers) >= len(self.feature_names):
            return None
        if not self.prob:
            for feature in self.feature_names:
                if feature not in self.answers:
                    return feature
        return self._best_unasked()

    def answer(self, feature, value):
        if feature not in self.feature_names or value not in (0, 1, None):
            raise ValueError("Fitur atau jawaban tidak valid.")
        self.snapshots.append((deepcopy(self.answers), list(self.asked_order), list(self.queue)))
        if feature not in self.asked_order:
            self.asked_order.append(feature)
        self.answers[feature] = value
        if self.queue and self.queue[0] == feature:
            self.queue.popleft()
        return self.available()

    def undo(self):
        if not self.snapshots:
            return False
        self.answers, self.asked_order, queued = self.snapshots.pop()
        self.queue = deque(queued)
        return True

    def review(self):
        return [{"feature": f, "question": self.question(f)["text"], "answer": self.answers.get(f)} for f in self.asked_order]

    def input_frame(self):
        row = [np.nan if self.answers.get(name) is None else float(self.answers[name]) for name in self.feature_names]
        return pd.DataFrame([row], columns=self.feature_names)

    def is_same_answer_spam(self):
        """True bila semua jawaban sampai batas SAME_ANSWER_LIMIT persis sama (Ya semua, Tidak semua, atau Tidak yakin semua)."""
        return len(self.asked_order) >= SAME_ANSWER_LIMIT and len(set(self.answers.values())) == 1

    def result_blocker(self):
        """Alasan hasil belum boleh dibuat, atau None bila jawaban cukup dan masuk akal."""
        known = [value for value in self.answers.values() if value is not None]
        if self.answers and not known:
            return "Semua jawabanmu Tidak yakin, jadi belum ada informasi untuk dianalisis."
        if len(known) < MIN_ANSWERED:
            return f"Jawab minimal {MIN_ANSWERED} pertanyaan dengan Ya atau Tidak."
        if all(value == 1 for value in known):
            return "Semua jawabanmu Ya. Tidak mungkin semua gejala muncul bersamaan, periksa lagi jawabanmu."
        if all(value == 0 for value in known):
            return "Semua jawabanmu Tidak, jadi tidak ada gejala yang bisa dianalisis. Periksa lagi jawabanmu."
        return None

    @property
    def answered_count(self):
        return sum(value is not None for value in self.answers.values())

    @property
    def unknown_count(self):
        return len(self.feature_names) - self.answered_count

    @property
    def coverage(self):
        return self.answered_count / len(self.feature_names) if self.feature_names else 0.0

    def limit_state(self):
        count = len(self.asked_order)
        return {"target_reached": count == TARGET_QUESTIONS, "soft_limit_reached": count == SOFT_LIMIT_QUESTIONS}
