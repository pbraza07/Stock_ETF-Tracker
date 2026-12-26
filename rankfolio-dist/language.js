const rankfolioLanguageKey = 'rankfolio-language';
const rankfolioText = new WeakMap();
const rankfolioAttributes = new WeakMap();
const rankfolioLocalizedAttributes = ['title', 'aria-label', 'aria-description', 'aria-valuetext', 'placeholder', 'alt'];
const rankfolioSkip = 'script, style, template, textarea, [data-source-copy], [data-language]';
let rankfolioLocale = 'en-US';
try {
  if (localStorage.getItem(rankfolioLanguageKey) === 'pt-BR') rankfolioLocale = 'pt-BR';
} catch {}
document.documentElement.lang = rankfolioLocale;

function rankfolioFormatter(Formatter, options) {
  let locale, formatter;
  return {format(value) {
    if (locale !== rankfolioLocale) {
      locale = rankfolioLocale;
      formatter = new Formatter(locale, options);
    }
    return formatter.format(value);
  }};
}

function rankfolioLocalizedValue(value, previous) {
  const source = previous && previous.display === value ? previous.source : value;
  return {source, display: translateRankfolio(source, rankfolioLocale)};
}

function rankfolioTranslateNode(node) {
  if (node.nodeType === Node.TEXT_NODE) {
    const parent = node.parentElement;
    if (!parent || parent.closest(rankfolioSkip)) return;
    if (parent.tagName === 'OPTION' && !parent.hasAttribute('value')) {
      // Some original option labels double as filter IDs.
      parent.value = parent.text;
    }
    const result = rankfolioLocalizedValue(node.data, rankfolioText.get(node));
    rankfolioText.set(node, result);
    if (node.data !== result.display) node.data = result.display;
    return;
  }
  if (node.nodeType !== Node.ELEMENT_NODE || node.closest(rankfolioSkip)) return;
  for (const attribute of rankfolioLocalizedAttributes) rankfolioTranslateAttribute(node, attribute);
  for (const child of node.childNodes) rankfolioTranslateNode(child);
}

function rankfolioTranslateAttribute(element, attribute) {
  const value = element.getAttribute(attribute);
  if (value === null) return;
  let records = rankfolioAttributes.get(element);
  if (!records) rankfolioAttributes.set(element, records = new Map());
  const result = rankfolioLocalizedValue(value, records.get(attribute));
  records.set(attribute, result);
  if (value !== result.display) element.setAttribute(attribute, result.display);
}

function updateRankfolioLanguageButtons() {
  for (const button of document.querySelectorAll('[data-language]')) {
    button.setAttribute('aria-pressed', button.dataset.language === rankfolioLocale);
  }
}

async function storeRankfolioPushLanguage() {
  if (!window.caches) return;
  try {
    const cache = await caches.open(rankfolioLanguageCache);
    await cache.put(rankfolioLanguagePath, new Response(rankfolioLocale));
  } catch {}
}

function initializeRankfolioLanguage() {
  rankfolioTranslateNode(document.body);
  rankfolioTranslateNode(document.querySelector('title'));
  updateRankfolioLanguageButtons();
  storeRankfolioPushLanguage();

  const observer = new MutationObserver(records => {
    for (const record of records) {
      if (record.type === 'attributes') {
        if (!record.target.closest(rankfolioSkip)) rankfolioTranslateAttribute(record.target, record.attributeName);
      } else if (record.type === 'characterData') {
        rankfolioTranslateNode(record.target);
      } else {
        for (const node of record.addedNodes) rankfolioTranslateNode(node);
      }
    }
  });
  observer.observe(document.body, {
    subtree: true, childList: true, characterData: true, attributes: true,
    attributeFilter: rankfolioLocalizedAttributes,
  });

  document.addEventListener('click', event => {
    const language = event.target.closest('[data-language]')?.dataset.language;
    if (!language || language === rankfolioLocale) return;
    rankfolioLocale = language;
    try { localStorage.setItem(rankfolioLanguageKey, language); } catch {}
    document.documentElement.lang = language;
    rankfolioTranslateNode(document.body);
    rankfolioTranslateNode(document.querySelector('title'));
    updateRankfolioLanguageButtons();
    storeRankfolioPushLanguage();
    document.dispatchEvent(new Event('rankfolio-language-change'));
  });
}
