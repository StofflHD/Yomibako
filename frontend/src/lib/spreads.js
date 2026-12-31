/**
 * Teilt die Seiten eines Buchs in Ansichten auf.
 *
 * Im Doppelseiten-Modus stehen das Cover und Querformat-Seiten allein,
 * alle anderen Seiten werden paarweise gezeigt. Seiten in solo stehen
 * ebenfalls allein, wodurch sich die folgenden Paare verschieben.
 */
export function buildSpreads(dimensions, mode, solo = []) {
  if (mode !== 'double') return dimensions.map((_, page) => [page]);
  const wide = (page) => dimensions[page][0] > dimensions[page][1];
  const spreads = [];
  for (let page = 0; page < dimensions.length; ) {
    const next = page + 1;
    const pair = page > 0 && next < dimensions.length && !wide(page) && !wide(next) && !solo.includes(page);
    spreads.push(pair ? [page, next] : [page]);
    page += pair ? 2 : 1;
  }
  return spreads;
}

/**
 * Erste Seite des Abschnitts, in dem page liegt. Abschnitte trennt das
 * Querformat, danach beginnt die Paarung neu. null, wenn es nichts zu paaren gibt.
 */
export function sectionStart(dimensions, page) {
  const tall = (p) => p < dimensions.length && dimensions[p][0] <= dimensions[p][1];
  if (page === 0 || !tall(page)) page += 1;
  if (!tall(page)) return null;
  while (page > 1 && tall(page - 1)) page -= 1;
  return page;
}

export function spreadOf(spreads, page) {
  const index = spreads.findIndex((spread) => spread.includes(page));
  return Math.max(index, 0);
}
