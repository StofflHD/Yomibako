/**
 * Teilt die Seiten eines Buchs in Ansichten auf.
 *
 * Im Doppelseiten-Modus stehen das Cover und Querformat-Seiten allein,
 * alle anderen Seiten werden paarweise gezeigt.
 */
export function buildSpreads(dimensions, mode) {
  if (mode !== 'double') return dimensions.map((_, page) => [page]);
  const wide = (page) => dimensions[page][0] > dimensions[page][1];
  const spreads = [];
  for (let page = 0; page < dimensions.length; ) {
    const next = page + 1;
    const pair = page > 0 && next < dimensions.length && !wide(page) && !wide(next);
    spreads.push(pair ? [page, next] : [page]);
    page += pair ? 2 : 1;
  }
  return spreads;
}

export function spreadOf(spreads, page) {
  const index = spreads.findIndex((spread) => spread.includes(page));
  return Math.max(index, 0);
}
