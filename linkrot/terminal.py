"""Helpers for displaying untrusted text safely in a terminal."""


def escape_controls(value, preserve_layout=False):
    """Render terminal control characters as visible hexadecimal escapes."""
    text = str(value)
    return "".join(
        "\\x{:02x}".format(ord(char))
        if (ord(char) < 32 or 127 <= ord(char) <= 159)
        and not (preserve_layout and char in "\n\t")
        else char
        for char in text
    )
