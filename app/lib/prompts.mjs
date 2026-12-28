export function buildPrompt(group, theme, lang, ratio = group.ratios?.[0].value, seconds = group.duration) {
  if (theme.prompt) return [group.intro[lang], theme.prompt[lang]].join("\n\n");
  if (!group.ratios.some(option => option.value === ratio) || !Number.isSafeInteger(seconds) || seconds < 1) return '';

  const intro = group.intro[lang].replace('{seconds}', seconds).replace('{ratio}', ratio);
  const scene = seconds < 15 ? theme.short : theme.scene;
  const audio = seconds < 8 ? group.sound : seconds < 15 ? group.shortSpeech : group.speech;
  const sections = [group.character, group.product, scene, audio, group.continuity];
  return [intro, ...sections.map(section => section[lang])].join('\n\n');
}
