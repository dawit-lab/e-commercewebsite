"""Self-contained SVG CAPTCHA backed by a signed, single-use session challenge.

No external image libraries or third-party CAPTCHA services are needed: the
challenge is rendered as SVG, while only a timestamped signature of the answer
is kept in the user's session.
"""

import hmac
import secrets
from xml.sax.saxutils import escape

from django import forms
from django.conf import settings
from django.core import signing
from django.http import HttpResponse

ALPHABET = '23456789ABCDEFGHJKLMNPQRSTUVWXYZ'
SALT = 'negade-captcha'


def ensure_captcha(request):
    """Create a challenge in the session if none valid exists yet."""
    data = request.session.get('captcha')
    if data:
        try:
            signing.loads(data, salt=SALT, max_age=settings.CAPTCHA_TTL_SECONDS)
            return
        except signing.BadSignature:
            pass
    return build_captcha(request)


def build_captcha(request):
    """Generate a fresh answer, store its signature in the session, return SVG."""
    answer = ''.join(secrets.choice(ALPHABET) for _ in range(settings.CAPTCHA_LENGTH))
    request.session['captcha'] = signing.dumps(answer, salt=SALT)
    return captcha_svg(answer)


def captcha_svg(text):
    """Render distorted CAPTCHA text as an SVG image."""
    width, height = 180, 56
    rng = secrets.SystemRandom()
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-label="Verification code">',
        '<rect width="100%" height="100%" fill="#f4f7f5"/>',
    ]

    # Background noise lines and dots
    for _ in range(9):
        x1, y1 = rng.randint(0, width), rng.randint(0, height)
        x2, y2 = rng.randint(0, width), rng.randint(0, height)
        color = rng.choice(['#c7d6ce', '#d9e2dd', '#b9c9c0'])
        parts.append(
            f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" '
            f'stroke="{color}" stroke-width="1"/>'
        )
    for _ in range(28):
        cx, cy = rng.randint(0, width), rng.randint(0, height)
        parts.append(f'<circle cx="{cx}" cy="{cy}" r="1.2" fill="#b9c9c0"/>')

    step = (width - 24) / max(len(text), 1)
    colors = ['#1f4d3a', '#2d6a4f', '#174231', '#356b53']
    for index, char in enumerate(text):
        x = 12 + index * step + rng.uniform(-3, 3)
        y = 38 + rng.uniform(-4, 4)
        angle = rng.uniform(-18, 18)
        size = rng.randint(28, 35)
        color = rng.choice(colors)
        font = rng.choice(['DejaVu Sans, Arial, sans-serif', 'Courier New, monospace'])
        parts.append(
            f'<text x="{x:.1f}" y="{y:.1f}" font-family="{font}" '
            f'font-size="{size}" font-weight="700" fill="{color}" '
            f'transform="rotate({angle:.1f} {x:.1f} {y:.1f})">'
            f'{escape(char)}</text>'
        )
    parts.append('</svg>')
    return ''.join(parts)


def validate_captcha(request, value):
    """Validate and consume the session CAPTCHA. Returns False on failure."""
    if not settings.CAPTCHA_ENABLED:
        return True

    raw = request.session.pop('captcha', None)
    if not raw:
        return False

    try:
        expected = signing.loads(raw, salt=SALT, max_age=settings.CAPTCHA_TTL_SECONDS)
    except signing.BadSignature:
        return False

    supplied = str(value or '').strip().upper()
    return bool(supplied and hmac.compare_digest(supplied, str(expected).upper()))


def captcha_image(request):
    """Serve the current (or a freshly generated) SVG CAPTCHA challenge."""
    svg = build_captcha(request)
    response = HttpResponse(svg, content_type='image/svg+xml')
    response['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
    response['Pragma'] = 'no-cache'
    response['X-Content-Type-Options'] = 'nosniff'
    return response


class CaptchaWidget(forms.TextInput):
    template_name = 'accounts/captcha_widget.html'


class CaptchaField(forms.CharField):
    """Form field that validates a signed, single-use session CAPTCHA."""

    request = None

    def __init__(self, *args, **kwargs):
        kwargs.setdefault('label', 'Verification code')
        kwargs.setdefault('max_length', 10)
        kwargs.setdefault('help_text', 'Enter the characters shown above (case-insensitive).')
        kwargs.setdefault('widget', CaptchaWidget(attrs={
            'placeholder': 'Enter the code',
            'autocomplete': 'off',
            'autocapitalize': 'characters',
        }))
        super().__init__(*args, **kwargs)

    def clean(self, value):
        value = super().clean(value)
        if settings.CAPTCHA_ENABLED and not validate_captcha(self.request, value):
            raise forms.ValidationError(
                'Incorrect or expired verification code. Click "New code" and try again.'
            )
        return value


def attach_captcha(form, request):
    """Bind the request to the CAPTCHA field and ensure a challenge exists."""
    if 'captcha' not in form.fields:
        return
    form.fields['captcha'].request = request
    if settings.CAPTCHA_ENABLED:
        ensure_captcha(request)
