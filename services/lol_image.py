"""Imagens dos comandos de LoL: cabeçalho do confronto, runas condensadas e counters.

Reaproveita as primitivas de `services.rune_image` (fundo, fontes, ícones em disco, cards)
para que todas as imagens tenham o mesmo estilo do cliente do jogo. Tudo aqui é puro:
recebe imagens PIL já carregadas e devolve PNG, então é testável sem rede.
"""
from __future__ import annotations

import io
from dataclasses import dataclass, field

from PIL import Image, ImageDraw

from services.opgg import RuneBuild
from services.rune_image import (
    CARD_GAP,
    CREAM,
    FOOTER_H,
    GOLD,
    MUTED,
    W,
    X_LEFT,
    Card,
    Minor,
    Shard,
    _background,
    _draw_cards,
    _fit_font,
    _font,
    _layout_cards,
    _paste_icon,
    _strip_height,
    build_rune_spec,
    draw_footer,
    wrap_text,
)

GREEN = (96, 204, 132)
RED = (226, 84, 92)
YELLOW = (230, 196, 90)


def wr_color(wr: float) -> tuple[int, int, int]:
    """Cor da taxa de vitória: verde acima de 50, amarelo perto de 50, vermelho abaixo."""
    if wr >= 50.5:
        return GREEN
    if wr >= 49.0:
        return YELLOW
    return RED


def fmt_pct(x: float) -> str:
    return f"{x:.1f}".replace(".", ",") + "%"


def fmt_int(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def _text_center(d: ImageDraw.ImageDraw, cx: int, y: int, text: str, font, fill) -> None:
    d.text((cx - font.getlength(text) / 2, y), text, font=font, fill=fill)


def _text_right(d: ImageDraw.ImageDraw, x: int, y: int, text: str, font, fill) -> None:
    d.text((x - font.getlength(text), y), text, font=font, fill=fill)


def _portrait(canvas: Image.Image, icon: Image.Image | None, cx: int, cy: int, size: int,
              ring: tuple[int, int, int]) -> None:
    """Retrato do campeão num disco: o quadrado do Data Dragon é cortado em círculo."""
    r = size // 2
    d = ImageDraw.Draw(canvas)
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(8, 12, 20, 255))
    if icon is not None:
        # o quadrado do Data Dragon tem borda; corta 6% de cada lado e escala para o disco
        crop = round(icon.width * 0.06)
        art = icon.convert("RGBA").crop((crop, crop, icon.width - crop, icon.height - crop)).resize(
            (size, size), Image.LANCZOS)
        mask = Image.new("L", (size, size), 0)
        ImageDraw.Draw(mask).ellipse([0, 0, size - 1, size - 1], fill=255)
        canvas.paste(art, (cx - r, cy - r), mask)
    d.ellipse([cx - r - 2, cy - r - 2, cx + r + 2, cy + r + 2], outline=ring + (255,), width=3)


def _rrect(canvas: Image.Image, box: tuple[int, int, int, int], radius: int, fill=None,
           outline=None, width: int = 1) -> None:
    """Retângulo arredondado com transparência real (ImageDraw sobrescreve o alfa em vez de misturar)."""
    x0, y0, x1, y1 = (round(v) for v in box)
    layer = Image.new("RGBA", (x1 - x0 + 1, y1 - y0 + 1), (0, 0, 0, 0))
    ImageDraw.Draw(layer).rounded_rectangle([0, 0, x1 - x0, y1 - y0], radius=radius,
                                            fill=fill, outline=outline, width=width)
    canvas.alpha_composite(layer, (x0, y0))


def _hline(canvas: Image.Image, x0: int, x1: int, y: int, color, width: int = 1) -> None:
    layer = Image.new("RGBA", (x1 - x0 + 1, width), color)
    canvas.alpha_composite(layer, (x0, y))


def _png(canvas: Image.Image) -> bytes:
    out = io.BytesIO()
    canvas.convert("RGB").save(out, format="PNG", optimize=True)
    return out.getvalue()


# ─── Cabeçalho do confronto (faixa no topo da página de runas) ───────────────

@dataclass
class MatchupHeader:
    a_name: str
    a_icon: Image.Image | None
    b_name: str
    b_icon: Image.Image | None
    wr_a: float
    role: str            # "Topo"
    patch: str
    games: int
    verdict: str         # texto plano, sem markdown
    note: str = ""       # aviso de amostra pequena

    HEIGHT = 330

    def key(self) -> tuple:
        return (self.a_name, self.b_name, round(self.wr_a, 2), self.role, self.patch, self.games)


