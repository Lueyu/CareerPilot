const answerTags = new Set(
  'a b blockquote br caption code dd del details div dl dt em figcaption figure h1 h2 h3 h4 h5 h6 hr i kbd li mark ol p pre s samp small span strong sub summary sup table tbody td tfoot th thead tr u ul var'.split(
    ' ',
  ),
);
const discardTags = new Set(
  'audio embed iframe img input link math noscript object script select style svg template textarea video'.split(
    ' ',
  ),
);
const answerClasses = new Set(
  'answer-flow ans-context-missing ans-elevator ans-elevator-label ans-foot ans-rubric ans-script ans-script-label ans-terms ans-tldr ans-tldr-label an b-ana b-det b-fast b-fol b-term badge block company fu-a fu-a-missing fu-item fu-list fu-q note qa qa-h qa-no qa-t qu tag term-item terms-grid'.split(
    ' ',
  ),
);

export function sanitizeReviewAnswer(html: string): string {
  if (typeof document === 'undefined') {
    return html.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
  }
  const template = document.createElement('template');
  template.innerHTML = html;
  for (const element of Array.from(template.content.querySelectorAll('*'))) {
    const tag = element.localName;
    if (element.namespaceURI !== 'http://www.w3.org/1999/xhtml' || discardTags.has(tag)) {
      element.remove();
      continue;
    }
    if (!answerTags.has(tag)) {
      element.replaceWith(...Array.from(element.childNodes));
      continue;
    }
    for (const attribute of Array.from(element.attributes)) {
      const { name, value } = attribute;
      if (name === 'class') {
        const classes = value.split(/\s+/).filter((part) => answerClasses.has(part));
        if (classes.length) element.setAttribute('class', classes.join(' '));
        else element.removeAttribute(name);
      } else if (tag === 'a' && name === 'href' && /^https?:\/\//i.test(value.trim())) {
        element.setAttribute('target', '_blank');
        element.setAttribute('rel', 'noopener noreferrer');
      } else if (
        !(
          ((['td', 'th'].includes(tag) && ['colspan', 'rowspan'].includes(name)) ||
            (tag === 'ol' && name === 'start')) &&
          /^\d{1,3}$/.test(value)
        )
      ) {
        element.removeAttribute(name);
      }
    }
    if (tag === 'details') element.setAttribute('open', '');
  }
  return template.innerHTML;
}
