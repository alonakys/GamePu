"""Game entities."""

from __future__ import annotations

from dataclasses import dataclass

import pygame

from shapes import Shape


@dataclass
class FallingItem:
    rect: pygame.Rect
    shape: Shape           # ← Shape instance, not a string
    speed: float
    horizontal_speed: float
    on_floor: bool = False

    # Convenience properties so the rest of the code stays readable
    @property
    def value(self) -> int:
        return self.shape.value

    @property
    def color(self) -> tuple:
        return self.shape.color

    def fall(self, dt: float, width: int, floor_y: int) -> None:
        if self.on_floor:
            self.rect.x += int(self.horizontal_speed * dt)
            return

        self.rect.y += int(self.speed * dt)
        self.rect.x += int(self.horizontal_speed * dt)

        if self.rect.bottom >= floor_y:
            self.rect.bottom = floor_y
            self.on_floor = True
            direction = -1 if self.rect.centerx < width // 2 else 1
            self.horizontal_speed = direction * max(abs(self.horizontal_speed), 140)
            return

        if self.rect.left <= 0:
            self.rect.left = 0
            self.horizontal_speed = abs(self.horizontal_speed)
        elif self.rect.right >= width:
            self.rect.right = width
            self.horizontal_speed = -abs(self.horizontal_speed)


@dataclass
class StoredItem:
    surface: pygame.Surface
    offset: tuple


# ─── drawing helpers ─────────────────────────────────────────────────────────

def draw_shape(
    surface: pygame.Surface,
    shape: Shape,
    rect: pygame.Rect,
    border_color: tuple | None = None,
    border_width: int = 0,
) -> None:
    """Delegate rendering to the Shape instance — zero if/else."""
    shape.draw(surface, rect, border_color, border_width)


def make_backpack_item_surface(shape: Shape, angle: int, icon_size: int = 18) -> pygame.Surface:
    """Render *shape* rotated by *angle* degrees into a square surface of *icon_size* px."""
    base_surface = pygame.Surface((icon_size, icon_size), pygame.SRCALPHA)
    shape.draw(base_surface, pygame.Rect(1, 1, icon_size - 2, icon_size - 2))
    return pygame.transform.rotate(base_surface, angle)