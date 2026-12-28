"""Rendering Module: draws the 3D cube and the round state as a 2D view.

The renderer reads the round (through Round's read-only properties) and the
view settings chosen by the player (rotation, isolated layer, cursor). It
draws onto its own off-screen surface and returns it as a RenderedFrame. It
never changes the round or the view, and never handles input.

How the 3D cube is projected is this module's secret. The UI turns a mouse
position into a cell, or a cell into a screen position, only through
RenderedFrame.cell_at and RenderedFrame.screen_position.

How a frame is drawn:
    1. Place each visible cell in 3D space, with the cube centred on the
       origin (_cell_centre). One cell is one unit wide.
    2. Rotate every point by the view's angles (_rotate).
    3. Project the rotated point onto the screen with perspective, so
       further points are drawn closer to the centre (_project).
    4. Keep only the faces that can be seen: not pressed against another
       visible cell, and pointing towards the viewer (_draw_cube,
       _faces_viewer).
    5. Draw those faces from the furthest to the nearest, so nearer faces
       cover further ones (the painter's algorithm).
    6. Write the revealed numbers and outline the cursor on top.

3D space uses the same axes as lines.py: x to the right, y up, and z away
from the viewer. The viewer sits on the z axis at z = -distance, looking
towards +z.
"""

import math
from dataclasses import dataclass, field

import pygame

from magic8_poc.game_round import Round
from magic8_poc.lines import Coord
from magic8_poc.number_base import to_display
from magic8_poc.ruleset import CUBE_SIZE

# Display colours, named by what they show so the colours can change freely.
BACKGROUND_COLOUR = (25, 25, 35)
HIDDEN_FILL = (120, 130, 150)
LAYER_FILL = (150, 140, 110)
STARTER_FILL = (235, 190, 60)
CORRECT_FILL = (80, 180, 100)
ADDITION_FILL = (70, 140, 200)
INCORRECT_FILL = (200, 80, 80)
FACE_EDGE_COLOUR = (25, 25, 25)
CURSOR_COLOUR = (255, 230, 0)
NUMBER_TEXT_COLOUR = (240, 240, 240)
NUMBER_OUTLINE_COLOUR = (20, 20, 20)

# Each face of a unit cell: its four corners (relative to the cell centre),
# its outward normal, and how bright it is drawn so the player can tell the
# cube's sides apart.
#
# A corner is half a unit (.5) from the centre on every axis. The normal is
# the direction the face points, out of the cell. The rows are, in order:
# right (+x), left (-x), top (+y), bottom (-y), back (+z) and front (-z).
# Brightness belongs to the face, not to a light, so the top stays the
# brightest side however the cube is turned.
FACE_DEFINITIONS = [
    ([(.5, -.5, -.5), (.5, .5, -.5), (.5, .5, .5), (.5, -.5, .5)], (1, 0, 0), 0.85),
    ([(-.5, -.5, .5), (-.5, .5, .5), (-.5, .5, -.5), (-.5, -.5, -.5)], (-1, 0, 0), 0.85),
    ([(-.5, .5, -.5), (-.5, .5, .5), (.5, .5, .5), (.5, .5, -.5)], (0, 1, 0), 1.0),
    ([(-.5, -.5, .5), (-.5, -.5, -.5), (.5, -.5, -.5), (.5, -.5, .5)], (0, -1, 0), 0.6),
    ([(-.5, -.5, .5), (.5, -.5, .5), (.5, .5, .5), (-.5, .5, .5)], (0, 0, 1), 0.7),
    ([(.5, -.5, -.5), (-.5, -.5, -.5), (-.5, .5, -.5), (.5, .5, -.5)], (0, 0, -1), 0.95),
]

# Corners and edges of a unit cell, used to outline the cursor. Each edge
# is a pair of indexes into CELL_CORNERS: the first four edges go round the
# front square (z = -.5), the next four round the back square (z = .5), and
# the last four join the front corners to the back ones.
CELL_CORNERS = [(-.5, -.5, -.5), (.5, -.5, -.5), (.5, .5, -.5), (-.5, .5, -.5),
                (-.5, -.5, .5), (.5, -.5, .5), (.5, .5, .5), (-.5, .5, .5)]
