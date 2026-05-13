"""Highscore storage."""

from __future__ import annotations

import json
import os
import tempfile
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass
from typing import Any, List

from config import MAX_HIGHSCORES
from exceptions import StorageError


@dataclass
class ScoreEntry:
    name: str
    score: int


class HighscoreStorage(ABC):
    @abstractmethod
    def load(self) -> List[ScoreEntry]:
        """Return saved player scores."""

    @abstractmethod
    def save(self, scores: List[ScoreEntry]) -> None:
        """Save ranked player scores."""


class JsonHighscoreRepository(HighscoreStorage):
    def __init__(self, path: str, max_scores: int = MAX_HIGHSCORES) -> None:
        self._path = path
        self._max  = max_scores

    def load(self) -> List[ScoreEntry]:
        if not os.path.exists(self._path):
            return []
        try:
            with open(self._path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except OSError as e:
            raise StorageError(f"Could not read highscore file: {e}") from e
        except json.JSONDecodeError as e:
            raise StorageError("Highscore file has invalid JSON.") from e
        if not isinstance(data, list):
            raise StorageError("Expected a JSON list of highscore records.")
        return self._validate_scores([self._parse_entry(item) for item in data])

    def save(self, scores: List[ScoreEntry]) -> None:
        clean     = self._validate_scores(scores)
        directory = os.path.dirname(os.path.abspath(self._path)) or "."
        tmp_path: str | None = None
        try:
            fd, tmp_path = tempfile.mkstemp(
                prefix="highscores_", suffix=".tmp", dir=directory, text=True,
            )
            with os.fdopen(fd, "w", encoding="utf-8") as tmp:
                json.dump([asdict(e) for e in clean], tmp, ensure_ascii=False, indent=2)
            os.replace(tmp_path, self._path)
            tmp_path = None
        except OSError as e:
            if tmp_path:
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass
            raise StorageError(f"Could not save highscore file: {e}") from e

    def load_or_empty(self) -> List[ScoreEntry]:
        try:
            return self.load()
        except StorageError:
            return []

    # ── one-entry-per-player upsert ───────────────────────────────────────────
    @staticmethod
    def upsert_best(
        existing:    List[ScoreEntry],
        player_name: str,
        new_score:   int,
        limit:       int,
    ) -> List[ScoreEntry]:
        """Keep exactly one entry per player (case-insensitive), always the best score.

        After updating, the list is sorted descending and trimmed to *limit*.
        """
        name_lower = player_name.strip().lower() or "гравець"
        # build a dict  lower_name → ScoreEntry  so each player has one slot
        by_name: dict[str, ScoreEntry] = {}
        for entry in existing:
            key = entry.name.strip().lower()
            if key not in by_name or entry.score > by_name[key].score:
                by_name[key] = entry

        # upsert current player
        canonical_name = player_name.strip() or "Гравець"
        if name_lower in by_name:
            if new_score > by_name[name_lower].score:
                by_name[name_lower] = ScoreEntry(canonical_name, int(new_score))
        else:
            by_name[name_lower] = ScoreEntry(canonical_name, int(new_score))

        merged = sorted(by_name.values(), key=lambda e: e.score, reverse=True)
        return merged[:limit]

    # kept for backward-compat (used by non-Json storage path in game.py)
    @staticmethod
    def merge_and_rank(
        existing:    List[ScoreEntry],
        player_name: str,
        new_score:   int,
        limit:       int,
    ) -> List[ScoreEntry]:
        return JsonHighscoreRepository.upsert_best(existing, player_name, new_score, limit)

    @staticmethod
    def best_for_player(scores: List[ScoreEntry], player_name: str) -> int:
        name_lower = player_name.strip().lower()
        matches    = [e.score for e in scores if e.name.strip().lower() == name_lower]
        return max(matches, default=0)

    # ── internal ──────────────────────────────────────────────────────────────
    def _parse_entry(self, item: Any) -> ScoreEntry:
        if isinstance(item, int):
            return ScoreEntry("Player", item)
        if isinstance(item, dict):
            name = str(item.get("name", "Player")).strip() or "Player"
            try:
                score = int(item.get("score", 0))
            except (TypeError, ValueError) as e:
                raise StorageError("Score must be an integer.") from e
            return ScoreEntry(name[:24], score)
        raise StorageError("Highscore entries must be objects or integers.")

    def _validate_scores(self, scores: List[ScoreEntry]) -> List[ScoreEntry]:
        out: List[ScoreEntry] = []
        for entry in scores:
            score = int(entry.score)
            if not (0 <= score <= 10_000_000):
                raise StorageError("Score value must be in range 0..10000000.")
            name = entry.name.strip() or "Player"
            out.append(ScoreEntry(name[:24], score))
        out.sort(key=lambda e: e.score, reverse=True)
        return out