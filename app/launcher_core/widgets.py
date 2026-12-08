import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk


class RoundedCard(tk.Frame):
    def __init__(
        self,
        master,
        radius=18,
        shadow_offset=3,
        bg="#FFFFFF",
        shadow="#E2D8CD",
        padding=(16, 12),
        canvas_bg=None,
        fit_height=True,
        **kwargs,
    ):
        border = kwargs.pop("border", None) or "#E2E8F0"
        resolved_canvas_bg = canvas_bg or self._resolve_canvas_bg(master, bg)
        super().__init__(
            master,
            bg=resolved_canvas_bg,
            highlightthickness=0,
            bd=0,
            **kwargs,
        )
        self._bg = bg
        self._border = border
        self._shadow = shadow
        self._radius = radius
        self._shadow_offset = max(0, int(shadow_offset))
        self._fit_height = fit_height
        self._canvas = tk.Canvas(
            self,
            highlightthickness=0,
            bd=0,
            bg=resolved_canvas_bg,
        )
        self._canvas.pack(fill="both", expand=True)
        pad_x, pad_y = padding
        self.body = ttk.Frame(
            self._canvas,
            style="CardInner.TFrame",
            padding=(pad_x, pad_y),
        )
        self._body_window = self._canvas.create_window(0, 0, window=self.body, anchor="nw")
        self._canvas.bind("<Configure>", self._on_configure)
        if self._fit_height:
            self.body.bind("<Configure>", self._sync_canvas_height)

    @staticmethod
    def _resolve_canvas_bg(master, fallback):
        try:
            return master.cget("background")
        except tk.TclError:
            style_name = ""
            try:
                style_name = master.cget("style")
            except tk.TclError:
                style_name = ""
            if style_name:
                style = ttk.Style()
                bg = style.lookup(style_name, "background")
                if bg:
                    return bg
            try:
                return master.winfo_toplevel().cget("background")
            except tk.TclError:
                return fallback

    def _on_configure(self, event):
        width = max(1, event.width)
        height = max(1, event.height)
        self._canvas.delete("shadow")
        self._canvas.delete("card")

        shadow_offset = self._shadow_offset if self._shadow else 0
        card_width = max(1, width - shadow_offset)
        card_height = max(1, height - shadow_offset)

        if shadow_offset:
            self._draw_round_rect(
                shadow_offset,
                shadow_offset,
                width - 1,
                height - 1,
                self._radius,
                fill=self._shadow,
                outline="",
                tag="shadow",
            )

        self._draw_round_rect(
            0,
            0,
            card_width - 1,
            card_height - 1,
            self._radius,
            fill=self._bg,
            outline=self._border,
            tag="card",
        )

        border_pad = 1 if self._border and self._border != self._bg else 0
        inner_w = max(1, card_width - border_pad * 2)
        inner_h = max(1, card_height - border_pad * 2)
        self._canvas.coords(self._body_window, border_pad, border_pad)
        self._canvas.itemconfigure(self._body_window, width=inner_w, height=inner_h)

    def _sync_canvas_height(self, _event):
        shadow_offset = self._shadow_offset if self._shadow else 0
        self._canvas.configure(height=self.body.winfo_reqheight() + shadow_offset)

    def _draw_round_rect(self, x1, y1, x2, y2, radius, fill, outline, tag):
        radius = max(0, min(radius, int((x2 - x1) / 2), int((y2 - y1) / 2)))
        fill_kwargs = {"fill": fill, "outline": "", "tags": tag}
        self._canvas.create_arc(x1, y1, x1 + 2 * radius, y1 + 2 * radius, start=90, extent=90, style="pieslice", **fill_kwargs)
        self._canvas.create_arc(x2 - 2 * radius, y1, x2, y1 + 2 * radius, start=0, extent=90, style="pieslice", **fill_kwargs)
        self._canvas.create_arc(x2 - 2 * radius, y2 - 2 * radius, x2, y2, start=270, extent=90, style="pieslice", **fill_kwargs)
        self._canvas.create_arc(x1, y2 - 2 * radius, x1 + 2 * radius, y2, start=180, extent=90, style="pieslice", **fill_kwargs)
        self._canvas.create_rectangle(x1 + radius - 1, y1, x2 - radius + 1, y2, **fill_kwargs)
        self._canvas.create_rectangle(x1, y1 + radius - 1, x2, y2 - radius + 1, **fill_kwargs)

        if outline and outline != fill:
            line_kwargs = {"fill": outline, "tags": tag}
            self._canvas.create_arc(x1, y1, x1 + 2 * radius, y1 + 2 * radius, start=90, extent=90, style="arc", **line_kwargs)
            self._canvas.create_arc(x2 - 2 * radius, y1, x2, y1 + 2 * radius, start=0, extent=90, style="arc", **line_kwargs)
            self._canvas.create_arc(x2 - 2 * radius, y2 - 2 * radius, x2, y2, start=270, extent=90, style="arc", **line_kwargs)
            self._canvas.create_arc(x1, y2 - 2 * radius, x1 + 2 * radius, y2, start=180, extent=90, style="arc", **line_kwargs)
            self._canvas.create_line(x1 + radius, y1, x2 - radius, y1, **line_kwargs)
            self._canvas.create_line(x1 + radius, y2, x2 - radius, y2, **line_kwargs)
            self._canvas.create_line(x1, y1 + radius, x1, y2 - radius, **line_kwargs)
            self._canvas.create_line(x2, y1 + radius, x2, y2 - radius, **line_kwargs)


