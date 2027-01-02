"""Shared look of the generated PDFs: logo, embedded fonts (Latin + Arabic), headings, page numbers."""

from pathlib import Path

from fpdf import FPDF
from fpdf.fonts import FontFace

ASSETS = Path(__file__).resolve().parent.parent / "assets"
FONTS = ASSETS / "fonts"
LOGO = ASSETS / "logo.png"  # same image as src/assets/crest.png
HEADINGS = FontFace(emphasis="BOLD", fill_color=(230, 233, 252))


class SchoolPDF(FPDF):
    def __init__(self, title: str, *, landscape: bool = False, blank: bool = False) -> None:
        """`blank` leaves the first page empty, for a document with its own heading."""
        super().__init__(orientation="landscape" if landscape else "portrait", format="Letter")
        self.add_font("DejaVu", fname=FONTS / "DejaVuSans.ttf")
        self.add_font("DejaVu", style="B", fname=FONTS / "DejaVuSans-Bold.ttf")
        self.set_text_shaping(True)  # joins and orders Arabic text correctly
        self.set_margins(8, 12)
        self.set_auto_page_break(True, margin=16)
        self.set_title(title)
        self.set_draw_color(205)
        self.add_page()
        if blank:
            return
        self.logo()

    def logo(self) -> None:
        """At the top of the page."""
        logo = self.image(LOGO, x=self.l_margin, y=self.t_margin - 3, w=48, alt_text="Al Hidayah Academy")
        self.set_y(self.t_margin + logo.rendered_height)

    def footer(self) -> None:
        self.set_y(-12)
        self.set_font("DejaVu", size=8)
        self.set_text_color(110)
        self.cell(0, 6, f"Page {self.page_no()} of {{nb}}", align="C")

    def line_of_text(self, text: str, size: int, *, bold: bool = False, gray: int = 20) -> None:
        self.set_font("DejaVu", style="B" if bold else "", size=size)
        self.set_text_color(gray)
        self.multi_cell(0, size * 0.52, text, new_x="LMARGIN", new_y="NEXT")

    def keep_together(self, height: float) -> None:
        if self.will_page_break(height):
            self.add_page()
