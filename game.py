"""Pygame game loop and rendering."""

from __future__ import annotations

import random
from typing import List

import pygame

from config import (
    BACKGROUND_COLOR,
    BACKPACK_BORDER_COLOR,
    BACKPACK_COLOR,
    BACKPACK_HEIGHT,
    BACKPACK_WIDTH,
    FALL_SPEED_MAX,
    FALL_SPEED_MIN,
    FPS,
    GAME_DURATION_SECONDS,
    HEIGHT,
    HORIZONTAL_SPEED_MAX,
    HORIZONTAL_SPEED_MIN,
    ITEM_SIZE,
    MAX_HIGHSCORES,
    MOVE_SPEED,
    SPAWN_INTERVAL_MAX,
    SPAWN_INTERVAL_MIN,
    TEXT_COLOR,
    WIDTH,
    WOLF_COLOR,
    WOLF_HEIGHT,
    WOLF_WIDTH,
)
from entities import FallingItem, StoredItem, draw_shape, make_backpack_item_surface
from exceptions import StorageError
from repository import HighscoreStorage, JsonHighscoreRepository, ScoreEntry
from shapes import ALL_SHAPES, Shape


# ── backpack grid constants ───────────────────────────────────────────────────
# Icon size rendered inside the backpack (must match make_backpack_item_surface)
_BP_ICON     = 18   # px — slightly smaller than the raw 22px so icons don't touch
_BP_GAP_X    =  4   # horizontal gap between icons
_BP_GAP_Y    =  3   # vertical gap between icons
_BP_PAD_X    =  8   # left/right inner padding
_BP_PAD_TOP  = 13   # top inner padding (leaves room for the capacity bar)
_BP_PAD_BOT  =  8   # bottom inner padding