class RoundedButton(tk.Canvas):
    def __init__(
        self,
        master,
        text,
        command=None,
        font=None,
        padding=(16, 8),
        radius=None,
        bg="#EFEFF4",
        fg="#1D1D1F",
        hover_bg=None,
        active_bg=None,
        disabled_bg="#2A2A2C",
        disabled_fg="#8E8E93",
        outline=None,
        hover_outline=None,
        canvas_bg=None,
        **kwargs,
    ):
        self._text = text
        self._command = command
        self._font = tkfont.Font(font=font)
        self._padding = padding
        self._bg = bg
        self._fg = fg
        self._hover_bg = hover_bg or bg
        self._active_bg = active_bg or self._hover_bg
        self._disabled_bg = disabled_bg
        self._disabled_fg = disabled_fg
        self._outline = outline if outline is not None else bg
        self._hover_outline = hover_outline if hover_outline is not None else self._outline
        self._state = "normal"
        self._hover = False
        self._pressed = False

        width = kwargs.pop("width", None)
        height = kwargs.pop("height", None)
        if width is None:
            width = self._font.measure(text) + padding[0] * 2
        if height is None:
            height = self._font.metrics("linespace") + padding[1] * 2
        self._width = width
        self._height = height
        self._radius = radius if radius is not None else int(height / 2)

        super().__init__(
            master,
            width=self._width,
            height=self._height,
            highlightthickness=0,
            bd=0,
            bg=canvas_bg or master.cget("background"),
            **kwargs,
        )
        self.configure(cursor="hand2")
        self._shape_items = []
        self._text_item = None
        self._draw(self._bg, self._fg, self._outline)

        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<ButtonRelease-1>", self._on_release)

    def _draw(self, fill, text_color, outline):
        self.delete("all")
        self._shape_items = self._create_round_rect(
            0,
            0,
            self._width,
            self._height,
            self._radius,
            fill=fill,
            outline=outline,
        )
        self._text_item = self.create_text(
            self._width / 2,
            self._height / 2,
            text=self._text,
            fill=text_color,
            font=self._font,
        )

    def _create_round_rect(self, x1, y1, x2, y2, r, **kwargs):
        r = max(0, min(r, int((y2 - y1) / 2), int((x2 - x1) / 2)))
        fill = kwargs.get("fill", "")
        outline = kwargs.get("outline", "")
        items = []

        def add(item_id, role):
            items.append((item_id, role))

        fill_kwargs = {"fill": fill, "outline": ""}
        add(self.create_arc(x1, y1, x1 + 2 * r, y1 + 2 * r, start=90, extent=90, style="pieslice", **fill_kwargs), "fill")
        add(self.create_arc(x2 - 2 * r, y1, x2, y1 + 2 * r, start=0, extent=90, style="pieslice", **fill_kwargs), "fill")
        add(self.create_arc(x2 - 2 * r, y2 - 2 * r, x2, y2, start=270, extent=90, style="pieslice", **fill_kwargs), "fill")
        add(self.create_arc(x1, y2 - 2 * r, x1 + 2 * r, y2, start=180, extent=90, style="pieslice", **fill_kwargs), "fill")
        add(self.create_rectangle(x1 + r - 1, y1, x2 - r + 1, y2, **fill_kwargs), "fill")
        add(self.create_rectangle(x1, y1 + r - 1, x2, y2 - r + 1, **fill_kwargs), "fill")

        if outline and outline != fill:
            line_kwargs = {"fill": outline}
            add(self.create_arc(x1, y1, x1 + 2 * r, y1 + 2 * r, start=90, extent=90, style="arc", **line_kwargs), "stroke")
            add(self.create_arc(x2 - 2 * r, y1, x2, y1 + 2 * r, start=0, extent=90, style="arc", **line_kwargs), "stroke")
            add(self.create_arc(x2 - 2 * r, y2 - 2 * r, x2, y2, start=270, extent=90, style="arc", **line_kwargs), "stroke")
            add(self.create_arc(x1, y2 - 2 * r, x1 + 2 * r, y2, start=180, extent=90, style="arc", **line_kwargs), "stroke")
            add(self.create_line(x1 + r, y1, x2 - r, y1, **line_kwargs), "stroke")
            add(self.create_line(x1 + r, y2, x2 - r, y2, **line_kwargs), "stroke")
            add(self.create_line(x1, y1 + r, x1, y2 - r, **line_kwargs), "stroke")
            add(self.create_line(x2, y1 + r, x2, y2 - r, **line_kwargs), "stroke")
        return items

    def _set_colors(self, fill, text_color, outline):
        for item_id, role in self._shape_items:
            item_type = self.type(item_id)
            if role == "stroke":
                if item_type == "line":
                    self.itemconfigure(item_id, fill=outline)
                else:
                    self.itemconfigure(item_id, outline=outline)
            else:
                if item_type in ("arc", "rectangle"):
                    self.itemconfigure(item_id, fill=fill, outline="")
                else:
                    self.itemconfigure(item_id, fill=fill)
        if self._text_item:
            self.itemconfigure(self._text_item, fill=text_color)

    def _on_enter(self, _event):
        if self._state != "normal":
            return
        self._hover = True
        self._set_colors(self._hover_bg, self._fg, self._hover_outline)

    def _on_leave(self, _event):
        if self._state != "normal":
            return
        self._hover = False
        self._pressed = False
        self._set_colors(self._bg, self._fg, self._outline)

    def _on_press(self, _event):
        if self._state != "normal":
            return
        self._pressed = True
        self._set_colors(self._active_bg, self._fg, self._hover_outline)

    def _on_release(self, event):
        if self._state != "normal":
            return
        inside = 0 <= event.x <= self._width and 0 <= event.y <= self._height
        self._pressed = False
        if inside:
            self._set_colors(self._hover_bg, self._fg, self._hover_outline)
            if self._command:
                self._command()
        else:
            self._set_colors(self._bg, self._fg, self._outline)

    def set_state(self, state):
        self._state = state
        if state == "disabled":
            self.configure(cursor="arrow")
            self._set_colors(self._disabled_bg, self._disabled_fg, self._disabled_bg)
        else:
            self.configure(cursor="hand2")
            self._set_colors(self._bg, self._fg, self._outline)

    def set_palette(
        self,
        *,
        bg=None,
        fg=None,
        hover_bg=None,
        active_bg=None,
        outline=None,
        hover_outline=None,
        disabled_bg=None,
        disabled_fg=None,
    ):
        if bg is not None:
            self._bg = bg
        if fg is not None:
            self._fg = fg
        if hover_bg is not None:
            self._hover_bg = hover_bg
        if active_bg is not None:
            self._active_bg = active_bg
        if outline is not None:
            self._outline = outline
        if hover_outline is not None:
            self._hover_outline = hover_outline
        if disabled_bg is not None:
            self._disabled_bg = disabled_bg
        if disabled_fg is not None:
            self._disabled_fg = disabled_fg
        if self._state == "disabled":
            self._set_colors(self._disabled_bg, self._disabled_fg, self._disabled_bg)
            return
        if self._pressed:
            fill = self._active_bg
            outline = self._hover_outline
        elif self._hover:
            fill = self._hover_bg
            outline = self._hover_outline
        else:
            fill = self._bg
            outline = self._outline
        self._set_colors(fill, self._fg, outline)

    def configure(self, **kwargs):
        if "state" in kwargs:
            self.set_state(kwargs.pop("state"))
        if "text" in kwargs:
            self._text = kwargs.pop("text")
            self._draw(self._bg, self._fg, self._outline)
        if kwargs:
            super().configure(**kwargs)

    config = configure
