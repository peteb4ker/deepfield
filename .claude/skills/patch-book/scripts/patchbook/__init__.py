"""AMYboard patch book: read the repo, model each patch, draw a printable PDF.

Modules, in dependency order:
  textutil  text cleanup and wrapping (fonts are cp1252 only)
  theme     page size, colors, fonts, labels
  sketch    the repo's shared sketch loader (bench/loader.py), re-exported
  sources   read docs/*.md tables, sketch comments and git state
  model     the Patch dataclass and the pure maths the drawings use
  book      gather everything into a Book
  draw      drawing primitives (panels, stamps, knobs)
  panels    the six synth-panel modules on a patch page
  pages     whole pages
  render    Book -> PDF
  cli       command line
"""
