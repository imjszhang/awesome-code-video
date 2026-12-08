\version "2.24.0"

\header {
  title = "Prélude"
  subtitle = "pour piano"
  composer = "Dans le style de Claude Debussy"
  tagline = ##f
}

#(set-global-staff-size 19)

\paper {
  #(set-paper-size "a4")
  top-margin = 16\mm
  bottom-margin = 16\mm
  left-margin = 16\mm
  right-margin = 16\mm
  ragged-last-bottom = ##f
  system-system-spacing.basic-distance = #14
  system-system-spacing.minimum-distance = #10
  markup-system-spacing.basic-distance = #12
  score-markup-spacing.basic-distance = #10
}

% ==============================================================================
% Prélude — (... L'étang dans la brume)
% Form: Introduction (mm. 1-4) - A (mm. 5-16) - B (mm. 17-28)
%       - C Climax & Whole-Tone Bridge (mm. 29-36)
%       - A' Transfigured (mm. 37-48) - Coda (mm. 49-56)
% ==============================================================================

global = {
  % --- Introduction (mm. 1-4) ---
  \key des \major
  \time 4/4
  \set Score.tempoHideNote = ##f
  \tempo \markup {
    \bold "Lent et rêveur"
    \normal-text \italic ", dans une sonorité douce et enveloppée"
  } 4 = 54
  s1 | % m. 1
  s1 | % m. 2
  s1 | % m. 3
  s1 | % m. 4

  % --- Section A (mm. 5-16) ---
  s1 | % m. 5
  s1 | % m. 6
  \time 3/4
  \set Score.tempoHideNote = ##t
  \tempo \markup { \italic "cédez un peu" } 4 = 48
  s2. | % m. 7
  \time 4/4
  \tempo \markup { \italic "au Mouvt" } 4 = 54
  s1 | % m. 8
  \tempo \markup { \italic "un peu plus soutenu" } 4 = 56
  s1 | % m. 9
  s1 | % m. 10
  s1 | % m. 11
  s1 | % m. 12
  \tempo \markup { \italic "flottant et doux" } 4 = 52
  s1 | % m. 13
  s1 | % m. 14
  \time 3/4
  \tempo \markup { \italic "cédez" } 4 = 46
  s2. | % m. 15
  \time 4/4
  \tempo \markup { \italic "très retenu, en suspens" } 4 = 42
  s1 | % m. 16

  % --- Section B: Luminous Ripples (mm. 17-28) ---
  \bar "||"
  \key a \major
  \set Score.tempoHideNote = ##f
  \tempo \markup { \bold "Un peu animé et lumineux" } 4 = 64
  s1 | % m. 17
  s1 | % m. 18
  s1 | % m. 19
  s1 | % m. 20
  s1 | % m. 21
  s1 | % m. 22
  s1 | % m. 23
  s1 | % m. 24
  \set Score.tempoHideNote = ##t
  \tempo \markup { \italic "doux et chaud" } 4 = 60
  s1 | % m. 25
  s1 | % m. 26
  \tempo \markup { \italic "en animant un peu" } 4 = 66
  s1 | % m. 27
  s1 | % m. 28

  % --- Section C: Climax & Whole-Tone Bridge (mm. 29-36) ---
  \tempo \markup { \bold "Large, lumineux et sonore" } 4 = 60
  s1 | % m. 29
  s1 | % m. 30
  \time 5/4
  s1*5/4 | % m. 31
  \time 4/4
  \tempo \markup { \italic "en élargissant" } 4 = 54
  s1 | % m. 32
  \tempo \markup { \italic "Flottant, mystérieux et voilé" } 4 = 50
  s1 | % m. 33
  s1 | % m. 34
  \bar "||"
  \key des \major
  \tempo \markup { \italic "un peu retenu, voilé" } 4 = 46
  s1 | % m. 35
  \time 3/4
  \tempo \markup { \italic "cédez beaucoup" } 4 = 42
  s2. | % m. 36

  % --- Section A': Transfigured Recapitulation (mm. 37-48) ---
  \bar "||"
  \time 4/4
  \tempo \markup { \bold "Au Mouvt" \normal-text \italic " (Lent et rêveur)" } 4 = 54
  s1 | % m. 37
  s1 | % m. 38
  s1 | % m. 39
  s1 | % m. 40
  s1 | % m. 41
  s1 | % m. 42
  \tempo \markup { \italic "très doux et flottant" } 4 = 50
  s1 | % m. 43
  s1 | % m. 44
  \tempo \markup { \italic "lointain et cristallin" } 4 = 50
  s1 | % m. 45
  s1 | % m. 46
  \tempo \markup { \italic "en retenant peu à peu" } 4 = 46
  s1 | % m. 47
  s1 | % m. 48

  % --- Coda (mm. 49-56) ---
  \tempo \markup { \italic "En s'effaçant" } 4 = 44
  s1 | % m. 49
  s1 | % m. 50
  \time 3/4
  s2. | % m. 51
  \time 4/4
  s1 | % m. 52
  \tempo \markup { \italic "très calme, sans rigueur" } 4 = 42
  s1 | % m. 53
  s1 | % m. 54
  \tempo \markup { \italic "perdendosi" } 4 = 38
  s1 | % m. 55
  s1 \bar "|." | % m. 56
}

upperOne = \absolute {
  % --- Introduction (mm. 1-4) ---
  \voiceOne
  r2 <f' aes'>2( | % m. 1
  <ges' bes'>2 <f' aes'>2) | % m. 2
  \oneVoice
  r4 aes'4\( bes'8 des'' f''4~ | % m. 3
  \voiceOne
  f''4 ees''8 des'' bes'4 aes'8 bes'~ | % m. 4

  % --- Section A (mm. 5-16) ---
  bes'2\) r8 aes'8\( bes'8 des''8 | % m. 5
  ges''4. f''8 ees''4 des''8 ces''8 | % m. 6
  bes'4. aes'8 f'4 | % m. 7
  \oneVoice
  ees'2 des'2\) | % m. 8
  <des' f' aes'>4\( <ees' ges' bes'>8 <f' aes' des''>8 <aes' des'' f''>4. <ges' bes' ees''>8 | % m. 9
  <f' aes' des''>4 <ees' ges' bes'>8 <des' f' aes'>8 <ees' ges' bes'>2\) | % m. 10
  <f' aes' c''>4\( <ges' bes' des''>8 <aes' c'' ees''>8 <c'' ees'' aes''>4. <bes' des'' ges''>8 | % m. 11
  <aes' des'' f''>4 <ges' bes' ees''>8 <f' aes' des''>8 <ges' bes' ees''>2\) | % m. 12
  <f' bes' des'' f''>4\( <ees' aes' c'' ees''>4 <des' ges' bes' des''>4 <c' f' aes' c''>4 | % m. 13
  <bes ees' ges' bes'>4 <aes des' f' aes'>4 <ges bes des' ges'>2\) | % m. 14
  <ges' bes' des''>4( <f' aes' des''>4 <ges' bes' des''>4) | % m. 15
  <ges' bes' des''>2( <ges' des''>2) | % m. 16

  % --- Section B (mm. 17-28) ---
  <fis' cis''>2.\( e''4 | % m. 17
  fis''4. gis''8 fis''4 e''8 cis''8 | % m. 18
  b'2\) r8 cis''8\( e''8 fis''8 | % m. 19
  a''4. gis''8 fis''4 e''8 cis''8 | % m. 20
  e''4. d''8 cis''4 b'4 | % m. 21
  cis''4. b'8 a'2\) | % m. 22
  <a' cis'' e''>4\( <b' d'' fis''>8 <cis'' e'' a''>8 <e'' gis'' b''>4. <d'' fis'' a''>8 | % m. 23
  <cis'' e'' gis''>4 <b' dis'' fis''>8 <a' cis'' e''>8 <b' dis'' fis''>2\) | % m. 24
  <a' c'' e''>4\( <b' d'' g''>8 <c'' e'' a''>8 <e'' g'' b''>4. <d'' g'' a''>8 | % m. 25
  <c'' e'' a''>4 <b' d'' g''>8 <a' c'' e''>8 <g' c'' d''>2\) | % m. 26
  <a' b' d''>4\( <b' cis'' e''>4 <cis'' e'' fis''>4 <d'' fis'' a''>4 | % m. 27
  <e'' gis'' b''>4 <fis'' a'' cis'''>4 <gis'' b'' d'''>4 <a'' cis''' e'''>4\) | % m. 28

  % --- Section C: Climax & Whole-Tone Bridge (mm. 29-36) ---
  \ottava #1
  <e'' a'' cis'''>4\( <fis'' b'' d'''>8 <a'' cis''' e'''>8 <b'' e''' gis'''>4. <a'' cis''' fis'''>8 | % m. 29
  <a'' cis''' e'''>4 <fis'' a'' cis'''>8 <e'' gis'' b''>8 <fis'' a'' cis'''>2\) | % m. 30
  <d'' g'' b'' d'''>4\( <e'' a'' cis''' e'''>4 <fis'' b'' d''' fis'''>4. <e'' a'' cis''' e'''>8 <d'' fis'' b'' d'''>4\) | % m. 31
  \tuplet 6/4 { fis'''16\( e'''16 cis'''16 b''16 a''16 fis''16 }
    \ottava #0
    \tuplet 6/4 { e''16 cis''16 b'16 a'16 fis'16 e'16 }
    a'16 fis'16 e'16 cis'16 e'8 cis'8\) | % m. 32
  r2 <f' a' b'>4( <g' b' cis''>4) | % m. 33
  <f'' a'' b''>4\( <dis'' g'' a''>4 <cis'' f'' g''>4 <b' dis'' f''>4\) | % m. 34
  <ges' bes' e''>2\( <ges' bes' f''>2 | % m. 35
  \voiceOne
  f''4 ees''4 des''4\) | % m. 36

  % --- Section A': Transfigured Recapitulation (mm. 37-48) ---
  \oneVoice
  r4 aes'4\( bes'8 des''8 f''4~ | % m. 37
  f''4 ees''8 des''8 bes'4 aes'8 bes'8~ | % m. 38
  \voiceOne
  bes'2\) r8 aes'8\( bes'8 des''8 | % m. 39
  ges''4. f''8 ees''4 des''8 ces''8 | % m. 40
  \oneVoice
  <ees' ges' bes'>4 <des' f' aes'>8 <ees' ges' bes'>8 <ges' bes' ees''>4. <f' aes' des''>8 | % m. 41
  <ees' ges' bes'>4 <des' f' aes'>8 <c' ees' ges'>8 <des' f' bes'>2\) | % m. 42
  <f' aes' c'' f''>4\( <ees' ges' bes' ees''>4 <des' f' aes' des''>4 <c' ees' ges' c''>4 | % m. 43
  <bes des' f' bes'>4 <aes c' ees' aes'>4 <ges bes des' ges'>2\) | % m. 44
  \ottava #1
  r4 aes''4\( bes''8 des'''8 f'''4~ | % m. 45
  f'''4 ees'''8 des'''8 bes''4 aes''8 bes''8~ | % m. 46
  bes''4 aes''4 \ottava #0 f''4 ees''4 | % m. 47
  des''2 bes'4 aes'4\) | % m. 48

  % --- Coda (mm. 49-56) ---
  r4 aes'4\( bes'8 des''8 f''4~ | % m. 49
  f''4 ees''8 des''8 bes'2\) | % m. 50
  \ottava #1
  r4 aes''4\( bes''8 des'''8 | % m. 51
  f'''4. ees'''8 des'''2\)\laissezVibrer | % m. 52
  \ottava #0
  <des' f' aes' ees''>2\arpeggio\( <ees' ges' bes' des''>2\arpeggio | % m. 53
  <des' f' aes' ees''>1\arpeggio\) | % m. 54
  r4 <aes' ees''>4( <des'' aes''>4 <f'' des'''>4) | % m. 55
  <f' aes' des'' ees''>1\arpeggio\laissezVibrer^\fermata | % m. 56
}