CELL_EDGES = [(0, 1), (1, 2), (2, 3), (3, 0), (4, 5), (5, 6), (6, 7), (7, 4),
              (0, 4), (1, 5), (2, 6), (3, 7)]


@dataclass
class View:
    """How the player is looking at the cube. The UI changes it from input.

    The default angles tip the top of the cube towards the viewer and turn
    its right side towards the viewer, so the front, top and right faces
    are seen.

    The cube is tipped by angle_x first, then turned by angle_y (see
    Renderer._rotate). So angle_y always turns the cube about the screen's
    vertical axis. angle_x tips it about the cube's own x axis, which
    matches the screen's horizontal axis only when angle_y is near 0. With
    the cube turned side-on (angle_y near 90 degrees), changing angle_x
    spins the picture in the plane of the screen instead.

    Attributes:
        angle_x: Tip about the cube's x axis, in radians.
        angle_y: Turn about the screen's vertical axis, in radians.
        layer_axis: The axis of the isolated layer (0 = x, 1 = y, 2 = z),
            or None to show the whole cube.
        layer_index: Which layer along layer_axis is shown.
        cursor: The cell the keyboard cursor is on.
    """

    angle_x: float = -0.45
    angle_y: float = 0.55
    layer_axis: int | None = None
    layer_index: int = 0
    cursor: Coord = (0, 0, 0)

    def visible_cells(self) -> set[Coord]:
        """Cells drawn in this view: the whole cube, or one layer of it."""
        cells = set()
        for x in range(CUBE_SIZE):
            for y in range(CUBE_SIZE):
                for z in range(CUBE_SIZE):
                    cell = (x, y, z)
                    if self.layer_axis is None or cell[self.layer_axis] == self.layer_index:
                        cells.add(cell)
        return cells


@dataclass
class DrawnFace:
    """One cell face as drawn on screen."""

    depth: float                     # Average rotated z of the corners; larger is further
    polygon: list[tuple[int, int]]   # Screen corners
    cell: Coord
    fill: tuple[int, int, int]


@dataclass
class RenderedFrame:
    """A drawn frame, plus what the UI needs to map the screen to cells."""

    surface: pygame.Surface
    faces: list[DrawnFace]                                    # Drawn back to front
    # Screen position of every visible cell's centre. This includes cells
    # inside the cube that are hidden behind others, so the UI must decide
    # which cells the player can actually reach.
    cell_centres: dict[Coord, tuple[int, int]] = field(default_factory=dict)

    def cell_at(self, point: tuple[int, int]) -> Coord | None:
        """Return the front-most drawn cell under a screen point, if any."""
        # Faces are stored back to front, so check them front to back.
        for face in reversed(self.faces):
            if _point_in_polygon(point, face.polygon):
                return face.cell
        return None

    def screen_position(self, cell: Coord) -> tuple[int, int] | None:
        """Return where a visible cell's centre was drawn, if it was drawn."""
        return self.cell_centres.get(cell)


