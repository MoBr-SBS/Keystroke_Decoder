"""Keyboard Acoustic Analyzer (kaa).

A learning / research tool for a school IT-security project about
"keyboard acoustic emanations": the idea that the sound of typing leaks
information about what is being typed.

The package is split into two layers:

* Pure signal-processing modules (``audio_io``, ``detection``, ``features``,
  ``clustering``, ``sequence``, ``pipeline``, ``config``). They never import
  PyQt, so they can be unit-tested and reused without a GUI.
* The ``gui`` sub-package, which only builds the user interface and calls into
  ``pipeline``.
"""

__version__ = "0.1.0"