upperTwo = \absolute {
  % --- Introduction (mm. 1-4) ---
  s1 | % m. 1
  s1 | % m. 2
  s1 | % m. 3
  s1 | % m. 4

  % --- Section A (mm. 5-16) ---
  <des' f'>2 s2 | % m. 5
  <ges' bes'>2 <ees' ges'>2 | % m. 6
  <des' ges'>4 <c' f'>4 <bes ees'>4 | % m. 7
  s1 | % m. 8
  s1 | % m. 9
  s1 | % m. 10
  s1 | % m. 11
  s1 | % m. 12
  s1 | % m. 13
  s1 | % m. 14
  s2. | % m. 15
  s1 | % m. 16

  % --- Section B (mm. 17-28) ---
  s1 | % m. 17
  s1 | % m. 18
  s1 | % m. 19
  s1 | % m. 20
  s1 | % m. 21
  s1 | % m. 22
  s1 | % m. 23
  s1 | % m. 24
  s1 | % m. 25
  s1 | % m. 26
  s1 | % m. 27
  s1 | % m. 28

  % --- Section C (mm. 29-36) ---
  s1 | % m. 29
  s1 | % m. 30
  s1*5/4 | % m. 31
  s1 | % m. 32
  s1 | % m. 33
  s1 | % m. 34
  s1 | % m. 35
  <ges' bes'>2. | % m. 36

  % --- Section A' (mm. 37-48) ---
  s1 | % m. 37
  s1 | % m. 38
  <des' f'>2 s2 | % m. 39
  <ges' bes'>2 <ees' ges'>2 | % m. 40
  s1 | % m. 41
  s1 | % m. 42
  s1 | % m. 43
  s1 | % m. 44
  s1 | % m. 45
  s1 | % m. 46
  s1 | % m. 47
  s1 | % m. 48

  % --- Coda (mm. 49-56) ---
  s1 | % m. 49
  s1 | % m. 50
  s2. | % m. 51
  s1 | % m. 52
  s1 | % m. 53
  s1 | % m. 54
  s1 | % m. 55
  s1 | % m. 56
}