class Renderer:
    """Draws frames of a fixed size."""

    def __init__(self, width: int, height: int) -> None:
        """Create a renderer that draws width x height pixel frames.

        Call after pygame.init(), since it loads a font.
        """
        self.width = width
        self.height = height
        self.surface = pygame.Surface((width, height))
        # The screen point where the cube's centre (the origin) is drawn.
        self.centre_x = width // 2
        self.centre_y = height // 2
        # Pixels per unit (one cell width) at the depth of the cube's centre.
        self.scale = 55
        # How far the viewer is from the cube's centre, in units. Smaller
        # values make the perspective stronger (near cells look much bigger
        # than far ones). The cube's corners are at most about 7 units from
        # its centre, so the cube always stays in front of the viewer.
        self.distance = 18
        # Font(None) is pygame's built-in font, which also works in the
        # browser build (system fonts are not available there).
        self.number_font = pygame.font.Font(None, 24)

    def render(self, game_round: Round, view: View) -> RenderedFrame:
        """Draw one frame of the cube for the round and view."""
        self.surface.fill(BACKGROUND_COLOUR)

        visible_cells = view.visible_cells()
        faces = self._draw_cube(game_round, view, visible_cells)
        self._draw_numbers(game_round, faces)
        self._draw_cursor(view)

        # Record where each cell's centre lands on screen, so the UI can
        # move the keyboard cursor in the direction the player sees.
        cell_centres = {}
        for cell in visible_cells:
            position = self._project(self._cell_centre(cell), view)
            if position is not None:
                cell_centres[cell] = position

        return RenderedFrame(self.surface, faces, cell_centres)

    # ------------------------------------------------------------------
    # Projection
    # ------------------------------------------------------------------

    @staticmethod
    def _cell_centre(cell: Coord) -> tuple[float, float, float]:
        """Position of a cell's centre, with the cube centred on the origin.

        Cell indexes run from 0 to CUBE_SIZE - 1, so subtracting the middle
        index (3.5 for an 8 x 8 x 8 cube) puts the cube's centre at
        (0, 0, 0). For example, cell (0, 0, 0) is at (-3.5, -3.5, -3.5).
        The cube must be centred so that rotating it turns it in place
        instead of swinging it around a corner.
        """
        middle = (CUBE_SIZE - 1) / 2
        x, y, z = cell
        return (x - middle, y - middle, z - middle)

    @staticmethod
    def _rotate(point, view: View) -> tuple[float, float, float]:
        """Rotate a 3D point by the view's angles: first about x, then y.

        The point is rotated about the origin, which is the cube's centre.
        The same rotation also works on a direction, such as a face's
        normal, because a direction is a point measured from the origin.
        """
        x, y, z = point

        # Rotate about the x axis: x stays the same, and (y, z) turns by
        # angle_x in the y-z plane. This is the standard 2D rotation
        #     new_a = a * cos - b * sin
        #     new_b = a * sin + b * cos
        # with a = y and b = z. A negative angle_x moves the top of the cube
        # (large y) towards the viewer (smaller z).
        cos_x = math.cos(view.angle_x)
        sin_x = math.sin(view.angle_x)
        y1 = y * cos_x - z * sin_x
        z1 = y * sin_x + z * cos_x

        # Then rotate about the y axis: y stays the same, and (x, z) turns by
        # angle_y. A positive angle_y moves the right side of the cube
        # (large x) towards the viewer.
        cos_y = math.cos(view.angle_y)
        sin_y = math.sin(view.angle_y)
        x2 = x * cos_y + z1 * sin_y
        z2 = -x * sin_y + z1 * cos_y
        return (x2, y1, z2)

    def _project(self, point, view: View) -> tuple[int, int] | None:
        """Project a 3D point to the screen, or None if it is behind the viewer.

        Uses perspective projection: a point's on-screen distance from the
        centre shrinks in proportion to how far it is from the viewer.
        """
        x, y, z = self._rotate(point, view)

        # The viewer is at z = -distance, so the point is (distance + z)
        # units in front of the viewer. Zero or less would put it level
        # with or behind the viewer, where it cannot be drawn.
        depth_from_viewer = self.distance + z
        if depth_from_viewer <= 0.1:
            return None

        # Perspective factor: exactly 1 at the cube's centre (z = 0), below
        # 1 for points further away (z > 0), and above 1 for nearer points.
        # For example, with distance 18, a point at z = 2 is drawn at
        # 18 / 20 = 0.9 times the size.
        factor = self.distance / depth_from_viewer

        # Scale to pixels and move to the screen's centre. Screen y grows
        # downwards but 3D y grows upwards, so y is subtracted.
        screen_x = int(self.centre_x + x * self.scale * factor)
        screen_y = int(self.centre_y - y * self.scale * factor)
        return (screen_x, screen_y)

    def _faces_viewer(self, face_centre, normal, view: View) -> bool:
        """Return True if a face with this centre and outward normal points
        towards the viewer.

        This is back-face culling: a face pointing away from the viewer is
        on the far side of its cell, so it is never seen and need not be
        drawn.
        """
        centre_x, centre_y, centre_z = self._rotate(face_centre, view)
        normal_x, normal_y, normal_z = self._rotate(normal, view)

        # Line of sight: from the viewer at (0, 0, -distance) to the face's
        # centre, found by subtracting the viewer's position.
        sight_x = centre_x
        sight_y = centre_y
        sight_z = centre_z + self.distance

        # The dot product of two directions is negative when they point
        # more than 90 degrees apart. A negative result here means the
        # normal points back towards the viewer, so the face is seen.
        dot_product = normal_x * sight_x + normal_y * sight_y + normal_z * sight_z
        return dot_product < 0

    # ------------------------------------------------------------------
    # Drawing
    # ------------------------------------------------------------------

    @staticmethod
    def _cell_fill(game_round: Round, cell: Coord, layer_isolated: bool):
        """Base fill colour of a cell, from its state in the round.

        The checks are in priority order: a cell that matches more than one
        state (for example, a correct cell that is also one to add up) gets
        the colour of the first match.
        """
        if cell == game_round.starter:
            return STARTER_FILL
        if cell in game_round.incorrect_cells:
            return INCORRECT_FILL
        # The cells to add up, so the player can tell them apart from the
        # rest of the found line.
        if cell in game_round.addition_cells:
            return ADDITION_FILL
        if cell in game_round.correct_cells:
            return CORRECT_FILL
        if layer_isolated:
            return LAYER_FILL
        return HIDDEN_FILL

    def _draw_cube(self, game_round: Round, view: View, visible_cells):
        """Draw every outward-facing face of the visible cells, back to front.

        Returns the drawn faces, furthest first. RenderedFrame uses them to
        find which cell is under the mouse.
        """
        layer_isolated = view.layer_axis is not None
        faces = []
        for cell in visible_cells:
            centre = self._cell_centre(cell)
            base_fill = self._cell_fill(game_round, cell, layer_isolated)

            for corners, normal, brightness in FACE_DEFINITIONS:
                # Skip faces hidden against a neighbouring visible cell.
                # Adding the normal to the cell's index gives the cell on
                # the other side of this face. If that cell is also drawn,
                # the two faces touch and neither can be seen. This keeps
                # only the outside of the cube (or of the isolated layer),
                # which is far fewer faces to sort and draw.
                neighbour = (cell[0] + normal[0], cell[1] + normal[1], cell[2] + normal[2])
                if neighbour in visible_cells:
                    continue

                # Skip faces pointing away from the viewer. With perspective,
                # whether a face is seen depends on where it is, not just on
                # its direction: compare the normal with the line from the
                # viewer (at z = -distance) to the face's centre.
                face_centre = (centre[0] + normal[0] * .5,
                               centre[1] + normal[1] * .5,
                               centre[2] + normal[2] * .5)
                if not self._faces_viewer(face_centre, normal, view):
                    continue

                # The face's corners in 3D: the cell's centre plus each
                # corner's offset.
                vertices = []
                for corner_x, corner_y, corner_z in corners:
                    vertices.append((centre[0] + corner_x, centre[1] + corner_y, centre[2] + corner_z))

                # Project each corner to the screen, and add up the corners'
                # rotated z values to get the face's average depth for
                # sorting. A face with any corner behind the viewer is not
                # drawn.
                polygon = []
                depth_total = 0.0
                for vertex in vertices:
                    depth_total += self._rotate(vertex, view)[2]
                    polygon.append(self._project(vertex, view))
                if None in polygon:
                    continue

                # Darken the cell's colour by the face's brightness
                # (1.0 keeps the full colour).
                fill = (int(base_fill[0] * brightness),
                        int(base_fill[1] * brightness),
                        int(base_fill[2] * brightness))
                faces.append(DrawnFace(depth_total / len(vertices), polygon, cell, fill))

        # Painter's algorithm: draw the furthest faces first, so each nearer
        # face is painted over whatever is behind it, like layers of paint.
        # The faces left at this point are the outside of a box (the whole
        # cube or one layer) that point towards the viewer, and those hardly
        # ever overlap on screen. So sorting by each face's average depth is
        # enough here; a scene where shapes overlap a lot would need a more
        # careful method.
        faces.sort(key=lambda face: face.depth, reverse=True)
        for face in faces:
            pygame.draw.polygon(self.surface, face.fill, face.polygon)
            pygame.draw.polygon(self.surface, FACE_EDGE_COLOUR, face.polygon, 1)
        return faces

    def _draw_numbers(self, game_round: Round, faces: list[DrawnFace]) -> None:
        """Write each revealed cell's number on its nearest unblocked face.

        A cell can show up to three faces. The number goes on the nearest
        one whose centre is not hidden behind another cell, so the number is
        always readable and written only once. If every face's centre is
        hidden, the number is not drawn.
        """
        base = game_round.ruleset.number_base
        revealed = game_round.revealed_cells

        # Group the drawn faces of each revealed cell.
        faces_by_cell: dict[Coord, list[DrawnFace]] = {}
        for face in faces:
            if face.cell in revealed:
                faces_by_cell.setdefault(face.cell, []).append(face)

        for cell, cell_faces in faces_by_cell.items():
            # Try the nearest face first.
            cell_faces.sort(key=lambda face: face.depth)
            for face in cell_faces:
                centre = _polygon_centre(face.polygon)
                if self._is_covered(face, centre, faces):
                    continue
                self._draw_number(to_display(game_round.value_at(cell), base), centre)
                break

    @staticmethod
    def _is_covered(face: DrawnFace, point, faces: list[DrawnFace]) -> bool:
        """Return True if another cell's nearer face is drawn over the point.

        Faces of the same cell are skipped, since they cannot hide each
        other's numbers.
        """
        for other in faces:
            if other.cell != face.cell and other.depth < face.depth:
                if _point_in_polygon(point, other.polygon):
                    return True
        return False

    def _draw_number(self, text: str, centre) -> None:
        """Draw outlined text so it reads on any fill colour."""
        label = self.number_font.render(text, True, NUMBER_TEXT_COLOUR)
        outline = self.number_font.render(text, True, NUMBER_OUTLINE_COLOUR)
        rect = label.get_rect(center=(int(centre[0]), int(centre[1])))
        # Draw the dark copy one pixel left, right, up and down, then the
        # light text on top. This leaves a thin dark border around each
        # letter.
        for offset_x, offset_y in [(-1, 0), (1, 0), (0, -1), (0, 1)]:
            self.surface.blit(outline, (rect.x + offset_x, rect.y + offset_y))
        self.surface.blit(label, rect)

    def _draw_cursor(self, view: View) -> None:
        """Outline the cursor cell.

        All 12 edges are drawn on top of everything, even edges at the
        back of the cell, so the cursor can be found when it is hidden
        behind other cells. An edge with an end behind the viewer is
        skipped.
        """
        centre = self._cell_centre(view.cursor)
        corners = []
        for corner_x, corner_y, corner_z in CELL_CORNERS:
            point = (centre[0] + corner_x, centre[1] + corner_y, centre[2] + corner_z)
            corners.append(self._project(point, view))

        for start, end in CELL_EDGES:
            if corners[start] is not None and corners[end] is not None:
                pygame.draw.line(self.surface, CURSOR_COLOUR, corners[start], corners[end], 3)


