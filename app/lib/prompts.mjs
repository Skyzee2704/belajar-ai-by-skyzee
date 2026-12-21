export function buildPrompt(group, theme, lang, ratio, seconds) {
  const frame = group.ratios.find(option => option.value === ratio);
  if (!frame || !Number.isSafeInteger(seconds) || seconds < 1) return '';

  const framing = theme.framing?.[ratio] ?? frame.cue;
  const intro = group.intro[lang].replace('{seconds}', seconds);
  const action = seconds < 15 ? theme.short[lang] : theme.shots.map(shot => shot[lang]).join(' ');
  const audio = theme.voice && seconds >= 8
    ? group.speech[lang] + ' ' + theme.voice[lang]
    : group.sound[lang];

  return [
    intro + ' ' + framing[lang],
    theme.setting[lang] + ' ' + action,
    audio,
    group.continuity[lang],
  ].join('\n\n');
}
