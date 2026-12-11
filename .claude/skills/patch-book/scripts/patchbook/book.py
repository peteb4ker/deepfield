"""Gather everything the book shows from a repo checkout."""
import datetime
from dataclasses import dataclass, field
from pathlib import Path

from . import sketch, sources
from .model import build_patch
from .theme import KIND_CH, KIND_LABEL


@dataclass
class Info:
    version: str
    sha: str = 'no-git'
    dirty: bool = False
    date: str = ''
    boot_pad: str = ''
    boot_lead: str = ''


@dataclass
class Book:
    info: Info
    patches: list = field(default_factory=list)
    ideas: list = field(default_factory=list)   # docs/patches.md rows with no sound in the sketch
    controls: list = field(default_factory=list)

    def toc(self):
        """[(page, label, note)]: the cover is page 1."""
        entries, page = [], 2
        for p in self.patches:
            entries.append((page, p.name, '%s · ch %d' % (KIND_LABEL[p.kind].lower(), KIND_CH[p.kind])))
            page += 1
        if self.ideas:
            entries.append((page, 'On the drawing board', '%d proposed' % len(self.ideas)))
            page += 1
        entries.append((page, 'Live controls', 'MIDI and CV'))
        return entries

    @property
    def page_count(self):
        return self.toc()[-1][0]


def sketch_patches(module, blurbs, plan):
    """One Patch per PADS and LEADS entry, each built with the other part at its boot sound."""
    pads, leads = getattr(module, 'PADS', {}), getattr(module, 'LEADS', {})
    boot_pad = getattr(module, 'PAD_SOUND', next(iter(pads), ''))
    boot_lead = getattr(module, 'LEAD_SOUND', next(iter(leads), ''))
    center = getattr(module, 'CV_FILTER_CENTER_V', 2.5)
    patches = []
    for kind, bank in (('pad', pads), ('lead', leads)):
        for key, raw in bank.items():
            pad, lead = (key, boot_lead) if kind == 'pad' else (boot_pad, key)
            patches.append(build_patch(kind, key, module.boot_messages(pad, lead),
                                       blurb=blurbs.get(key, ''), plan=plan, cv_center_v=center,
                                       cutoff_hz=raw.get('cutoff_hz', 1000),
                                       right_synth=getattr(module, 'LEAD_R_SYNTH', None) if kind == 'lead' else None))
    return patches, boot_pad, boot_lead


def unbuilt(plan, patches):
    built = {p.key.lower() for p in patches} | {p.name.lower() for p in patches}
    return [v for k, v in plan.items() if k not in built]


def collect(root, today=None, git=sources.git_info):
    root = Path(root)
    path = root / 'sketch.py'
    src = path.read_text()
    module = sketch.load(path)
    plan = sources.patch_plan(sources.read_doc(root, 'patches.md'))
    patches, boot_pad, boot_lead = sketch_patches(module, sources.bank_blurbs(src), plan)
    sha, dirty = git(root)
    info = Info(version=sources.sketch_version(src), sha=sha, dirty=dirty,
                date=(today or datetime.date.today()).isoformat(),
                boot_pad=boot_pad, boot_lead=boot_lead)
    return Book(info=info, patches=patches, ideas=unbuilt(plan, patches),
                controls=sources.live_controls(sources.read_doc(root, 'control-map.md')))