def _polygon_centre(polygon) -> tuple[float, float]:
    """Return the average of a polygon's screen corners.

    A projected face is always a convex four-sided shape, so this point is
    always inside it. It is where the face's number is written.
    """
    total_x = 0
    total_y = 0
    for x, y in polygon:
        total_x += x
        total_y += y
    return (total_x / len(polygon), total_y / len(polygon))


def _point_in_polygon(point, polygon) -> bool:
    """Return whether a screen point lies inside a polygon (ray casting).

    Imagine a ray going from the point straight to the right. Each time it
    crosses an edge of the polygon, it passes from inside to outside or
    back again. So the point is inside when the ray crosses an odd number
    of edges, and outside when it crosses an even number (including zero).
    """
    point_x, point_y = point
    inside = False

    # Walk round the edges. Each edge joins corner `previous` to corner
    # `current`; starting `previous` at the last corner includes the edge
    # that closes the shape.
    previous = len(polygon) - 1
    for current in range(len(polygon)):
        x_current, y_current = polygon[current]
        x_previous, y_previous = polygon[previous]

        # The ray can only cross this edge if one end is above the point's
        # height and the other is not. Using ">" for both ends means a ray
        # through a corner counts for only one of the two edges that meet
        # there, so the corner is not counted twice. This test also rules
        # out flat edges, so the division below never divides by zero.
        if (y_current > point_y) != (y_previous > point_y):
            # Where the edge reaches the point's height: how far along the
            # edge that height is (0 at `current`, 1 at `previous`), times
            # the edge's width, plus the start of the edge.
            fraction = (point_y - y_current) / (y_previous - y_current)
            crossing_x = x_current + fraction * (x_previous - x_current)

            # Count the crossing only if it is to the right of the point,
            # since the ray only goes right.
            if point_x < crossing_x:
                inside = not inside
        previous = current
    return inside
