"""How to look at a page: the observation router. Plain rules over what the page itself shows,
never an extra model call.

The text view of a page (browser.read: its text, its buttons, fields and links with refs, its
tables in pages of rows) is the default and is enough for almost every page: lists, tables,
forms, articles. A page that draws what matters as pictures is the exception: a canvas, a chart
made of shapes, buttons that are only icons, a page with almost no text. There the text view
cannot say what is on screen, and an agent that is not told so guesses. Each read says when
that is the case, and why, so the agent can look at a picture of the page instead (browser.look,
when the agent has it) or say plainly that it could not read that part.
"""

from __future__ import annotations

# What the page draws, measured in the page: visible canvases (and the largest one's share of
# the window), charts drawn in SVG, visible buttons and links with no name at all (no text,
# label, title or alt), and big pictures. Only what is on screen or within two screens below.
VISUAL_SIGNS = r"""() => {
  const vw = innerWidth, vh = innerHeight, area = Math.max(1, vw * vh);
  const shown = el => {
    const r = el.getBoundingClientRect();
    if (r.width < 6 || r.height < 6 || r.bottom < 0 || r.right < 0 || r.top > vh * 3) return null;
    const s = getComputedStyle(el);
    return s.visibility === 'hidden' || s.display === 'none' || +s.opacity === 0 ? null : r;
  };
  const share = r => (Math.min(r.width, vw) * Math.min(r.height, vh)) / area;
  let canvases = 0, canvasShare = 0;
  for (const c of document.querySelectorAll('canvas')) {
    const r = shown(c);
    if (r) { canvases++; canvasShare = Math.max(canvasShare, share(r)); }
  }
  let charts = 0;
  for (const s of document.querySelectorAll('svg')) {
    const r = shown(s);
    if (r && share(r) >= 0.12 && (s.textContent || '').trim().length < 400
        && s.querySelectorAll('path,rect,circle,line,polyline,polygon').length >= 8) charts++;
  }
  const nameOf = el => {
    const label = (el.getAttribute('aria-labelledby') || '').split(/\s+/)
      .map(id => (id && document.getElementById(id)?.textContent) || '').join(' ');
    const inner = [...el.querySelectorAll('img[alt],[aria-label],[title]')]
      .map(x => x.getAttribute('alt') || x.getAttribute('aria-label')
                || x.getAttribute('title') || '')
      .join(' ');
    return [el.getAttribute('aria-label'), el.getAttribute('title'), el.innerText, el.value,
            el.getAttribute('alt'), label, inner].map(x => (x || '').trim()).join('');
  };
  let controls = 0, unnamed = 0;
  const kinds = 'button,a[href],[role=button],[role=link],[role=tab],[role=menuitem],' +
                'input[type=button],input[type=submit],input[type=image]';
  for (const el of document.querySelectorAll(kinds)) {
    if (!shown(el)) continue;
    controls++;
    if (!nameOf(el)) unnamed++;
  }
  let bigPictures = 0;
  for (const i of document.images) { const r = shown(i); if (r && share(r) >= 0.25) bigPictures++; }
  return { canvases, canvas_share: Math.round(canvasShare * 100) / 100, charts,
           controls, unnamed_controls: unnamed, big_pictures: bigPictures };
}"""

BIG_CANVAS = 0.25  # a canvas this much of the window is the page's content, not a decoration
FEW_WORDS = 150  # characters of text: a page with less, and pictures, is a picture of a page
UNNAMED_MIN, UNNAMED_SHARE = 5, 0.3  # icon-only buttons: this many, and this share of them all
MISSES = 2  # finds on the same page that matched nothing, in a row

LOOK = (
    'Look at a picture of it with browser.read {"look": "<what you need to know>"} before you '
    "act or report on that part."
)
NO_LOOK = (
    "You cannot see pictures, so do not guess what that part shows: report that it could not "
    "be read as text, and read or act only on what the text view does show."
)


def advise(signs: dict | None, text: str, misses: int = 0, can_look: bool = False) -> dict | None:
    """What a read says about how to look at this page: None when the text view is enough
    (almost always), else why it is not and what to do instead."""
    signs = signs or {}
    why = []
    if signs.get("canvas_share", 0) >= BIG_CANVAS:
        why.append("most of it is drawn on a canvas, which has no text to read")
    if signs.get("charts"):
        n = signs["charts"]
        charts = f"{n} chart{'s' if n > 1 else ''}"
        why.append(f"it shows {charts} drawn as graphics, values not in text")
    unnamed, controls = signs.get("unnamed_controls", 0), signs.get("controls", 0)
    if unnamed >= UNNAMED_MIN and unnamed >= UNNAMED_SHARE * max(controls, 1):
        why.append(f"{unnamed} of its {controls} buttons and links are icons with no name")
    if len(" ".join((text or "").split())) < FEW_WORDS and (
        signs.get("canvases") or signs.get("big_pictures") or signs.get("charts")
    ):
        why.append("it has almost no text, only pictures")
    if misses >= MISSES:
        why.append(f"what you looked for was not found on it {misses} times in a row")
    if not why:
        return None
    return {
        "text_view_enough": False,
        "why": "The text view cannot show all of this page: " + "; ".join(why) + ".",
        "next": LOOK if can_look else NO_LOOK,
    }
