"""MEDIA FORGE - Phase 0 validation scene for Manim Community Edition.

Kept dependency-light on purpose (no LaTeX): text, vector shapes, animation.
Render with: manim -ql --media_dir out scene.py Phase0Scene
"""
from manim import BLUE, Circle, Create, Scene, Text, Write, YELLOW


class Phase0Scene(Scene):
    """Minimal scene: text, circles, timed animation."""

    def construct(self):
        title = Text("MEDIA FORGE", color=BLUE).scale(0.8)
        self.play(Write(title))
        self.wait(0.4)
        circle = Circle(color=YELLOW, radius=1.4)
        self.play(Create(circle))
        self.wait(0.4)
        ring = Circle(color=BLUE, radius=0.7).move_to(circle.get_center())
        self.play(Create(ring))
        self.wait(0.8)
