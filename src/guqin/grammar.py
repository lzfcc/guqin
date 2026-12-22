import re

from . import components as cp


SLOTS = ('fingerOrOpen', 'hui', 'modifier', 'stroke', 'string')
STROKES = [*cp.RULES['rightHand'], '踢']
SINGLE = re.compile(
    f"(?:(散)|({cp.field_pattern('pressed', 'finger')})({cp.field_pattern('pressed', 'hui')}))?"
    f"({cp.field_pattern('slide', 'modifier')})?({'|'.join(STROKES)})({cp.field_pattern('pressed', 'string')})"
)


def parse(text):
    match = SINGLE.fullmatch(re.sub(r'[\s·]', '', text))
    if not match:
        return None
    mode, finger, position, modifier, stroke, string = match.groups('')
    if mode and modifier:
        return None
    return mode or finger, position, modifier, stroke, string


def compose(parts):
    """Only accept a combination if its rendering preserves every slot."""
    text = ''.join(parts)
    return text if parse(text) == tuple(parts) else None
