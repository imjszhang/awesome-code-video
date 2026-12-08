\version "2.24.0"

\header {
  title = "Prélude in F-sharp Minor"
  subtitle = "In the style of Alexander Scriabin"
  composer = "Composed in LilyPond"
  tagline = ##f
}

\paper {
  #(set-paper-size "letter")
  top-margin = 16\mm
  bottom-margin = 16\mm
  left-margin = 16\mm
  right-margin = 16\mm
  system-system-spacing.basic-distance = #14
  ragged-last-bottom = ##f
}

% ==============================================================================
% Global key, meter, and final barline (shared by both staves)
% Form: Expanded Ternary / Poetic Arch (36 measures, 6/8)
%   Section A   (mm. 1-8):   Exposition — Lento, languido e misterioso
%   Section A'  (mm. 9-16):  Intensified restatement — Poco più mosso
%   Section B   (mm. 17-24): Ecstatic minor-third/octatonic development & climax
%   Section A'' (mm. 25-30): Transfigured recapitulation — A tempo, sotto voce
%   Coda        (mm. 31-36): Mystic dissolution into F# major — Lento assai
% ==============================================================================

global = {
  \key fis \minor
  \time 6/8
  s2. * 36 |
  \bar "|."
}

% ==============================================================================
% Score-level tempo markings (placed once in the upper staff)
% ==============================================================================

tempoMarks = {
  % Section A (mm. 1-8)
  \tempo "Lento, languido e misterioso" 4. = 42
  s2. * 8 |

  % Hide printed metronome numbers for subsequent rubato/character indications
  % while preserving tempo changes for MIDI playback.
  \set Score.tempoHideNote = ##t

  % Section A' (mm. 9-16)
  \tempo "Poco più mosso, espressivo e rubato" 4. = 46
  s2. * 7 |
  \tempo "poco rit." 4. = 42
  s2. |

  % Section B (mm. 17-24)
  \tempo "Agitato, con desiderio" 4. = 50
  s2. * 2 |
  \tempo "Più animato" 4. = 54
  s2. * 2 |
  \tempo "Esaltato" 4. = 58
  s2. * 2 |
  \tempo "Con estasi, allargando" 4. = 46
  s2. |
  \tempo "Molto rit." 4. = 38
  s2. |

  % Section A'' (mm. 25-30)
  \tempo "A tempo, sotto voce" 4. = 42
  s2. * 6 |

  % Coda (mm. 31-36)
  \tempo "Lento assai, misterioso" 4. = 36
  s2. * 4 |
  \tempo "Morendo" 4. = 32
  s2. * 2 |
}

% ==============================================================================
% Right Hand — Voice 1 (Soprano melody)
% Absolute pitch mode used throughout for exact register control.
% ==============================================================================

