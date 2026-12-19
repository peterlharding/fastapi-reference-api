"""The sample books' covers: drawn here, where an app of its own would serve files it was sent."""

from fastapi import APIRouter, Response

router = APIRouter(include_in_schema=False)


@router.get("/images/covers/{id}.svg")
def cover(id: int) -> Response:
    hue = id * 47 % 360
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 180">'
        f'<rect width="120" height="180" fill="hsl({hue} 45% 38%)"/>'
        f'<path d="M14 0v180" stroke="hsl({hue} 45% 28%)" stroke-width="6"/>'
        '<path d="M36 50h60M36 66h44" stroke="#fff" stroke-width="6" stroke-linecap="round"/></svg>')
    return Response(svg, media_type="image/svg+xml", headers={"Cache-Control": "public, max-age=3600"})
