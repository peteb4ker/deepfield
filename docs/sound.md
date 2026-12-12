# Sound

The sound deepfield aims for: the genre, the roles of its parts and the
design rules every patch follows. What each patch is lives
in [patches](patches.md) and in the `PADS` and `LEADS` banks in `sketch.py`.

## Target

Melodic techno and deep house. The AMYboard plays the stereo poly parts of a
rack where other modules cover bass and mono plucks.

| Role | Aim |
|---|---|
| Pad | Deep, wide and evolving. Sits under the track and moves slowly. |
| Lead | Stereo, singing, with glide. |
| Chord stab | Deep-house chord hits: short, punchy, with lush space. |

## Design rules

- **Stereo first.** Each voice is a pair of oscillators panned apart, each with
  its own filter, so the width comes from the sound itself. Mono compatibility
  isn't a constraint.
- **Bright and thick.** Pads carry an octave unison layer and sit open enough
  to cut through; dark patches are the exception (Abyss).
- **Slow, subtle movement.** Filter and pan drift run one cycle per 8 bars at
  shallow depths; CC 76 scales them.
- **One space.** Both parts share one chorus, echo and reverb, fixed at build
  time; no patch has effects of its own. CC 75, 91 and 93 push it further.
- **A hot output.** The bus soft-clipper catches peaks just under full scale;
  levels are trimmed at the mixer.
- **Even loudness across a bank**, matched K-weighted in the simulator.
- **Partial velocity response:** the softest note is 12–18 dB below the
  loudest, depending on the part.