# How many icons fit in one row / column — strictly inside the backpack rect
_BP_STEP_X   = _BP_ICON + _BP_GAP_X                     # 22 px per slot horizontally
_BP_STEP_Y   = _BP_ICON + _BP_GAP_Y                     # 21 px per slot vertically
_BP_COLS: int = max(1, (BACKPACK_WIDTH  - 2 * _BP_PAD_X) // _BP_STEP_X)
_BP_ROWS: int = max(1, (BACKPACK_HEIGHT - _BP_PAD_TOP - _BP_PAD_BOT) // _BP_STEP_Y)
BACKPACK_CAPACITY: int = _BP_COLS * _BP_ROWS

# Centre the grid horizontally inside the backpack
_BP_GRID_W   = _BP_COLS * _BP_STEP_X - _BP_GAP_X        # total grid width
_BP_BASE_X   = (BACKPACK_WIDTH - _BP_GRID_W) // 2


def _backpack_slot_offset(index: int) -> tuple[int, int]:
    """Return (x, y) pixel offset from backpack_rect.topleft for slot *index*.

    Slots fill bottom-to-top so the backpack looks like it's filling up.
    index must be < BACKPACK_CAPACITY.
    """
    row = index // _BP_COLS
    col = index % _BP_COLS
    # row=0 sits at the bottom, row=(_BP_ROWS-1) at the top
    offset_x = _BP_BASE_X + col * _BP_STEP_X
    offset_y = (BACKPACK_HEIGHT - _BP_PAD_BOT - _BP_ICON) - row * _BP_STEP_Y
    return offset_x, offset_y


class GoldenBackpackGame:
    def __init__(self, storage: HighscoreStorage) -> None:
        self._storage = storage

    def run(self) -> None:
        pygame.init()
        screen = pygame.display.set_mode((WIDTH, HEIGHT))
        pygame.display.set_caption("Золотий наплічник")
        clock = pygame.time.Clock()

        font_small  = pygame.font.SysFont("arial", 20)
        font_medium = pygame.font.SysFont("arial", 28, bold=True)
        font_large  = pygame.font.SysFont("arial", 40, bold=True)

        highscores  = self._load_scores_safe()

        player_name = self._ask_player_name(
            screen, clock, font_small, font_medium, font_large, default=""
        )
        if not player_name:
            pygame.quit()
            return

        if not self._show_instructions(screen, clock, font_small, font_medium, font_large):
            pygame.quit()
            return

        running = True
        while running:
            score, caught_stats, end_reason = self._play_round(
                screen, clock, font_small, font_medium, font_large, player_name,
            )

            if end_reason == "quit":
                break

            if end_reason == "restart":
                continue  # skip game-over, go straight to a new round

            # ── update highscores (one entry per player, keep best score) ─────
            highscores = JsonHighscoreRepository.upsert_best(
                highscores, player_name, score, MAX_HIGHSCORES
            )
            player_best = JsonHighscoreRepository.best_for_player(highscores, player_name)
            try:
                self._storage.save(highscores)
            except StorageError:
                pass

            action = self._show_game_over(
                screen, clock, font_small, font_medium, font_large,
                highscores, player_name, player_best, score, caught_stats, end_reason,
            )

            if action == "quit":
                break
            elif action == "change":
                new_name = self._ask_player_name(
                    screen, clock, font_small, font_medium, font_large,
                    default=player_name,
                )
                if new_name is None:
                    break
                player_name = new_name
            # "again" / after "change" → loop

        pygame.quit()

    # ─────────────────────────────────────────────────────────────────────────
    # Round
    # ─────────────────────────────────────────────────────────────────────────

    def _play_round(
        self,
        screen:      pygame.Surface,
        clock:       pygame.time.Clock,
        font_small:  pygame.font.Font,
        font_medium: pygame.font.Font,
        font_large:  pygame.font.Font,
        player_name: str,
    ) -> tuple[int, dict[Shape, int], str]:
        """Play one round. Returns (score, caught_stats, end_reason).

        end_reason: 'time' | 'full' | 'escape' | 'quit' | 'restart'
        """
        score           = 0
        caught_stats    = self._empty_stats()
        items:          List[FallingItem] = []
        backpack_items: List[StoredItem]  = []

        wolf_x = WIDTH // 2
        wolf_y = HEIGHT - 80
        wolf_rect = pygame.Rect(
            wolf_x - WOLF_WIDTH  // 2,
            wolf_y - WOLF_HEIGHT // 2,
            WOLF_WIDTH, WOLF_HEIGHT,
        )
        backpack_rect = pygame.Rect(
            wolf_x - BACKPACK_WIDTH // 2,
            wolf_y - BACKPACK_HEIGHT,
            BACKPACK_WIDTH, BACKPACK_HEIGHT,
        )

        spawn_timer         = 0.0
        next_spawn_interval = random.uniform(SPAWN_INTERVAL_MIN, SPAWN_INTERVAL_MAX)
        elapsed_sec         = 0.0
        end_reason          = "time"
        running_round       = True

        while running_round:
            dt = clock.tick(FPS) / 1000.0

            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    return score, caught_stats, "quit"
                if event.type == pygame.KEYDOWN:
                    if event.key == pygame.K_ESCAPE:
                        return score, caught_stats, "escape"
                    if event.key == pygame.K_p:
                        action = self._show_pause_menu(
                            screen, clock, font_small, font_medium, font_large
                        )
                        if action == "quit":
                            return score, caught_stats, "quit"
                        if action == "finish":
                            return score, caught_stats, "escape"
                        if action == "restart":
                            return score, caught_stats, "restart"

            keys = pygame.key.get_pressed()
            dx   = 0.0
            if keys[pygame.K_LEFT]:  dx -= MOVE_SPEED * dt
            if keys[pygame.K_RIGHT]: dx += MOVE_SPEED * dt
            wolf_rect.x += int(dx)
            wolf_rect.left  = max(0, wolf_rect.left)
            wolf_rect.right = min(WIDTH, wolf_rect.right)
            backpack_rect.centerx = wolf_rect.centerx

            elapsed_sec += dt
            time_left    = max(0, int(GAME_DURATION_SECONDS - elapsed_sec))
            if elapsed_sec >= GAME_DURATION_SECONDS:
                end_reason    = "time"
                running_round = False

            spawn_timer += dt
            if spawn_timer >= next_spawn_interval:
                spawn_timer         = 0.0
                next_spawn_interval = random.uniform(SPAWN_INTERVAL_MIN, SPAWN_INTERVAL_MAX)
                items.append(self._create_item())

            for item in items:
                item.fall(dt, WIDTH, HEIGHT)

            collected: List[FallingItem] = []
            for item in items:
                if item.rect.colliderect(backpack_rect):
                    collected.append(item)
                    score = max(0, score + item.value)
                    caught_stats[item.shape] += 1

                    if item.value > 0 and len(backpack_items) < BACKPACK_CAPACITY:
                        angle  = random.choice([-45, -20, 20, 45])
                        surf   = make_backpack_item_surface(item.shape, angle, _BP_ICON)
                        offset = _backpack_slot_offset(len(backpack_items))
                        backpack_items.append(StoredItem(surface=surf, offset=offset))

                        if len(backpack_items) >= BACKPACK_CAPACITY:
                            # render the full backpack, then wait for Enter
                            self._render_playfield(
                                screen, font_small, font_medium, font_large, player_name,
                                wolf_rect, backpack_rect, backpack_items, [],
                                caught_stats, score, time_left, backpack_full=True,
                            )
                            self._wait_for_enter(screen, clock, font_large)
                            return score, caught_stats, "full"

            items = [
                item for item in items
                if item not in collected
                and (not item.on_floor or (item.rect.right >= 0 and item.rect.left <= WIDTH))
            ]

            self._render_playfield(
                screen, font_small, font_medium, font_large, player_name,
                wolf_rect, backpack_rect, backpack_items, items,
                caught_stats, score, time_left,
            )

        return score, caught_stats, end_reason

    # ─────────────────────────────────────────────────────────────────────────
    # Screens
    # ─────────────────────────────────────────────────────────────────────────

    def _wait_for_enter(
        self,
        screen:     pygame.Surface,
        clock:      pygame.time.Clock,
        font_large: pygame.font.Font,
    ) -> None:
        """Freeze the current screen and wait until the player presses Enter."""
        snapshot = screen.copy()
        while True:
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    return
                if event.type == pygame.KEYDOWN:
                    if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_ESCAPE):
                        return
            screen.blit(snapshot, (0, 0))
            # pulsing hint at the bottom
            hint = font_large.render("Натисни Enter →", True, (255, 220, 60))
            screen.blit(hint, hint.get_rect(center=(WIDTH // 2, HEIGHT - 56)))
            pygame.display.flip()
            clock.tick(FPS)

    def _ask_player_name(
        self,
        screen:      pygame.Surface,
        clock:       pygame.time.Clock,
        font_small:  pygame.font.Font,
        font_medium: pygame.font.Font,
        font_large:  pygame.font.Font,
        default:     str = "",
    ) -> str | None:
        name = default
        while True:
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    return None
                if event.type == pygame.KEYDOWN:
                    if event.key == pygame.K_ESCAPE:
                        return None
                    if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                        return name.strip() or "Гравець"
                    if event.key == pygame.K_BACKSPACE:
                        name = name[:-1]
                    elif event.unicode and len(name) < 24 and event.unicode.isprintable():
                        name += event.unicode

            screen.fill(BACKGROUND_COLOR)
            title = font_large.render("Золотий наплічник", True, TEXT_COLOR)
            screen.blit(title, title.get_rect(center=(WIDTH // 2, 120)))
            self._draw_player(screen, pygame.Rect(WIDTH // 2 - 45, 155, 90, 58))

            label = font_medium.render("Введіть ім'я гравця:", True, TEXT_COLOR)
            screen.blit(label, label.get_rect(center=(WIDTH // 2, 250)))

            input_rect = pygame.Rect(WIDTH // 2 - 170, 290, 340, 48)
            pygame.draw.rect(screen, (55, 55, 70), input_rect, border_radius=8)
            pygame.draw.rect(screen, BACKPACK_BORDER_COLOR, input_rect, 2, border_radius=8)
            name_text = font_medium.render(name if name else "Гравець", True, TEXT_COLOR)
            screen.blit(name_text, (input_rect.left + 16, input_rect.top + 8))

            hint = font_small.render("Enter - далі, Esc - вийти", True, TEXT_COLOR)
            screen.blit(hint, hint.get_rect(center=(WIDTH // 2, 380)))
            pygame.display.flip()
            clock.tick(FPS)

    def _show_instructions(
        self,
        screen:      pygame.Surface,
        clock:       pygame.time.Clock,
        font_small:  pygame.font.Font,
        font_medium: pygame.font.Font,
        font_large:  pygame.font.Font,
    ) -> bool:
        lines = [
            "Стрілки вліво/вправо — рух героя.",
            "P — пауза.  Esc — завершити раунд і показати рекорди.",
            f"Наплічник вміщає {BACKPACK_CAPACITY} предметів — заповни його!",
        ] + [
            f"{shape.label}: {'+'if shape.value>0 else ''}{shape.value}"
            f"  —  {self._shape_hint(shape)}"
            for shape in ALL_SHAPES
        ]
        while True:
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    return False
                if event.type == pygame.KEYDOWN:
                    if event.key == pygame.K_ESCAPE:
                        return False
                    if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                        return True

            screen.fill(BACKGROUND_COLOR)
            title = font_large.render("Правила гри", True, TEXT_COLOR)
            screen.blit(title, title.get_rect(center=(WIDTH // 2, 75)))

            y = 140
            for line in lines:
                screen.blit(font_small.render(line, True, TEXT_COLOR), (90, y))
                y += 36

            for index, shape in enumerate(ALL_SHAPES):
                rect = pygame.Rect(120 + index * 150, 400, 42, 42)
                draw_shape(screen, shape, rect, TEXT_COLOR, 2)
                value_str = f"{'+'if shape.value>0 else ''}{shape.value}"
                val = font_small.render(value_str, True, TEXT_COLOR)
                screen.blit(val, (rect.centerx - val.get_width() // 2, 450))

            hint = font_medium.render("Enter — почати гру", True, TEXT_COLOR)
            screen.blit(hint, hint.get_rect(center=(WIDTH // 2, HEIGHT - 70)))
            pygame.display.flip()
            clock.tick(FPS)

    def _show_pause_menu(
        self,
        screen:      pygame.Surface,
        clock:       pygame.time.Clock,
        font_small:  pygame.font.Font,
        font_medium: pygame.font.Font,
        font_large:  pygame.font.Font,
    ) -> str:
        snapshot = screen.copy()
        while True:
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    return "quit"
                if event.type == pygame.KEYDOWN:
                    if event.key in (pygame.K_p, pygame.K_RETURN, pygame.K_KP_ENTER):
                        return "continue"
                    if event.key == pygame.K_r:
                        return "restart"
                    if event.key == pygame.K_ESCAPE:
                        return "finish"

            overlay = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
            overlay.fill((0, 0, 0, 185))
            screen.blit(snapshot, (0, 0))
            screen.blit(overlay, (0, 0))
            screen.blit(
                font_large.render("Пауза", True, TEXT_COLOR),
                font_large.render("Пауза", True, TEXT_COLOR).get_rect(center=(WIDTH // 2, 190)),
            )
            for i, opt in enumerate([
                "Enter або P — продовжити",
                "R — почати раунд заново",
                "Esc — завершити раунд і показати рекорди",
            ]):
                t = font_medium.render(opt, True, TEXT_COLOR)
                screen.blit(t, t.get_rect(center=(WIDTH // 2, 260 + i * 48)))
            pygame.display.flip()
            clock.tick(FPS)

    def _show_game_over(
        self,
        screen:       pygame.Surface,
        clock:        pygame.time.Clock,
        font_small:   pygame.font.Font,
        font_medium:  pygame.font.Font,
        font_large:   pygame.font.Font,
        highscores:   List[ScoreEntry],
        player_name:  str,
        player_best:  int,
        score:        int,
        caught_stats: dict[Shape, int],
        end_reason:   str,
    ) -> str:
        """Returns 'again' | 'change' | 'quit'."""
        reason_text = {
            "time":   "Час вийшов!",
            "full":   "Наплічник повний!",
            "escape": "Раунд завершено.",
        }.get(end_reason, "Гру завершено!")

        # find player's rank in the current table
        rank: int | None = None
        for i, entry in enumerate(highscores):
            if entry.name.lower() == player_name.lower():
                rank = i + 1
                break

        while True:
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    return "quit"
                if event.type == pygame.KEYDOWN:
                    if event.key == pygame.K_ESCAPE:
                        return "quit"
                    if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                        return "again"
                    if event.key == pygame.K_c:
                        return "change"

            screen.fill(BACKGROUND_COLOR)

            def blit_center(surf: pygame.Surface, cy: int) -> None:
                screen.blit(surf, surf.get_rect(center=(WIDTH // 2, cy)))

            blit_center(font_large.render(reason_text, True, TEXT_COLOR), 54)
            blit_center(font_medium.render(f"Гравець: {player_name}", True, TEXT_COLOR), 104)
            blit_center(font_medium.render(f"Бали за гру: {score}", True, TEXT_COLOR), 138)

            record_color = (255, 215, 0) if score >= player_best else TEXT_COLOR
            best_label   = "  ★ Новий рекорд!" if score >= player_best else f"  Ваш рекорд: {player_best}"
            blit_center(font_medium.render(f"{player_best}{best_label}", True, record_color), 172)

            if rank is not None:
                rank_text = f"Ваше місце в таблиці: #{rank}"
                blit_center(font_small.render(rank_text, True, TEXT_COLOR), 202)

            blit_center(
                font_small.render("Зловлено: " + self._format_stats(caught_stats), True, TEXT_COLOR),
                226,
            )

            blit_center(font_medium.render("Топ-рейтинг:", True, TEXT_COLOR), 258)

            for i, entry in enumerate(highscores[:MAX_HIGHSCORES]):
                is_current = entry.name.lower() == player_name.lower()
                color = (255, 215, 0) if is_current else TEXT_COLOR
                line  = font_small.render(
                    f"{i+1}. {entry.name} — {entry.score} балів", True, color
                )
                screen.blit(line, line.get_rect(center=(WIDTH // 2, 292 + i * 26)))

            for i, hint in enumerate([
                "Enter — грати ще раз",
                "C — змінити гравця",
                "Esc — вийти",
            ]):
                h = font_small.render(hint, True, TEXT_COLOR)
                screen.blit(h, h.get_rect(center=(WIDTH // 2, HEIGHT - 78 + i * 24)))

            pygame.display.flip()
            clock.tick(FPS)

    # ─────────────────────────────────────────────────────────────────────────
    # Item factory & misc helpers
    # ─────────────────────────────────────────────────────────────────────────

    def _empty_stats(self) -> dict[Shape, int]:
        return {shape: 0 for shape in ALL_SHAPES}

    def _create_item(self) -> FallingItem:
        shape = random.choice(ALL_SHAPES)
        size  = int(ITEM_SIZE * (0.9 + shape.weight * 0.12))
        x     = random.randint(size, WIDTH - size * 2)
        return FallingItem(
            rect             = pygame.Rect(x, -size, size, size),
            shape            = shape,
            speed            = random.uniform(FALL_SPEED_MIN, FALL_SPEED_MAX) * shape.weight,
            horizontal_speed = random.uniform(HORIZONTAL_SPEED_MIN, HORIZONTAL_SPEED_MAX) * shape.side,
        )

    def _load_scores_safe(self) -> List[ScoreEntry]:
        if isinstance(self._storage, JsonHighscoreRepository):
            return self._storage.load_or_empty()
        try:
            return self._storage.load()
        except StorageError:
            return []

    @staticmethod
    def _shape_hint(shape: Shape) -> str:
        return {
            "circle":   "легке і швидко котиться",
            "square":   "важкий і падає швидше",
            "star":     "найцінніша фігурка",
            "triangle": "небезпечний предмет",
        }.get(shape.name(), "")

    @staticmethod
    def _format_stats(caught_stats: dict[Shape, int]) -> str:
        return " | ".join(
            f"{shape.label}: {caught_stats.get(shape, 0)}"
            for shape in ALL_SHAPES
        )

    # ─────────────────────────────────────────────────────────────────────────
    # Rendering
    # ─────────────────────────────────────────────────────────────────────────

    def _render_playfield(
        self,
        screen:         pygame.Surface,
        font_small:     pygame.font.Font,
        font_medium:    pygame.font.Font,
        font_large:     pygame.font.Font,
        player_name:    str,
        wolf_rect:      pygame.Rect,
        backpack_rect:  pygame.Rect,
        backpack_items: List[StoredItem],
        items:          List[FallingItem],
        caught_stats:   dict[Shape, int],
        score:          int,
        time_left:      int,
        backpack_full:  bool = False,
    ) -> None:
        screen.fill(BACKGROUND_COLOR)
        pygame.draw.line(screen, BACKPACK_BORDER_COLOR, (0, HEIGHT - 1), (WIDTH, HEIGHT - 1), 3)

        self._draw_player(screen, wolf_rect)

        # ── backpack body ─────────────────────────────────────────────────────
        bp_color = (170, 50, 25) if backpack_full else BACKPACK_COLOR
        pygame.draw.rect(screen, bp_color, backpack_rect, border_radius=10)
        pygame.draw.rect(screen, BACKPACK_BORDER_COLOR, backpack_rect, 3, border_radius=10)

        for stored in backpack_items:
            screen.blit(stored.surface, (
                backpack_rect.left + stored.offset[0],
                backpack_rect.top  + stored.offset[1],
            ))

        # ── capacity bar (thin stripe just inside the top edge) ───────────────
        ratio    = len(backpack_items) / BACKPACK_CAPACITY
        bar_w    = int((BACKPACK_WIDTH - 10) * ratio)
        bar_rect = pygame.Rect(backpack_rect.left + 5, backpack_rect.top + 5, bar_w, 5)
        bar_color = (
            (255, 70, 50)  if ratio >= 0.9 else
            (255, 195, 40) if ratio >= 0.6 else
            (90, 210, 90)
        )
        pygame.draw.rect(screen, bar_color, bar_rect, border_radius=2)

        # ── falling items ─────────────────────────────────────────────────────
        for item in items:
            draw_shape(screen, item.shape, item.rect, TEXT_COLOR, 2)
            value_color = (255, 170, 170) if item.value < 0 else TEXT_COLOR
            vt = font_small.render(str(item.value), True, value_color)
            screen.blit(vt, vt.get_rect(center=(item.rect.centerx, item.rect.top - 12)))

        # ── HUD ───────────────────────────────────────────────────────────────
        screen.blit(font_small.render(f"Гравець: {player_name}", True, TEXT_COLOR), (16, 10))
        screen.blit(font_medium.render(f"Бали: {score}", True, TEXT_COLOR), (16, 34))
        screen.blit(font_small.render(self._format_stats(caught_stats), True, TEXT_COLOR), (16, 68))
        screen.blit(font_small.render("P — пауза", True, TEXT_COLOR), (16, 92))

        time_text = font_medium.render(f"Час: {time_left:02d} с", True, TEXT_COLOR)
        screen.blit(time_text, (WIDTH - time_text.get_width() - 16, 12))

        slots_left = BACKPACK_CAPACITY - len(backpack_items)
        cap_text   = font_small.render(f"Місць: {slots_left}/{BACKPACK_CAPACITY}", True, TEXT_COLOR)
        screen.blit(cap_text, (WIDTH - cap_text.get_width() - 16, 42))

        # ── "backpack full" overlay ───────────────────────────────────────────
        if backpack_full:
            msg = font_large.render("Наплічник повний!", True, (255, 220, 60))
            screen.blit(msg, msg.get_rect(center=(WIDTH // 2, HEIGHT // 2 - 24)))

        pygame.display.flip()

    def _draw_player(self, screen: pygame.Surface, wolf_rect: pygame.Rect) -> None:
        body = pygame.Rect(wolf_rect.left, wolf_rect.top + 16, wolf_rect.width, 30)
        head = pygame.Rect(wolf_rect.left + 52, wolf_rect.top, 34, 30)
        tail = [
            (wolf_rect.left + 2,  wolf_rect.top + 25),
            (wolf_rect.left - 20, wolf_rect.top + 14),
            (wolf_rect.left + 6,  wolf_rect.top + 36),
        ]
        ear = [
            (head.left + 8,  head.top + 2),
            (head.left + 15, head.top - 10),
            (head.left + 22, head.top + 4),
        ]
        leg_color = (130, 130, 150)
        pygame.draw.polygon(screen, leg_color, tail)
        pygame.draw.ellipse(screen, WOLF_COLOR, body)
        pygame.draw.ellipse(screen, WOLF_COLOR, head)
        pygame.draw.polygon(screen, WOLF_COLOR, ear)
        pygame.draw.circle(screen, (25, 25, 35), (head.right - 10, head.top + 12), 3)
        pygame.draw.circle(screen, (35, 35, 45), (head.right -  1, head.top + 18), 4)
        pygame.draw.rect(screen, leg_color, (body.left + 16, body.bottom - 4, 10, 18), border_radius=4)
        pygame.draw.rect(screen, leg_color, (body.left + 52, body.bottom - 4, 10, 18), border_radius=4)