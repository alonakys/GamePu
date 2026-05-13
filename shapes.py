"""Shape hierarchy: replaces all shape-string if/else branches."""

from __future__ import annotations

import math
from abc import ABC, abstractmethod

import pygame


class Shape(ABC):
    """Base class for every falling-item shape.

    Subclasses carry both the *visual* logic (how to draw themselves) and
    the *game-rule* data (score value, weight, side-speed multiplier, colour).
    """

    # ── game-rule data (override in each subclass) ──────────────────────────
    label: str          # display label in Ukrainian stats
    value: int          # score delta when caught
    weight: float       # affects fall speed and item size
    side: float         # horizontal-speed multiplier
    color: tuple[int, int, int]

    # ── drawing ──────────────────────────────────────────────────────────────
    @abstractmethod
    def draw(
        self,
        surface: pygame.Surface,
        rect: pygame.Rect,
        border_color: tuple | None = None,
        border_width: int = 0,
    ) -> None:
        """Render the shape onto *surface* inside *rect*."""

    # ── helpers shared across subclasses ─────────────────────────────────────
    @classmethod
    def name(cls) -> str:
        """Lower-case identifier used as dict key (matches old ITEM_SHAPES strings)."""
        return cls.__name__.lower()


# ─────────────────────────────────────────────────────────────────────────────
# Concrete shapes
# ─────────────────────────────────────────────────────────────────────────────

class Circle(Shape):
    label = "Кола"
    value = 3
    weight = 0.85
    side = 1.45
    color = (135, 206, 235)

    def draw(
        self,
        surface: pygame.Surface,
        rect: pygame.Rect,
        border_color: tuple | None = None,
        border_width: int = 0,
    ) -> None:
        pygame.draw.ellipse(surface, self.color, rect)
        if border_color and border_width > 0:
            pygame.draw.ellipse(surface, border_color, rect, border_width)


class Square(Shape):
    label = "Квадрати"
    value = 5
    weight = 1.25
    side = 0.75
    color = (144, 238, 144)

    def draw(
        self,
        surface: pygame.Surface,
        rect: pygame.Rect,
        border_color: tuple | None = None,
        border_width: int = 0,
    ) -> None:
        pygame.draw.rect(surface, self.color, rect, border_radius=4)
        if border_color and border_width > 0:
            pygame.draw.rect(surface, border_color, rect, border_width, border_radius=4)


class Star(Shape):
    label = "Зірки"
    value = 10
    weight = 1.0
    side = 1.1
    color = (255, 215, 0)

    @staticmethod
    def _points(rect: pygame.Rect) -> list[tuple[int, int]]:
        center = rect.center
        outer = min(rect.width, rect.height) / 2
        inner = outer * 0.45
        pts = []
        for i in range(10):
            angle = -math.pi / 2 + i * math.pi / 5
            r = outer if i % 2 == 0 else inner
            pts.append((
                int(center[0] + math.cos(angle) * r),
                int(center[1] + math.sin(angle) * r),
            ))
        return pts

    def draw(
        self,
        surface: pygame.Surface,
        rect: pygame.Rect,
        border_color: tuple | None = None,
        border_width: int = 0,
    ) -> None:
        pts = self._points(rect)
        pygame.draw.polygon(surface, self.color, pts)
        if border_color and border_width > 0:
            pygame.draw.polygon(surface, border_color, pts, border_width)


class Triangle(Shape):
    label = "Трикутники"
    value = -4
    weight = 1.1
    side = 1.25
    color = (255, 99, 71)

    @staticmethod
    def _points(rect: pygame.Rect) -> list[tuple[int, int]]:
        return [
            (rect.centerx, rect.top),
            (rect.left, rect.bottom),
            (rect.right, rect.bottom),
        ]

    def draw(
        self,
        surface: pygame.Surface,
        rect: pygame.Rect,
        border_color: tuple | None = None,
        border_width: int = 0,
    ) -> None:
        pts = self._points(rect)
        pygame.draw.polygon(surface, self.color, pts)
        if border_color and border_width > 0:
            pygame.draw.polygon(surface, border_color, pts, border_width)


# ─────────────────────────────────────────────────────────────────────────────
# Registry  ←  single place that knows all concrete shapes
# ─────────────────────────────────────────────────────────────────────────────

_SHAPE_INSTANCES: list[Shape] = [Circle(), Square(), Star(), Triangle()]

# Ordered list used for spawning / stats iteration (replaces ITEM_SHAPES)
ALL_SHAPES: list[Shape] = _SHAPE_INSTANCES

# Mapping  str → Shape instance  (replaces the old SHAPE_RULES / SHAPE_STATS dicts)
SHAPE_BY_NAME: dict[str, Shape] = {s.name(): s for s in _SHAPE_INSTANCES}