def draw_matchup_header(canvas: Image.Image, h: MatchupHeader) -> None:
    d = ImageDraw.Draw(canvas)
    w = canvas.width
    cx = w // 2
    wr_b = round(100 - h.wr_a, 2)
    equal = abs(h.wr_a - 50) < 1.0     # equilibrado: os dois lados na mesma cor
    col_a, col_b = (YELLOW, YELLOW) if equal else (wr_color(h.wr_a), wr_color(wr_b))

    _text_center(d, cx, 24, f"{h.role.upper()}  ·  PATCH {h.patch}", _font("bold", 14), MUTED)
    cy = 112
    _portrait(canvas, h.a_icon, 150, cy, 104, col_a)
    _portrait(canvas, h.b_icon, w - 150, cy, 104, col_b)
    _text_center(d, cx, cy - 34, "VS", _font("title", 46), GOLD)

    for name, x in ((h.a_name, 150), (h.b_name, w - 150)):
        _text_center(d, x, 176, name, _fit_font("title", name, 250, 30, 18), CREAM)
    _text_center(d, 150, 214, "SEU CAMPEÃO", _font("bold", 12), MUTED)
    _text_center(d, w - 150, 214, "ADVERSÁRIO", _font("bold", 12), MUTED)

    # barra de vitória: cada lado proporcional à taxa, com o percentual nas pontas
    bx0, bx1, by0, by1 = 138 + 70, w - 208, 238, 260
    d.text((X_LEFT, by0 - 8), fmt_pct(h.wr_a), font=_font("title", 30), fill=col_a)
    _text_right(d, w - X_LEFT, by0 - 8, fmt_pct(wr_b), _font("title", 30), col_b)
    split = bx0 + round((bx1 - bx0) * h.wr_a / 100)
    d.rounded_rectangle([bx0, by0, bx1, by1], radius=11, fill=col_b + (255,))
    d.rounded_rectangle([bx0, by0, split, by1], radius=11, fill=col_a + (255,))
    d.rectangle([max(bx0 + 11, split - 11), by0, split, by1], fill=col_a + (255,))  # emenda reta
    d.line([(cx, by0 - 5), (cx, by1 + 5)], fill=CREAM, width=2)                  # marca dos 50%

    _text_center(d, cx, 274, h.verdict, _fit_font("bold", h.verdict, w - 2 * X_LEFT, 21, 15), CREAM)
    amostra = f"{fmt_int(h.games)} partidas analisadas" + (f"  ·  {h.note}" if h.note else "")
    _text_center(d, cx, 303, amostra, _font("body", 15), MUTED)


# ─── Runas condensadas (/lol-runas) ──────────────────────────────────────────

COL_GAP = 36
COL_W = 430
OV_W = X_LEFT * 2 + COL_W * 3 + COL_GAP * 2        # 1440
OV_HEAD = 176
ROW_H = 62


@dataclass
class BuildColumn:
    rank: int
    keystone: Minor
    primary_name: str
    primary_color: tuple[int, int, int]
    primary_icon: Image.Image | None
    primary: list[Minor]
    secondary_name: str
    secondary_color: tuple[int, int, int]
    secondary_icon: Image.Image | None
    secondary: list[Minor]
    shards: list[Shard]
    win_rate: float
    play: int
    pick_rate: float
    note: str = ""


@dataclass
class RunesOverviewSpec:
    champ_name: str
    champ_icon: Image.Image | None
    title_extra: str            # "vs Ornn" ou ""
    role: str
    patch: str
    total_play: int
    columns: list[BuildColumn]
    cards: list[Card] = field(default_factory=list)       # faixa abaixo das colunas
    column_cards: list[Card | None] = field(default_factory=list)  # um por coluna (motivo da página)
    footer: str = ""


def column_from_build(build: RuneBuild, rank: int, perk_info: dict, tree_info: dict,
                      images: dict[str, Image.Image], note: str = "") -> BuildColumn:
    """Converte uma página do OP.GG numa coluna condensada (reaproveita a montagem da página cheia)."""
    spec = build_rune_spec(build, perk_info, tree_info, images)
    p, s = spec.primary, spec.secondary
    keystone = Minor(next((i for i, active in p.keystone_row if active), None), p.keystone_name, p.keystone_desc)
    return BuildColumn(
        rank=rank, keystone=keystone,
        primary_name=p.name, primary_color=p.color, primary_icon=p.icon, primary=p.minors,
        secondary_name=s.name, secondary_color=s.color, secondary_icon=s.icon, secondary=s.minors,
        shards=spec.shards, win_rate=build.win_rate, play=build.play, pick_rate=build.pick_rate, note=note,
    )


def _section(d: ImageDraw.ImageDraw, x: int, y: int, text: str, color) -> None:
    d.text((x, y), text.upper(), font=_font("bold", 13), fill=color)


def _mini_row(canvas: Image.Image, x: int, y: int, m: Minor, color, size: int = 46) -> None:
    d = ImageDraw.Draw(canvas)
    _paste_icon(canvas, m.icon, x + 28, y + 28, size, ring=color)
    d.text((x + 68, y + 12), m.name, font=_fit_font("bold", m.name, COL_W - 72, 20, 14), fill=CREAM)