upperOne = {
  \clef treble

  % --- Section A (mm. 1-8) ---
  % m. 1: F#m9 -> G#ø7
  \voiceOne
  r8 cis'8( a'8~ a'8 gis'8 fis'8 |
  % m. 2: C#7(b5) -> G13(#11) [Mystic]
  eis'4. \tuplet 2/3 { e'8 cis'8) } |
  % m. 3: Bm9 -> D13(#11) [Mystic]
  d'8( fis'8 b'8~ b'8 a'8 gis'8 |
  % m. 4: C#7sus4 -> C#7(b9, b5)
  fis'4. eis'4.) |

  % m. 5: F#m9 -> E13
  r8 cis'8( cis''8~ cis''8 b'8 a'8 |
  % m. 6: Amaj9(#11) -> C13(#11) [Mystic]
  gis'4. \tuplet 2/3 { a'8 fis'8) } |
  % m. 7: Gmaj9/B -> E#dim7/G#
  g'4( fis'8 eis'8 fis'8 gis'8 |
  % m. 8: C#7(b9, 13) -> C#7(b9, b5) + anacrusis to A'
  a'4 gis'8 eis'4) cis''8( |

  % --- Section A' (mm. 9-16) ---
  % m. 9: F#m9 -> G#ø7/B (soaring octave higher with quintuplet turn)
  a''4.~ \tuplet 5/3 { a''8 gis''8 a''8 gis''8 fis''8 } |
  % m. 10: C#7(b5) -> G13(#11) [Mystic]
  eis''4. \tuplet 2/3 { e''8 cis''8) } |
  % m. 11: F#7(b9) [tritone leap] -> Bm9
  d''8( cis''8 g''8~ g''8 fis''8 d''8) |
  % m. 12: Em13 -> E#dim7/G (C#7b5)
  cis''8( e''8 b''8~ b''8 a''8 g''8) |

  % m. 13: F#m9 -> D13(#11)
  fis''4.~( \tuplet 2/3 { fis''8 e''8) } |
  % m. 14: G#ø7 -> C#13 -> C#7(b9)
  d''4( cis''8 ais'4 gis'8 |
  % m. 15: F#m9 -> F#m7/E
  fis'4.) r8 fis'8( gis'8 |
  % m. 16: D#ø7 -> E13 (syncopated pivot into Section B)
  a'4 b'8~ b'4 cis''8) |

  % --- Section B (mm. 17-24) ---
  % m. 17: Wave 1 — Am9 -> F#ø7/A
  r8 e'8( c''8~ c''8 b'8 a'8 |
  % m. 18: E7(b5) -> Bb13(#11) [Mystic]
  gis'4. \tuplet 2/3 { g'8 e'8) } |

  % m. 19: Wave 2 (up a minor 3rd) — Cm9 -> Aø7/C
  r8 g'8( es''8~ es''8 d''8 c''8 |
  % m. 20: G7(b5) -> Db13(#11) [Mystic]
  b'4. \tuplet 2/3 { bes'8 g'8) } |

  % m. 21: Wave 3 (up a minor 3rd, sharp enharmonic) — D#m9 -> F#13(#11) [Mystic]
  r8 ais'8( fis''8~ fis''8 e''8 dis''8) |
  % m. 22: G#13(#11) -> D13(#11) [tritone Mystic poles]
  eis''8( bis''4~ bis''8 b''8 a''8) |

  % m. 23: Summit Climax — C#13(#11) [Dominant Mystic blaze]
  g''8( dis'''4~ \tuplet 5/3 { dis'''8 cis'''8 b''8 ais''8 g''8) } |
  % m. 24: C#7(b9, b5) cascade into recapitulation
  fis''4.( \tuplet 5/6 { eis''16 d''16 b'16 g'16 eis'16) } |

  % --- Section A'' (mm. 25-30) ---
  % m. 25: F#m9 -> G#ø7 (ghostly return)
  r8 cis'8( a'8~ a'8 gis'8 fis'8 |
  % m. 26: C#7(b5) -> G13(#11) [Mystic]
  eis'4. \tuplet 2/3 { e'8 cis'8) } |
  % m. 27: Bm9 -> Gmaj9(#11) [Neapolitan radiance]
  d'8( fis'8 b'8~ b'8 a'8 fis'8 |
  % m. 28: C#13(#11) [transfigured climax chord, dolce]
  eis'4 ais'8~ \tuplet 2/3 { ais'8 gis'8) } |
  % m. 29: Dmaj7(#11) -> G13(#11)
  gis'4( fis'8 e'4 cis'8 |
  % m. 30: F#maj9 [Picardy major arrival]
  ais'4.~ ais'8 gis'8 fis'8) |

  % --- Coda (mm. 31-36) ---
  % m. 31: F#maj7 -> F#maj13 (Motif 'a' transformed to luminous major 6th)
  r8 cis''8( ais''8~ \tuplet 2/3 { ais''8 gis''8 } |
  % m. 32: F# Mystic quartal -> celestial ascent
  fis''4.) \oneVoice r8 ais''8( fis'''8~ |
  % m. 33: F#maj9 -> F#maj13 (ethereal descent)
  fis'''4. dis'''8 cis'''8 ais''8 |
  % m. 34: Complete F# Mystic chord -> pure F# major
  <ais' dis'' gis''>4. <ais' cis'' fis''>4.) |
  % m. 35: Quartal halo over rising overtone arpeggio
  r4. <eis' ais' dis''>4. |
  % m. 36: Final shimmering F#(add9)
  <gis' ais' cis'' fis''>2.\arpeggio\fermata |
}

% ==============================================================================
% Right Hand — Voice 2 (Chromatic inner alto counterpoint)
% ==============================================================================

upperTwo = {
  \voiceTwo

  % --- Section A (mm. 1-8) ---
  % m. 1
  s4. d'4. |
  % m. 2
  cis'4. b4. |
  % m. 3
  s8 cis'4 c'4. |
  % m. 4
  cis'4. d'4. |

  % m. 5
  s4. fis'4. |
  % m. 6
  dis'4. d'4. |
  % m. 7
  d'4. d'4. |
  % m. 8
  d'4. d'4 s8 |

  % --- Section A' (mm. 9-16) ---
  % m. 9
  s8 cis''4 d''4. |
  % m. 10
  b'4. a'4. |
  % m. 11
  ais'4. b'4. |
  % m. 12
  s4. cis''4. |

  % m. 13
  a'4( cis''8) b'4. |
  % m. 14
  a'4( gis'8) dis'4( d'8) |
  % m. 15
  cis'4. cis'4. |
  % m. 16
  fis'4. fis'4. |

  % --- Section B (mm. 17-24) ---
  % m. 17
  s4. e'4. |
  % m. 18
  d'4. c'4. |
  % m. 19
  s4. g'4. |
  % m. 20
  f'4. es'4. |

  % m. 21
  s4. <ais' bis'>4. |
  % m. 22
  s8 <fis'' ais''>4 <d'' fis''>4. |
  % m. 23
  s8 <eis'' b''>4 eis''4. |
  % m. 24
  <b' d''>4. s4. |

  % --- Section A'' (mm. 25-30) ---
  % m. 25
  s4. d'4. |
  % m. 26
  cis'4. b4. |
  % m. 27
  s8 cis'4 cis'4. |
  % m. 28
  dis'4. dis'4( cis'8) |
  % m. 29
  cis'4. b4. |
  % m. 30
  eis'4. dis'4. |

  % --- Coda (mm. 31-36) ---
  % m. 31
  s4. dis''4. |
  % m. 32
  <ais' dis''>4. s4. |
  % m. 33
  s2. |
  % m. 34
  s2. |
  % m. 35
  s2. |
  % m. 36
  s2. |
}

% ==============================================================================
% Left Hand — Wide undulating Scriabin arpeggiations & sweeping 16th waves
% ==============================================================================

lower = {
  \clef bass

  % --- Section A (mm. 1-8) ---
  % m. 1: F#m9 -> G#ø7
  fis,8( cis a) gis,8( d b) |
  % m. 2: C#7(b5) -> G13(#11)
  cis,8( b, g) g,8( f a) |
  % m. 3: Bm9 -> D13(#11)
  b,8( fis a) d,8( c fis) |
  % m. 4: C#7sus4 -> C#7(b9, b5)
  cis,8( b, gis) cis,8( b, g) |

  % m. 5: F#m9 -> E13
  fis,8( cis a) e,8( gis, d) |
  % m. 6: Amaj9(#11) -> C13(#11)
  a,8( e b) c,8( bes, e) |
  % m. 7: Gmaj9/B -> E#dim7/G#
  b,8( d a) gis,8( d eis) |
  % m. 8: C#7(b9, 13) -> C#7(b9, b5)
  cis,8( b, eis) cis,8( b, g) |

  % --- Section A' (mm. 9-16) ---
  % m. 9: F#m9 -> G#ø7/B
  fis,8( cis a) b,8( gis d') |
  % m. 10: C#7(b5) -> G13(#11)
  cis,8( b, g) g,8( f b) |
  % m. 11: F#7(b9) -> Bm9
  fis,8( e ais) b,8( fis d') |
  % m. 12: Em13 -> E#dim7/G
  e,8( b, g) g,8( eis b) |

  % m. 13: F#m9 -> D13(#11)
  fis,8( cis a) d,8( c fis) |
  % m. 14: G#ø7 -> C#13
  gis,8( fis b) cis,8( b, eis) |
  % m. 15: F#m9 -> F#m7/E
  fis,8( cis a) e,8( cis a) |
  % m. 16: D#ø7 -> E13
  dis,8( a, fis) e,8( d gis) |

  % --- Section B (mm. 17-24): Sweeping 16th-note waves ---
  % m. 17: Am9 -> F#ø7/A
  a,,16( e, b, c e a) a,,16( fis, c e fis c') |
  % m. 18: E7(b5) -> Bb13(#11)
  e,,16( d, gis, bes, d gis) bes,,16( as, c d e as) |
  % m. 19: Cm9 -> Aø7/C
  c,16( g, d es g c') c,16( a, es g a es') |
  % m. 20: G7(b5) -> Db13(#11)
  g,,16( f, b, des f b) des,16( ces es f g ces') |

  % m. 21: D#m9 -> F#13(#11)
  dis,16( ais, eis fis ais dis') fis,,16( e, ais, bis, dis ais) |
  % m. 22: G#13(#11) -> D13(#11)
  gis,,16( fis, bis, d eis bis) d,16( c fis gis b fis') |
  % m. 23: Summit — C#13(#11) -> C#13(#11)/G
  cis,,16( cis, g, b, eis g) g,16( b, eis g b eis') |
  % m. 24: C#7(b9, b5) suspension decelerating back to eighths
  cis,16( b, d g b d') cis,8( b, g) |

  % --- Section A'' (mm. 25-30) ---
  % m. 25: F#m9 -> G#ø7
  fis,8( cis a) gis,8( d b) |
  % m. 26: C#7(b5) -> G13(#11)
  cis,8( b, g) g,8( f a) |
  % m. 27: Bm9 -> Gmaj9(#11)
  b,8( fis a) g,8( d fis) |
  % m. 28: C#13(#11) -> C#13
  cis,8( b, g) cis,8( b, eis) |
  % m. 29: Dmaj7(#11) -> G13(#11)
  d,8( a, fis) g,8( f a) |
  % m. 30: F#maj9
  fis,8( cis ais) fis,8( cis gis) |

  % --- Coda (mm. 31-36) ---
  % m. 31: F#maj7 -> F#maj13
  fis,8( cis eis) fis,8( cis ais) |
  % m. 32: F# Mystic -> F#maj9
  fis,8( bis, e) fis,8( cis eis) |
  % m. 33: F#maj9 -> F#maj13
  fis,8( cis gis) fis,8( cis ais) |
  % m. 34: F# Mystic -> F# major
  fis,8( bis, e) fis,8( cis ais) |
  % m. 35: Rising F# overtone wave
  fis,,8( cis, fis, cis ais cis') |
  % m. 36: Deep tonic fifth-octave
  <fis,, cis, fis,>2.\fermata |
}

% ==============================================================================
% Centered Dynamics & Expressive Indications
% ==============================================================================

dynamics = {
  % --- Section A (mm. 1-8) ---
  % m. 1
  s4.\pp-\markup { \italic "dolcissimo" } s4.\< |
  % m. 2
  s4.\mp\> s4. |
  % m. 3
  s4.\p\< s4. |
  % m. 4
  s4.\mp\> s4.\pp |

  % m. 5
  s4.\p-\markup { \italic "espressivo" } s4.\< |
  % m. 6
  s4.\mp\> s4. |
  % m. 7
  s4.\p\< s4. |
  % m. 8
  s4.\mp\> s4\p s8\< |

  % --- Section A' (mm. 9-16) ---
  % m. 9
  s4.\mf s4.\> |
  % m. 10
  s4.\mp s4. |
  % m. 11
  s4.\< s4.\f |
  % m. 12
  s4.\< s4.\ff\> |

  % m. 13
  s4.\mf-\markup { \italic "dolce" } s4.\> |
  % m. 14
  s4.\mp s4.\> |
  % m. 15
  s4.\p s4. |
  % m. 16
  s4.\< s4.\mp |

  % --- Section B (mm. 17-24) ---
  % m. 17
  s4.\mp-\markup { \italic "con passione" } s4.\< |
  % m. 18
  s4.\mf\> s4. |
  % m. 19
  s4.\mp\< s4. |
  % m. 20
  s4.\f\> s4. |

  % m. 21
  s4.\mf\< s4. |
  % m. 22
  s4.\f\< s4. |
  % m. 23
  s4.\ff-\markup { \italic "estatico" } s4.\> |
  % m. 24
  s4.\mf\> s4.\p-\markup { \italic "come un sospiro" } |

  % --- Section A'' (mm. 25-30) ---
  % m. 25
  s4.\pp-\markup { \italic "una corda, dolcissimo" } s4. |
  % m. 26
  s4.\< s4.\p\> |
  % m. 27
  s4.\pp\< s4.\mp |
  % m. 28
  s4.\> s4.\p |
  % m. 29
  s4.\> s4.\pp |
  % m. 30
  s4.\pp-\markup { \italic "luminoso" } s4. |

  % --- Coda (mm. 31-36) ---
  % m. 31
  s4.\pp s4.\> |
  % m. 32
  s4.\ppp s4. |
  % m. 33
  s4.\ppp-\markup { \italic "come un'eco" } s4. |
  % m. 34
  s4.\pp\> s4.\ppp |
  % m. 35
  s2.-\markup { \italic "perdendosi" } |
  % m. 36
  s2.\ppp |
}

% ==============================================================================
% Damper Pedal (half-measure harmonic changes; full hold on final resonance)
% ==============================================================================

pedal = {
  % --- Section A (mm. 1-8) ---
  s4.\sustainOn s4.\sustainOff\sustainOn |
  s4.\sustainOff\sustainOn s4.\sustainOff\sustainOn |
  s4.\sustainOff\sustainOn s4.\sustainOff\sustainOn |
  s4.\sustainOff\sustainOn s4.\sustainOff\sustainOn |

  s4.\sustainOff\sustainOn s4.\sustainOff\sustainOn |
  s4.\sustainOff\sustainOn s4.\sustainOff\sustainOn |
  s4.\sustainOff\sustainOn s4.\sustainOff\sustainOn |
  s4.\sustainOff\sustainOn s4.\sustainOff\sustainOn |

  % --- Section A' (mm. 9-16) ---
  s4.\sustainOff\sustainOn s4.\sustainOff\sustainOn |
  s4.\sustainOff\sustainOn s4.\sustainOff\sustainOn |
  s4.\sustainOff\sustainOn s4.\sustainOff\sustainOn |
  s4.\sustainOff\sustainOn s4.\sustainOff\sustainOn |

  s4.\sustainOff\sustainOn s4.\sustainOff\sustainOn |
  s4.\sustainOff\sustainOn s4.\sustainOff\sustainOn |
  s4.\sustainOff\sustainOn s4.\sustainOff\sustainOn |
  s4.\sustainOff\sustainOn s4.\sustainOff\sustainOn |

  % --- Section B (mm. 17-24) ---
  s4.\sustainOff\sustainOn s4.\sustainOff\sustainOn |
  s4.\sustainOff\sustainOn s4.\sustainOff\sustainOn |
  s4.\sustainOff\sustainOn s4.\sustainOff\sustainOn |
  s4.\sustainOff\sustainOn s4.\sustainOff\sustainOn |

  s4.\sustainOff\sustainOn s4.\sustainOff\sustainOn |
  s4.\sustainOff\sustainOn s4.\sustainOff\sustainOn |
  s4.\sustainOff\sustainOn s4.\sustainOff\sustainOn |
  s4.\sustainOff\sustainOn s4.\sustainOff\sustainOn |

  % --- Section A'' (mm. 25-30) ---
  s4.\sustainOff\sustainOn s4.\sustainOff\sustainOn |
  s4.\sustainOff\sustainOn s4.\sustainOff\sustainOn |
  s4.\sustainOff\sustainOn s4.\sustainOff\sustainOn |
  s4.\sustainOff\sustainOn s4.\sustainOff\sustainOn |
  s4.\sustainOff\sustainOn s4.\sustainOff\sustainOn |
  s4.\sustainOff\sustainOn s4.\sustainOff\sustainOn |

  % --- Coda (mm. 31-36) ---
  s4.\sustainOff\sustainOn s4.\sustainOff\sustainOn |
  s4.\sustainOff\sustainOn s4.\sustainOff\sustainOn |
  s4.\sustainOff\sustainOn s4.\sustainOff\sustainOn |
  s4.\sustainOff\sustainOn s4.\sustainOff\sustainOn |
  % mm. 35-36: Catch entire rising F# overtone resonance into final fermata
  s2.\sustainOff\sustainOn |
  s4. s4 s8\sustainOff |
}

% ==============================================================================
% Printed Score Layout
% ==============================================================================

\score {
  \new PianoStaff \with {
    instrumentName = "Piano"
    pedalSustainStyle = #'mixed
  } <<
    \new Staff = "right" <<
      \global
      \tempoMarks
      \new Voice = "soprano" { \upperOne }
      \new Voice = "alto" { \upperTwo }
    >>
    \new Dynamics = "dynamics" \dynamics
    \new Staff = "left" <<
      \global
      \new Voice = "bass" { \lower }
    >>
    \new Dynamics = "pedal" \with {
      \override VerticalAxisGroup.staff-affinity = #UP
    } \pedal
  >>
  \layout {
    \context {
      \Score
      \override BarNumber.font-size = #-1
    }
  }
}

% ==============================================================================
% MIDI Playback Score (applies dynamics & pedal directly to Piano voices)
% ==============================================================================

\score {
  \new PianoStaff \with {
    midiInstrument = "acoustic grand"
  } <<
    \new Staff = "right" <<
      \global
      \tempoMarks
      \new Voice = "soprano" << \upperOne \dynamics \pedal >>
      \new Voice = "alto" << \upperTwo \dynamics >>
    >>
    \new Staff = "left" <<
      \global
      \new Voice = "bass" << \lower \dynamics \pedal >>
    >>
  >>
  \midi { }
}
