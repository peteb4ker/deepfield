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
| Lead | Stereo and singing. Each note starts on its own pitch, with no glide. |
| Chord stab | Deep-house chord hits, short and with a strong attack, set in a wide space. |

## Design rules

- **Width comes from the voice.** Each voice is a pair of oscillators panned
  apart, each with its own filter. The patches are designed for stereo and
  aren't checked in mono.
- **Pads are bright and thick.** They carry an octave unison layer and sit open
  enough to cut through. Abyss is the darker exception.
- **Movement is slow and subtle.** Filter and pan drift run one cycle per 8
  bars at shallow depths, and CC 76 scales them.
- **Both parts share one space.** The same chorus, echo and reverb, set at
  build time, serve every patch. CC 93, 75 and 91 push it further.
- **The output runs hot.** The bus soft-clipper catches peaks just under full
  scale, and levels are trimmed at the mixer.
- **A bank plays at even loudness,** matched K-weighted in the simulator.
- **Velocity changes the level partly.** The softest note is 12–18 dB below the
  loudest, depending on the part.
- **A harder note is brighter.** Velocity moves the cutoff by up to 1.5 octaves
  over its range (`vel_oct`), and a note at velocity 100 plays the patch's
  `cutoff_hz`. Sirens' velocity drives its soft-clip instead.