def _draw_column(canvas: Image.Image, x: int, y: int, c: BuildColumn) -> int:
    """Desenha uma página condensada na coluna que começa em (x, y). Retorna o y final."""
    d = ImageDraw.Draw(canvas)
    col = wr_color(c.win_rate)
    ordinal = {1: "MAIS JOGADA", 2: "2ª MAIS JOGADA", 3: "3ª MAIS JOGADA"}.get(c.rank, f"{c.rank}ª")
    _rrect(canvas, (x, y, x + COL_W, y + 82), 12, fill=(255, 255, 255, 14), outline=c.primary_color + (80,))
    d.text((x + 18, y + 12), ordinal, font=_font("bold", 13), fill=c.primary_color)
    d.text((x + 18, y + 32), fmt_pct(c.win_rate), font=_font("title", 34), fill=col)
    sub = f"{fmt_int(c.play)} jogos  ·  {fmt_pct(c.pick_rate * 100)} de escolha"
    _text_right(d, x + COL_W - 18, y + 22, "VITÓRIA", _font("bold", 12), MUTED)
    _text_right(d, x + COL_W - 18, y + 44, sub, _fit_font("body", sub, 250, 15, 12), MUTED)
    y += 82
    if c.note:
        d.text((x + 18, y + 6), c.note, font=_font("body", 13), fill=YELLOW)
        y += 20
    y += 18

    # árvore primária: ícone da árvore + keystone em destaque
    cx = x + 28
    _paste_icon(canvas, c.primary_icon, cx, y + 14, 30, fill=0.7, glyph=True)
    d.text((x + 52, y + 2), c.primary_name.upper(), font=_font("title", 20), fill=c.primary_color)
    y += 40
    _paste_icon(canvas, c.keystone.icon, x + 40, y + 40, 80, ring=c.primary_color, glow=True)
    d.text((x + 96, y + 18), c.keystone.name,
           font=_fit_font("title", c.keystone.name, COL_W - 100, 26, 17), fill=CREAM)
    d.text((x + 96, y + 52), "RUNA ESSENCIAL", font=_font("bold", 11), fill=GOLD)
    y += 88
    for m in c.primary:
        _mini_row(canvas, x, y, m, c.primary_color)
        y += ROW_H - 10
    y += 14

    _paste_icon(canvas, c.secondary_icon, cx, y + 14, 30, fill=0.7, glyph=True)
    d.text((x + 52, y + 2), c.secondary_name.upper(), font=_font("title", 20), fill=c.secondary_color)
    y += 40
    for m in c.secondary:
        _mini_row(canvas, x, y, m, c.secondary_color)
        y += ROW_H - 10
    y += 14

    _section(d, x + 6, y, "Fragmentos", GOLD)
    y += 24
    for s in c.shards:
        _paste_icon(canvas, s.icon, x + 28, y + 17, 34, ring=GOLD, fill=0.62, glyph=True)
        d.text((x + 56, y + 6), s.label, font=_font("bold", 16), fill=CREAM)
        y += 40
    return y


def _column_height(c: BuildColumn) -> int:
    h = 82 + (20 if c.note else 0) + 18 + 40 + 88 + len(c.primary) * (ROW_H - 10) + 14
    h += 40 + len(c.secondary) * (ROW_H - 10) + 14 + 24 + len(c.shards) * 40
    return h


def render_runes_overview(spec: RunesOverviewSpec) -> bytes:
    """Uma imagem larga com as páginas de runas mais jogadas lado a lado."""
    cols = spec.columns
    n = len(cols)
    width = X_LEFT * 2 + COL_W * n + COL_GAP * (n - 1)
    body_h = max(_column_height(c) for c in cols)

    # motivos de cada página alinhados sob a coluna; dicas gerais em linhas inteiras abaixo
    rows = []
    reasons = [(card, X_LEFT + i * (COL_W + COL_GAP), COL_W)
               for i, card in enumerate(spec.column_cards[:n]) if card]
    if reasons:
        rows.append(reasons)
    rows += _layout_cards(spec.cards, width)
    strip = _strip_height(rows)

    height = OV_HEAD + body_h + (24 + strip if rows else 0) + 30 + (FOOTER_H if spec.footer else 0)
    colors = [cols[0].primary_color, cols[-1].primary_color]
    canvas = _background(*colors, height=height, width=width, glow_x=(X_LEFT + 200, width - X_LEFT - 200))
    d = ImageDraw.Draw(canvas)

    # cabeçalho: retrato, nome, rota e patch
    _portrait(canvas, spec.champ_icon, X_LEFT + 62, 88, 108, GOLD)
    title = f"Runas de {spec.champ_name}" + (f" {spec.title_extra}" if spec.title_extra else "")
    d.text((X_LEFT + 140, 46), title, font=_fit_font("title", title, width - 2 * X_LEFT - 160, 44, 26), fill=CREAM)
    info = f"{spec.role.upper()}  ·  PATCH {spec.patch}  ·  {fmt_int(spec.total_play)} PARTIDAS ANALISADAS"
    d.text((X_LEFT + 142, 108), info, font=_font("bold", 15), fill=MUTED)
    _hline(canvas, X_LEFT, width - X_LEFT, OV_HEAD - 22, GOLD + (70,))

    for i, c in enumerate(cols):
        _draw_column(canvas, X_LEFT + i * (COL_W + COL_GAP), OV_HEAD, c)
    if rows:
        _draw_cards(canvas, rows, OV_HEAD + body_h + 24)
    if spec.footer:
        draw_footer(canvas, spec.footer)
    return _png(canvas)


