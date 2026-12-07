function tokens(text) {
  return Array.from(text.matchAll(/[\p{L}\p{N}][\p{L}\p{N}\p{M}]*/gu), ({ 0: word, index }) => ({
    word: word.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase(),
    start: index,
    end: index + word.length,
  }));
}

function queryPhrases(query) {
  return Array.from(query.matchAll(/"([^"]*)"|([^\s"]+)/g), (match) =>
    tokens(match[1] ?? match[2]).map(({ word }) => word)
  ).filter((phrase) => phrase.length);
}

export function highlightMatches(textLayer, overlay, query, side) {
  let text = "";
  const segments = [];
  for (const element of textLayer.querySelectorAll("span, br")) {
    if (element.tagName === "BR") {
      text += "\n";
    } else if (element.firstChild?.nodeType === Node.TEXT_NODE) {
      const node = element.firstChild;
      const start = text.length;
      text += node.length ? node.data : "";
      segments.push({ node, start, end: text.length });
    }
  }

  const words = tokens(text);
  const phrases = queryPhrases(query);
  const bounds = overlay.getBoundingClientRect();
  const range = document.createRange();
  const marks = document.createDocumentFragment();
  let segmentIndex = 0;
  for (const [index, word] of words.entries()) {
    while (segments[segmentIndex]?.end <= word.start) segmentIndex++;
    for (const phrase of phrases) {
      if (!phrase.every((token, offset) => token === words[index + offset]?.word)) continue;
      const end = words[index + phrase.length - 1].end;
      for (let i = segmentIndex; segments[i]?.start < end; i++) {
        const segment = segments[i];
        range.setStart(segment.node, Math.max(word.start - segment.start, 0));
        range.setEnd(segment.node, Math.min(end, segment.end) - segment.start);
        for (const rect of range.getClientRects()) {
          if (!rect.width || !rect.height) continue;
          const x = rect.left - bounds.left;
          const onLeft = x + rect.width / 2 < bounds.width / 2;
          if ((side === "left" && !onLeft) || (side === "right" && onLeft)) continue;
          const mark = document.createElement("div");
          mark.className = "pdf-match";
          mark.style.cssText = `left:${x}px;top:${rect.top - bounds.top}px;width:${rect.width}px;height:${rect.height}px`;
          marks.append(mark);
        }
      }
    }
  }
  overlay.replaceChildren(marks);
  return overlay.firstElementChild;
}