lowerOne = \absolute {
  % --- Introduction (mm. 1-4) ---
  \voiceOne
  r4 \tuplet 3/2 { ees8( f8 aes8 } \change Staff = "upper" \voiceTwo des'4 ees'4) \change Staff = "lower" \voiceOne | % m. 1
  r4 \tuplet 3/2 { ees8( ges8 bes8 } \change Staff = "upper" \voiceTwo des'4 ees'4) \change Staff = "lower" \voiceOne | % m. 2
  r4 \tuplet 3/2 { ees8( f8 aes8 } des'4 ees'4) | % m. 3
  r4 \tuplet 3/2 { aes8( bes8 des'8 } \change Staff = "upper" \voiceTwo f'4 ees'4) \change Staff = "lower" \voiceOne | % m. 4

  % --- Section A (mm. 5-16) ---
  r4 \tuplet 3/2 { c8( des8 f8 } aes2) | % m. 5
  r8 bes,8( des8 ges8) r8 ees8( ges8 ces'8) | % m. 6
  r4 ees4( ges4) | % m. 7
  r8 aes,8( ees8 f8 g8 aes8 bes8 c'8) | % m. 8
  \tuplet 3/2 { r8 aes,8( ees8 } \tuplet 3/2 { f8 aes8 des'8) }
    \tuplet 3/2 { r8 aes,8( ees8 } \tuplet 3/2 { f8 aes8 c'8) } | % m. 9
  \tuplet 3/2 { r8 f,8( c8 } \tuplet 3/2 { des8 f8 bes8) }
    \tuplet 3/2 { r8 ees,8( bes,8 } \tuplet 3/2 { des8 ges8 bes8) } | % m. 10
  \tuplet 3/2 { r8 des,8( aes,8 } \tuplet 3/2 { bes,8 des8 ges8) }
    \tuplet 3/2 { r8 c,8( g,8 } \tuplet 3/2 { aes,8 c8 f8) } | % m. 11
  \tuplet 3/2 { r8 bes,,8( f,8 } \tuplet 3/2 { ges,8 bes,8 ees8) }
    \tuplet 3/2 { r8 ees,8( bes,8 } \tuplet 3/2 { c8 f8 ges8) } | % m. 12
  r4 bes,4( aes,4 ges,4) | % m. 13
  r4 c4( bes,2) | % m. 14
  r4 des4( ees4) | % m. 15
  \oneVoice
  <ees, bes,>2 r2 | % m. 16

  % --- Section B (mm. 17-28) ---
  \voiceOne
  r16 a,16( e16 fis16 a16 cis'16 a16 fis16 e16 a,16 e16 fis16 a16 cis'16 a16 fis16) | % m. 17
  r16 a,16( e16 fis16 a16 cis'16 e'16 cis'16 a16 fis16 e16 a,16 d16 e16 fis16 a16) | % m. 18
  r16 cis,16( fis,16 gis,16 a,16 cis16 e16 cis16 a,16 gis,16 fis,16 cis,16 fis,16 gis,16 a,16 cis16) | % m. 19
  r16 cis,16( a,16 b,16 cis16 e16 fis16 e16 cis16 b,16 a,16 cis,16 a,16 b,16 cis16 e16) | % m. 20
  r16 fis,16( a,16 b,16 cis16 d16 fis16 d16 cis16 b,16 a,16 fis,16 a,16 b,16 cis16 d16) | % m. 21
  r16 b,,16( e,16 fis,16 a,16 b,16 cis16 b,16 a,16 fis,16 e,16 b,,16 e,16 fis,16 a,16 b,16) | % m. 22
  r16 e,16( a,16 b,16 cis16 e16 gis16 e16 cis16 b,16 a,16 e,16 a,16 b,16 cis16 e16) | % m. 23
  r16 gis,16( b,16 cis16 dis16 e16 gis16 e16 dis16 cis16 b,16 gis,16 b,16 cis16 dis16 e16) | % m. 24
  r16 c,16( g,16 a,16 c16 e16 g16 e16 c16 a,16 g,16 c,16 g,16 a,16 c16 e16) | % m. 25
  r16 c,16( g,16 a,16 c16 d16 g16 d16 c16 a,16 g,16 c,16 g,16 a,16 c16 d16) | % m. 26
  r16 b,,16( e,16 fis,16 a,16 b,16 d16 b,16 a,16 fis,16 e,16 b,,16 e,16 fis,16 b,16 d16) | % m. 27
  r16 b,,16( e,16 gis,16 b,16 d16 e16 d16 b,16 gis,16 e,16 b,,16 e,16 gis,16 b,16 d16) | % m. 28

  % --- Section C: Climax & Whole-Tone Bridge (mm. 29-36) ---
  \tuplet 6/4 { r16 e,16( a,16 b,16 cis16 e16 } \tuplet 6/4 { gis16 b16 cis'16 b16 gis16 e16) }
    \tuplet 6/4 { r16 e,16( a,16 b,16 cis16 e16 } \tuplet 6/4 { gis16 b16 cis'16 b16 gis16 e16) } | % m. 29
  \tuplet 6/4 { r16 cis,16( fis,16 a,16 b,16 cis16 } \tuplet 6/4 { e16 fis16 a16 fis16 e16 cis16) }
    \tuplet 6/4 { r16 a,,16( d,16 e,16 fis,16 a,16 } \tuplet 6/4 { cis16 e16 fis16 e16 cis16 a,16) } | % m. 30
  \tuplet 6/4 { r16 d,16( g,16 a,16 b,16 d16 } \tuplet 6/4 { fis16 a16 b16 a16 fis16 d16) }
    \tuplet 6/4 { r16 d,16( g,16 a,16 b,16 d16) }
    \tuplet 6/4 { r16 b,,16( e,16 fis,16 a,16 b,16 } \tuplet 6/4 { d16 fis16 a16 fis16 d16 b,16) } | % m. 31
  \oneVoice
  <e,, b,, e,>1\arpeggio\laissezVibrer | % m. 32
  \voiceOne
  r4 \tuplet 3/2 { g8( a8 b8 } cis'4 dis'4) | % m. 33
  r4 \tuplet 3/2 { b,8( cis8 dis8 } f4 g4) | % m. 34
  r4 \tuplet 3/2 { ges,8( bes,8 c8 } e4 f4) | % m. 35
  r4 ges,4( bes,4) | % m. 36

  % --- Section A': Transfigured Recapitulation (mm. 37-48) ---
  r16 aes,,16( des,16 ees,16 f,16 aes,16 des16 aes,16 f,16 ees,16 des,16 aes,,16 des,16 ees,16 f,16 aes,16) | % m. 37
  r16 des,16( ges,16 aes,16 bes,16 c16 f16 c16 bes,16 aes,16 ges,16 des,16 ges,16 aes,16 bes,16 des16) | % m. 38
  r16 f,16( bes,16 c16 des16 f16 aes16 f16 des16 c16 bes,16 f,16 bes,16 c16 des16 f16) | % m. 39
  r16 bes,,16( ees,16 f,16 ges,16 bes,16 des16 bes,16) r16 ges,16( bes,16 des16 ees16 f16 ges16 ees16) | % m. 40
  r16 ges,16( bes,16 des16 ees16 ges16 bes16 ges16) r16 f,16( aes,16 c16 des16 f16 aes16 f16) | % m. 41
  r16 ees,16( ges,16 bes,16 des16 ees16 ges16 ees16) r16 des,16( f,16 aes,16 bes,16 des16 f16 des16) | % m. 42
  r4 <c, aes,>4 r4 <bes,, ges,>4 | % m. 43
  r4 ges,4( bes,4 des4) | % m. 44
  r4 <ees, bes,>4( <f, c>4 <aes, ees>4) | % m. 45
  r4 <aes, ees>4( <bes, f>4 <aes, ees>4) | % m. 46
  r4 <ges, des>4( <f, c>4 <ees, bes,>4) | % m. 47
  r4 <ees, bes,>4( <f, c>2) | % m. 48

  % --- Coda (mm. 49-56) ---
  \oneVoice
  <des,, aes,,>1\laissezVibrer | % m. 49
  \voiceOne
  r4 <ees g>4( <f aes>2) | % m. 50
  \oneVoice
  <des, aes,>2.\laissezVibrer | % m. 51
  R1 | % m. 52
  <des,, aes,,>1 | % m. 53
  <des, aes,>2( <des,, aes,,>2\laissezVibrer) | % m. 54
  <des,, aes,,>1\laissezVibrer | % m. 55
  <des,, aes,, des,>1\arpeggio\laissezVibrer_\fermata | % m. 56
}

lowerTwo = \absolute {
  % --- Introduction (mm. 1-4) ---
  <des, aes,>1\laissezVibrer | % m. 1
  <des, aes,>1 | % m. 2
  <des, aes,>1 | % m. 3
  <ges, des>1 | % m. 4

  % --- Section A (mm. 5-16) ---
  <bes,, f,>1 | % m. 5
  ees,2 aes,2 | % m. 6
  aes,2. | % m. 7
  <des, aes,>1 | % m. 8
  des,2 c,2 | % m. 9
  bes,,2 aes,,2 | % m. 10
  ges,,2 f,,2 | % m. 11
  ees,,2 aes,,2 | % m. 12
  <ges,, des,>1 | % m. 13
  f,2 ees,2 | % m. 14
  <ees, bes,>2. | % m. 15
  s1 | % m. 16

  % --- Section B (mm. 17-28) ---
  d,1 | % m. 17
  d,1 | % m. 18
  fis,,1 | % m. 19
  fis,,1 | % m. 20
  b,,1 | % m. 21
  e,,1 | % m. 22
  a,,1 | % m. 23
  cis,1 | % m. 24
  f,,1 | % m. 25
  f,,1 | % m. 26
  e,,1 | % m. 27
  e,,1 | % m. 28

  % --- Section C (mm. 29-36) ---
  <a,, e, a,>2\arpeggio <a,, e, a,>2\arpeggio | % m. 29
  <fis,, cis,>2 <d,, a,,>2 | % m. 30
  <g,, d,>2. <e,, b,,>2 | % m. 31
  s1 | % m. 32
  <a,, a,>1 | % m. 33
  <g,, g,>1 | % m. 34
  <aes,, ees,>1 | % m. 35
  <aes,, ees,>2. | % m. 36

  % --- Section A' (mm. 37-48) ---
  des,,1 | % m. 37
  ges,,1 | % m. 38
  bes,,1 | % m. 39
  ees,,2 ces,2 | % m. 40
  ces,2 bes,,2 | % m. 41
  aes,,2 ges,,2 | % m. 42
  f,,2 ees,,2 | % m. 43
  <aes,, ees,>1 | % m. 44
  <des,, aes,,>1 | % m. 45
  <ges,, des,>1 | % m. 46
  <aes,, ees,>1 | % m. 47
  <des,, aes,,>1 | % m. 48

  % --- Coda (mm. 49-56) ---
  s1 | % m. 49
  <des, aes,>1 | % m. 50
  s2. | % m. 51
  s1 | % m. 52
  s1 | % m. 53
  s1 | % m. 54
  s1 | % m. 55
  s1 | % m. 56
}

dynamics = {
  % --- Introduction (mm. 1-4) ---
  s1\pp | % m. 1
  s2\< s2\> | % m. 2
  s4\! s4-\markup { \italic "doux et expressif" } s2\p | % m. 3
  s2 s2\> | % m. 4

  % --- Section A (mm. 5-16) ---
  s2\pp s2\< | % m. 5
  s2\p s2\> | % m. 6
  s2.\pp | % m. 7
  s2\< s4\> s4\! | % m. 8
  s4\mp s4-\markup { \italic "en dehors" } s2 | % m. 9
  s2 s2\> | % m. 10
  s2\mp s2\< | % m. 11
  s2\mf s2\> | % m. 12
  s2\p s2\> | % m. 13
  s1\pp | % m. 14
  s2.\pp | % m. 15
  s2\> s2\ppp | % m. 16

  % --- Section B (mm. 17-28) ---
  s1\p | % m. 17
  s2\< s2\> | % m. 18
  s2\p s2\< | % m. 19
  s2\mp s2\> | % m. 20
  s2\p s2\< | % m. 21
  s2\mp s2\> | % m. 22
  s2\mp s2\< | % m. 23
  s2\mf s2\> | % m. 24
  s1\p | % m. 25
  s2\< s2\> | % m. 26
  s4\mp s2.\< | % m. 27
  s1\< | % m. 28

  % --- Section C (mm. 29-36) ---
  s4\mf s4-\markup { \italic "sonore et ample" } s2 | % m. 29
  s2 s2\< | % m. 30
  s2\< s4.\f s8\> s4 | % m. 31
  s2\mf s2\> | % m. 32
  s4\p s4-\markup { \italic "comme un brouillard" } s2 | % m. 33
  s2 s2\> | % m. 34
  s1\pp | % m. 35
  s4 s2\> | % m. 36

  % --- Section A' (mm. 37-48) ---
  s4\pp s4-\markup { \italic "très doux et enveloppé" } s2 | % m. 37
  s2\< s2\> | % m. 38
  s2\pp s2\< | % m. 39
  s2\p s2\< | % m. 40
  s2\mp s2\> | % m. 41
  s2\p s2\> | % m. 42
  s2\pp s2\> | % m. 43
  s1\pp | % m. 44
  s4\pp s4-\markup { \italic "comme une poussière de lumière" } s2 | % m. 45
  s2\< s2\> | % m. 46
  s2\pp s2\> | % m. 47
  s1\ppp | % m. 48

  % --- Coda (mm. 49-56) ---
  s1\pp | % m. 49
  s2 s2\> | % m. 50
  s4\ppp s2-\markup { \italic "comme un écho" } | % m. 51
  s1 | % m. 52
  s2\pp s2\> | % m. 53
  s1\ppp | % m. 54
  s1 | % m. 55
  s1\ppp | % m. 56
}

pedal = {
  % --- Introduction (mm. 1-4) ---
  s1\unaCorda\sustainOn | % m. 1
  s1\sustainOff\sustainOn | % m. 2
  s1\sustainOff\sustainOn | % m. 3
  s1\sustainOff\sustainOn | % m. 4

  % --- Section A (mm. 5-16) ---
  s1\sustainOff\sustainOn | % m. 5
  s2\sustainOff\sustainOn s2\sustainOff\sustainOn | % m. 6
  s2.\sustainOff\sustainOn | % m. 7
  s1\sustainOff\sustainOn | % m. 8
  s2\treCorde\sustainOff\sustainOn s2\sustainOff\sustainOn | % m. 9
  s2\sustainOff\sustainOn s2\sustainOff\sustainOn | % m. 10
  s2\sustainOff\sustainOn s2\sustainOff\sustainOn | % m. 11
  s2\sustainOff\sustainOn s2\sustainOff\sustainOn | % m. 12
  s1\sustainOff\sustainOn | % m. 13
  s2\sustainOff\sustainOn s2\sustainOff\sustainOn | % m. 14
  s2.\sustainOff\sustainOn | % m. 15
  s2\sustainOff\sustainOn s2\sustainOff | % m. 16

  % --- Section B (mm. 17-28) ---
  s1\sustainOn | % m. 17
  s1\sustainOff\sustainOn | % m. 18
  s1\sustainOff\sustainOn | % m. 19
  s1\sustainOff\sustainOn | % m. 20
  s1\sustainOff\sustainOn | % m. 21
  s1\sustainOff\sustainOn | % m. 22
  s1\sustainOff\sustainOn | % m. 23
  s1\sustainOff\sustainOn | % m. 24
  s1\sustainOff\sustainOn | % m. 25
  s1\sustainOff\sustainOn | % m. 26
  s1\sustainOff\sustainOn | % m. 27
  s1\sustainOff\sustainOn | % m. 28

  % --- Section C (mm. 29-36) ---
  s1\sustainOff\sustainOn | % m. 29
  s2\sustainOff\sustainOn s2\sustainOff\sustainOn | % m. 30
  s2.\sustainOff\sustainOn s2\sustainOff\sustainOn | % m. 31
  s1\sustainOff\sustainOn | % m. 32
  s1\sustainOff\sustainOn | % m. 33
  s1\sustainOff\sustainOn | % m. 34
  s1\unaCorda\sustainOff\sustainOn | % m. 35
  s2.\sustainOff\sustainOn | % m. 36

  % --- Section A' (mm. 37-48) ---
  s1\sustainOff\sustainOn | % m. 37
  s1\sustainOff\sustainOn | % m. 38
  s1\sustainOff\sustainOn | % m. 39
  s2\sustainOff\sustainOn s2\sustainOff\sustainOn | % m. 40
  s2\sustainOff\sustainOn s2\sustainOff\sustainOn | % m. 41
  s2\sustainOff\sustainOn s2\sustainOff\sustainOn | % m. 42
  s2\sustainOff\sustainOn s2\sustainOff\sustainOn | % m. 43
  s1\sustainOff\sustainOn | % m. 44
  s1\sustainOff\sustainOn | % m. 45
  s1\sustainOff\sustainOn | % m. 46
  s1\sustainOff\sustainOn | % m. 47
  s1\sustainOff\sustainOn | % m. 48

  % --- Coda (mm. 49-56) ---
  s1\sustainOff\sustainOn | % m. 49
  s1\sustainOff\sustainOn | % m. 50
  s2.\sustainOff\sustainOn | % m. 51
  s1 | % m. 52
  s2\sustainOff\sustainOn s2\sustainOff\sustainOn | % m. 53
  s1\sustainOff\sustainOn | % m. 54
  s1\sustainOff\sustainOn | % m. 55
  s2.\sustainOff\sustainOn s4\sustainOff | % m. 56
}

% --- Engraved Score ---
\score {
  \new PianoStaff \with {
    connectArpeggios = ##t
  } <<
    \new Staff = "upper" <<
      \global
      \new Voice = "rhOne" { \accidentalStyle piano \upperOne }
      \new Voice = "rhTwo" { \voiceTwo \upperTwo }
    >>
    \new Dynamics = "dynamics" \dynamics
    \new Staff = "lower" <<
      \global
      \clef bass
      \new Voice = "lhOne" { \lowerOne }
      \new Voice = "lhTwo" { \voiceTwo \lowerTwo }
    >>
    \new Dynamics = "pedal" \with {
      pedalSustainStyle = #'mixed
    } \pedal
  >>
  \layout {
    \context {
      \Score
      \override SpacingSpanner.base-shortest-duration = #(ly:make-moment 1/16)
    }
    \context {
      \PianoStaff
      \override StaffGrouper.staff-staff-spacing.basic-distance = #11
      \override StaffGrouper.staff-staff-spacing.minimum-distance = #8
    }
    \context {
      \Dynamics
      \override VerticalAxisGroup.nonstaff-relatedstaff-spacing.padding = #1.5
      \override VerticalAxisGroup.nonstaff-nonstaff-spacing.padding = #1
    }
  }
}

% Iconic Debussy parenthetical title placed flush-right after the double barline
\markup {
  \fill-line {
    \null
    \italic \fontsize #1 "(... L'étang dans la brume)"
  }
}

% --- MIDI Playback Score (merges dynamics and pedal directly into staves) ---
\score {
  \new PianoStaff <<
    \new Staff = "upper" \with {
      midiInstrument = "acoustic grand"
    } <<
      \global
      \new Voice = "rhOne" << \upperOne \dynamics >>
      \new Voice = "rhTwo" << \upperTwo \dynamics >>
      \pedal
    >>
    \new Staff = "lower" \with {
      midiInstrument = "acoustic grand"
    } <<
      \global
      \new Voice = "lhOne" << \lowerOne \dynamics >>
      \new Voice = "lhTwo" << \lowerTwo \dynamics >>
      \pedal
    >>
  >>
  \midi { }
}
