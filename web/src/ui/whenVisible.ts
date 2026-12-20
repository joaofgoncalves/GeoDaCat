const TRIES = 20; // frames

/** Does something with an element that is about to appear, once it is there. */
export function whenVisible(selector: string, act: (element: HTMLElement) => void, tries = TRIES) {
  requestAnimationFrame(() => {
    const all = [...document.querySelectorAll<HTMLElement>(selector)];
    const element = all.find((one) => one.offsetParent !== null);
    if (element) act(element);
    else if (tries > 0) whenVisible(selector, act, tries - 1);
  });
}
