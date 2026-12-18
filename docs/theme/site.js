// The site's script: search over search.json (/ or Cmd+K), a copy button on
// code blocks and the brand's turn. Every page reads in full without it.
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
})();
