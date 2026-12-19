import type { Mark } from "./mark";


const root = document.documentElement;
let mark: Mark | null = null;

function theme(): "light" | "dark" {
  const set = root.dataset.theme;
  if (set === "light" || set === "dark") return set;
  return matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}


function chrome(t: "light" | "dark") {
  let m = document.head.querySelector<HTMLMetaElement>("meta[data-wisp-chrome]");
  if (!m) {
    m = document.createElement("meta");
    m.name = "theme-color";
    m.dataset.wispChrome = "";
    document.head.prepend(m);
  }
  m.content = t === "dark" ? "#15110E" : "#F2ECE0";
}

const toggle = document.querySelector<HTMLButtonElement>("#theme-toggle");
if (toggle) {
  const paint = () => {
    const now = theme();
    toggle.setAttribute("aria-label", now === "dark" ? "Switch to light theme" : "Switch to dark theme");
    toggle.querySelector<SVGElement>(".theme-sun")?.toggleAttribute("hidden", now !== "dark");
    toggle.querySelector<SVGElement>(".theme-moon")?.toggleAttribute("hidden", now === "dark");
  };
  toggle.hidden = false;
  paint();
  toggle.addEventListener("click", () => {
    const next = theme() === "dark" ? "light" : "dark";
    root.dataset.theme = next;
    chrome(next);
    try { localStorage.setItem("wisp-theme", next); } catch {  }
    paint();
    mark?.recolor();
  });
}
matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => mark?.recolor());

const copy = document.querySelector<HTMLButtonElement>("#copy-install");
const code = document.querySelector<HTMLElement>("#install-code");
const status = document.querySelector<HTMLElement>("#copy-status");
if (copy && code && status) {
  copy.disabled = false;
  copy.addEventListener("click", async () => {
    try {
      if (!navigator.clipboard) throw new Error("no clipboard");
      await navigator.clipboard.writeText(code.textContent ?? "");
      status.textContent = "Command copied. Review the bootstrap source before running it.";
    } catch {
      const range = document.createRange();
      range.selectNodeContents(code);
      getSelection()?.removeAllRanges();
      getSelection()?.addRange(range);
      status.textContent = "Clipboard unavailable. Select and copy the highlighted command.";
    }
  });
}


const host = document.querySelector<HTMLElement>("#hero-mark");
const reduced = matchMedia("(prefers-reduced-motion: reduce)");
const nav = navigator as Navigator & { connection?: { saveData?: boolean }; deviceMemory?: number };
const lowPower = nav.connection?.saveData === true
  || (nav.hardwareConcurrency ?? 8) <= 2
  || (nav.deviceMemory ?? 8) <= 2;


if (host && (lowPower || reduced.matches)) host.dataset.ready = "true";
if (host && !lowPower) {
  const still = () => { mark?.stop(); mark = null; host.dataset.mark = "still"; };
  let starting = false;
  const start = async () => {
    if (mark || starting || reduced.matches) { host.dataset.ready = "true"; return; }
    starting = true;
    try {
      const { mountMark } = await import("./mark");
      if (!reduced.matches) {
        mark = mountMark(host, { onLive: () => { host.dataset.mark = "live"; }, onLost: still });
      }
    } catch {
      still(); 
    } finally {
      starting = false;
      host.dataset.ready = "true";
    }
  };
  reduced.addEventListener("change", () => {
    if (reduced.matches) still(); else void start();
  });
  const later = () => ("requestIdleCallback" in window
    ? requestIdleCallback(() => void start(), { timeout: 1500 })
    : setTimeout(() => void start(), 200));
  if (document.readyState === "complete") later();
  else addEventListener("load", later, { once: true });
}


const bg = document.querySelector<HTMLElement>("#hero-bg");
if (bg && !lowPower) {
  let stopRibbon: (() => void) | null = null;
  const startRibbon = async () => {
    stopRibbon?.();
    stopRibbon = null;
    try {
      const { mountRibbonField } = await import("./hero");
      stopRibbon = mountRibbonField(bg, { still: reduced.matches, onLost: () => { stopRibbon = null; } });
    } catch {
      bg.dataset.hero = "static";
    } finally {
      bg.dataset.ready = "true";
    }
  };
  reduced.addEventListener("change", () => void startRibbon());
  const laterRibbon = () => ("requestIdleCallback" in window
    ? requestIdleCallback(() => void startRibbon(), { timeout: 2000 })
    : setTimeout(() => void startRibbon(), 300));
  if (document.readyState === "complete") laterRibbon();
  else addEventListener("load", laterRibbon, { once: true });
} else if (bg) bg.dataset.ready = "true";
