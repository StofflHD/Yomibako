/** Zeilenweise übersetzen, damit Absätze und Listen erhalten bleiben. */
export async function byLine(text, translate) {
  const lines = text.split('\n').map((line) => line.match(/^(\s*(?:[-*•]\s+)?)(.*)$/).slice(1));
  const wanted = lines.filter(([, rest]) => /[a-z]/i.test(rest)).map(([, rest]) => rest);
  const translated = wanted.length ? await translate(wanted) : [];
  let next = 0;
  return lines.map(([start, rest]) => start + (/[a-z]/i.test(rest) ? translated[next++].trim() : rest)).join('\n');
}
