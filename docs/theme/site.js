// The site's script: search over search.json (/ or Cmd+K), a copy button on
// code blocks, the brand's turn, pictures' clips and the home page flower's
// rustle. Every page reads in full without it.
(() => {
  const root = document.documentElement.dataset.root || "";
  const button = document.querySelector("[data-search]");
  let dialog, input, list, entries, results = [], active = 0;

  const escape = (text) =>
    text.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);

  function score(entry, terms) {
    const heading = entry.heading.toLowerCase();
    const page = entry.page.toLowerCase();
    const text = entry.text.toLowerCase();
    let total = 0;
    for (const term of terms) {
      if (heading.startsWith(term)) total += 20;
      else if (heading.includes(term)) total += 10;
      else if (page.includes(term)) total += 3;
      else if (text.includes(term)) total += 1;
      else return 0;
    }
    return total;
  }

  function snippet(text, term) {
    const at = Math.max(0, text.toLowerCase().indexOf(term) - 40);
    return (at ? "…" : "") + text.slice(at, at + 160);
  }

  function render() {
    const terms = input.value.toLowerCase().split(/\s+/).filter(Boolean);
    results = terms.length && entries
      ? entries
          .map((entry) => [score(entry, terms), entry])
          .filter(([s]) => s)
          .sort((a, b) => b[0] - a[0])
          .slice(0, 20)
          .map(([, entry]) => entry)
      : [];
    active = 0;
    list.innerHTML = results.length
      ? results
          .map(
            (r, i) =>
              `<li><a id="search-${i}" role="option" href="${root}${escape(r.url)}"` +
              ` aria-selected="${i === 0}"><strong>${escape(r.heading)}</strong>` +
              `<span>${escape(r.page)} · ${escape(snippet(r.text, terms[0]))}</span></a></li>`,
          )
          .join("")
      : terms.length
        ? `<li class="search-empty">${entries ? "No results" : "Loading…"}</li>`
        : "";
    input.setAttribute("aria-activedescendant", results.length ? "search-0" : "");
  }

  function move(step) {
    if (!results.length) return;
    list.querySelector(`#search-${active}`).setAttribute("aria-selected", "false");
    active = (active + step + results.length) % results.length;
    const option = list.querySelector(`#search-${active}`);
    option.setAttribute("aria-selected", "true");
    option.scrollIntoView({ block: "nearest" });
    input.setAttribute("aria-activedescendant", option.id);
  }

  function open() {
    if (!dialog) {
      dialog = document.createElement("dialog");
      dialog.className = "search-dialog";
      dialog.setAttribute("aria-label", "Search the documentation");
      dialog.innerHTML =
        '<label class="search-field">' + (button?.querySelector("svg").outerHTML ?? "") +
        '<input type="text" placeholder="Search the documentation…" aria-label="Search"' +
        ' role="combobox" aria-controls="search-results" aria-expanded="true" autocomplete="off"></label>' +
        '<ul class="search-results" id="search-results" role="listbox"></ul>';
      document.body.append(dialog);
      input = dialog.querySelector("input");
      list = dialog.querySelector("ul");
      input.addEventListener("input", render);
      input.addEventListener("keydown", (event) => {
        if (event.key === "ArrowDown" || event.key === "ArrowUp") {
          event.preventDefault();
          move(event.key === "ArrowDown" ? 1 : -1);
        } else if (event.key === "Enter" && results[active]) {
          location.href = list.querySelector(`#search-${active}`).href;
          dialog.close();
        }
      });
      dialog.addEventListener("click", (event) => event.target === dialog && dialog.close());
      fetch(`${root}search.json`)
        .then((response) => response.json())
        .then((data) => {
          entries = data;
          render();
        });
    }
    dialog.showModal();
    input.select();
  }

  button?.addEventListener("click", open);

  // The brand's mark turns one beat when clicked, as Leika's own does. The
  // beat carries on across the page the click opens: that page's head picks
  // it up before the page first draws.
  const html = document.documentElement;
  for (const brand of document.querySelectorAll(".brand")) {
    brand.addEventListener("click", () => {
      try {
        sessionStorage.setItem("leika-turn", Date.now());
      } catch {}
      html.style.removeProperty("--turn-from");
      html.classList.remove("turning");
      void html.offsetWidth; // Restyle, so a turn underway starts over.
      html.classList.add("turning");
    });
  }
  html.addEventListener("animationend", (event) => {
    if (event.animationName.startsWith("mark-")) html.classList.remove("turning");
  });
  document.addEventListener("keydown", (event) => {
    const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(event.target.tagName) || event.target.isContentEditable;
    if ((event.key === "k" && (event.metaKey || event.ctrlKey)) || (event.key === "/" && !typing)) {
      event.preventDefault();
      open();
    }
  });

  for (const block of document.querySelectorAll(".code")) {
    const copy = document.createElement("button");
    copy.type = "button";
    copy.className = "copy-button";
    copy.textContent = "Copy";
    copy.addEventListener("click", () => {
      navigator.clipboard.writeText(block.querySelector("code").innerText).then(() => {
        copy.textContent = "Copied";
        setTimeout(() => (copy.textContent = "Copy"), 1500);
      });
    });
    block.append(copy);
  }

  // A picture's clip loops over it from the start and shows once a frame
  // has played. A change of theme starts the other theme's clip; reduced
  // motion keeps the picture.
  const dark = matchMedia("(prefers-color-scheme: dark)");
  const reduce = matchMedia("(prefers-reduced-motion: reduce)");
  for (const clip of document.querySelectorAll(".clip")) {
    const video = clip.querySelector("video");
    const show = () => video.paused || clip.classList.add("playing");
    const start = () => {
      clip.classList.remove("playing");
      if (reduce.matches) {
        video.pause();
        return;
      }
      const src = video.dataset[dark.matches ? "dark" : "light"];
      if (video.getAttribute("src") !== src) video.src = src;
      video.currentTime = 0;
      video
        .play()
        .then(() => video.requestVideoFrameCallback?.(show) ?? show())
        .catch(() => {});
    };
    start();
    dark.addEventListener("change", start);
    reduce.addEventListener("change", start);
  }

  // The home page's flower rustles where the cursor brushes it: a sweep over
  // a petal pushes it along, the nearer the harder, and it springs back to
  // rest with a rhythm of its own. A mouse only, and not with reduced motion.
  const flower = document.querySelector(".hero-glow svg");
  if (flower) {
    const CENTER = [180.955, 178.5]; // The bloom's center, in the logo's units.
    // A petal feels a sweep most at its own spot, FEEL from the center, out
    // past the core where every petal overlaps, and to about ALONG and ACROSS
    // from that spot, all in units.
    const FEEL = 110, ALONG = 50, ACROSS = 35;
    const PUSH = 1.6; // Units a second of push per unit swept over a petal's spot.
    const FASTEST = 150; // Units a second, so a scribble cannot fling a petal away.
    const DAMPING = 0.3;
    const petals = [...flower.querySelectorAll("use")].map((use, i) => {
      const angle = (i * Math.PI) / 3; // Clockwise from the top petal.
      const ux = Math.sin(angle), uy = -Math.cos(angle);
      return {
        use, ux, uy,
        x: CENTER[0] + FEEL * ux, y: CENTER[1] + FEEL * uy, // Its spot.
        rate: 2 * Math.PI * [0.9, 1.15, 1, 1.25, 0.95, 1.1][i], // Its frequency, radians a second.
        dx: 0, dy: 0, vx: 0, vy: 0, // Its offset in units, and its velocity.
      };
    });
    let last = null, frame = 0, then = 0;
    const sway = (now) => {
      // A frame's time can precede the move that started the sway.
      const dt = Math.max(0, Math.min((now - then) / 1000, 1 / 30));
      then = now;
      let moving = false;
      for (const p of petals) {
        const stiff = p.rate * p.rate, damp = 2 * DAMPING * p.rate;
        p.vx -= (stiff * p.dx + damp * p.vx) * dt;
        p.vy -= (stiff * p.dy + damp * p.vy) * dt;
        p.dx += p.vx * dt;
        p.dy += p.vy * dt;
        if (Math.hypot(p.dx, p.dy) < 0.05 && Math.hypot(p.vx, p.vy) < 0.5) p.dx = p.dy = p.vx = p.vy = 0;
        else moving = true;
        p.use.style.translate = p.dx || p.dy ? `${p.dx.toFixed(2)}px ${p.dy.toFixed(2)}px` : "";
      }
      frame = moving ? requestAnimationFrame(sway) : 0;
    };
    document.querySelector(".hero").addEventListener("pointermove", (event) => {
      if (event.pointerType !== "mouse" || reduce.matches) return;
      const box = flower.getBoundingClientRect();
      const scale = flower.viewBox.baseVal.width / box.width;
      const x = flower.viewBox.baseVal.x + (event.clientX - box.left) * scale;
      const y = flower.viewBox.baseVal.y + (event.clientY - box.top) * scale;
      if (last && event.timeStamp - last.time < 100) {
        const sx = x - last.x, sy = y - last.y;
        for (const p of petals) {
          // The cursor's place along the petal and across it, from its spot.
          const along = (x - p.x) * p.ux + (y - p.y) * p.uy;
          const across = (x - p.x) * p.uy - (y - p.y) * p.ux;
          const near = Math.exp(-((along / ALONG) ** 2 + (across / ACROSS) ** 2) / 2);
          p.vx += PUSH * near * sx;
          p.vy += PUSH * near * sy;
          const speed = Math.hypot(p.vx, p.vy);
          if (speed > FASTEST) {
            p.vx *= FASTEST / speed;
            p.vy *= FASTEST / speed;
          }
        }
        if (!frame) {
          then = performance.now();
          frame = requestAnimationFrame(sway);
        }
      }
      last = { x, y, time: event.timeStamp };
    });
  }
})();