# ─── Counters (/lol-counters) ────────────────────────────────────────────────

@dataclass
class CounterRow:
    name: str
    icon: Image.Image | None
    win_rate: float
    play: int


@dataclass
class CountersSpec:
    champ_name: str
    champ_icon: Image.Image | None
    role: str
    patch: str
    min_games: int
    strong: list[CounterRow]
    weak: list[CounterRow]
    cards: list[Card] = field(default_factory=list)
    footer: str = ""


CT_ROW = 82
CT_HEAD = 168


def _counter_row(canvas: Image.Image, x: int, y: int, width: int, r: CounterRow, accent) -> None:
    d = ImageDraw.Draw(canvas)
    _rrect(canvas, (x, y, x + width, y + CT_ROW - 10), 12, fill=(255, 255, 255, 12))
    _portrait(canvas, r.icon, x + 46, y + (CT_ROW - 10) // 2, 54, accent)
    d.text((x + 90, y + 10), r.name, font=_fit_font("bold", r.name, width - 230, 22, 15), fill=CREAM)
    d.text((x + 90, y + 40), f"{fmt_int(r.play)} jogos", font=_font("body", 15), fill=MUTED)
    _text_right(d, x + width - 18, y + 14, fmt_pct(r.win_rate), _font("title", 30), wr_color(r.win_rate))
    # mini barra proporcional à taxa de vitória (escala 0 a 100)
    bx1, bw = x + width - 18, 110
    _rrect(canvas, (bx1 - bw, y + 58, bx1, y + 64), 3, fill=(255, 255, 255, 30))
    _rrect(canvas, (bx1 - bw, y + 58, bx1 - bw + round(bw * r.win_rate / 100), y + 64), 3,
           fill=wr_color(r.win_rate) + (255,))


def render_counters(spec: CountersSpec) -> bytes:
    col_w = 400
    x_left, x_right = X_LEFT, X_LEFT + col_w + 32
    rows = _layout_cards(spec.cards, W)
    strip = _strip_height(rows)
    n = max(len(spec.strong), len(spec.weak), 1)
    body_h = 44 + n * CT_ROW
    height = CT_HEAD + body_h + (CARD_GAP + strip if rows else 0) + 30 + (FOOTER_H if spec.footer else 0)
    canvas = _background(GREEN, RED, height=height, width=W)
    d = ImageDraw.Draw(canvas)

    _portrait(canvas, spec.champ_icon, X_LEFT + 50, 84, 88, GOLD)
    title = f"Matchups de {spec.champ_name}"
    d.text((X_LEFT + 118, 40), title, font=_fit_font("title", title, W - 2 * X_LEFT - 130, 40, 24), fill=CREAM)
    d.text((X_LEFT + 120, 98), f"{spec.role.upper()}  ·  PATCH {spec.patch}", font=_font("bold", 15), fill=MUTED)
    d.text((X_LEFT + 120, 122), f"Mínimo de {spec.min_games} partidas por confronto",
           font=_font("body", 14), fill=MUTED)

    for x, title, color, items in ((x_left, "Forte contra", GREEN, spec.strong),
                                   (x_right, "Fraco contra", RED, spec.weak)):
        d.text((x + 4, CT_HEAD - 20), title.upper(), font=_font("title", 22), fill=color)
        _hline(canvas, x, x + col_w, CT_HEAD + 14, color + (110,), 2)
        if not items:
            d.text((x + 4, CT_HEAD + 32), "Sem dados suficientes.", font=_font("body", 16), fill=MUTED)
        for i, r in enumerate(items):
            _counter_row(canvas, x, CT_HEAD + 28 + i * CT_ROW, col_w, r, color)
    if rows:
        _draw_cards(canvas, rows, CT_HEAD + body_h + CARD_GAP)
    if spec.footer:
        draw_footer(canvas, spec.footer)
    return _png(canvas)
