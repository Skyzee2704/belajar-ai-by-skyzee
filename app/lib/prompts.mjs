export function buildPrompt(group, theme, lang, ratio, seconds) {
  const frame = group.ratios.find(option => option.value === ratio);
  if (!frame || !Number.isSafeInteger(seconds) || seconds < 1) return '';

  const framing = theme.framing?.[ratio] ?? frame.cue;
  const intro = group.intro[lang].replace('{seconds}', seconds);
  const scenes = seconds >= 60 ? [group.longCue, theme.setting] : [theme.setting];
  if (seconds < 8) {
    scenes.push(theme.short);
  } else {
    scenes.push(...theme.shots.filter(shot => seconds >= shot.from));
  }

  const voice = seconds < 15 ? group.shortVoice : theme.voice;
  const audio = theme.voice && seconds >= 8
    ? group.speech[lang] + ' ' + voice[lang]
    : group.sound[lang];

  return [
    intro + ' ' + framing[lang],
    scenes.map(scene => scene[lang]).join(' '),
    audio,
    group.continuity[lang],
  ].join('\n\n');
}
