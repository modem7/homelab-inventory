// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Alex Lane (modem7)
"use strict";
(() => {
  const views = JSON.parse(document.getElementById("data").textContent);
  let view = document.querySelector("[data-pane]:not([hidden])").dataset.pane;
  let zoom = 1;
  const $ = (id) => document.getElementById(id);
  const all = (q) => Array.from(document.querySelectorAll(q));

  function highlight(entry) {
    document.body.classList.toggle("picked", Boolean(entry));
    all(".box, .edge").forEach((el) => {
      const id = el.dataset.id;
      el.classList.toggle("on", Boolean(entry) && (entry.boxes.includes(id) || entry.edges.includes(id)));
    });
  }

  // The Summary tab marks the chosen card, and moves a dot along its lines.
  function choose(id) {
    all(".s-card").forEach((card) => card.setAttribute("aria-pressed", String(card.dataset.id === id)));
    const key = String(id || "").replace("s-box:", "");
    all(".s-link").forEach((line) => line.classList.toggle("on", line.dataset.path.split(" ").includes(key)));
  }

  function panel(id) {
    choose(id);
    const box = views[view].boxes[id];
    const side = $("side");
    side.hidden = !box;
    if (!box) { fit(); return; }
    side.replaceChildren();
    const add = (tag, text) => {
      const el = document.createElement(tag);
      el.textContent = text;
      side.append(el);
    };
    add("h2", box.label);
    if (box.apps.length) add("h3", "Containers");
    box.apps.forEach(([name, image, up]) => add("p", `${name}${image ? ` (${image})` : ""}${up ? "" : " - stopped"}`));
    box.details.forEach(([head, text]) => add("p", `${head}: ${text}`));
    fit();
  }

  document.addEventListener("click", (event) => {
    const box = event.target.closest(".box");
    if (box) {
      panel(box.dataset.id);
      highlight(views[view].entries.find((e) => e.box === box.dataset.id && e.boxes.includes(box.dataset.id)));
    } else if (event.target.closest("#views")) {
      panel(null);
      highlight(null);
    }
  });

  all("button[data-view]").forEach((button) => {
    button.addEventListener("click", () => {
      show(button.dataset.view);
      search(false);
    });
  });

  all("input[data-filter]").forEach((input) => {
    input.addEventListener("change", () => {
      all(`.edge[data-flow="${CSS.escape(input.dataset.filter)}"]`).forEach((el) => {
        el.style.display = input.checked ? "" : "none";
      });
    });
  });

  function show(wanted) {
    view = wanted;
    all("button[data-view]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.view === view)));
    all("[data-pane]").forEach((pane) => { pane.hidden = pane.dataset.pane !== view; });
    all("[data-head]").forEach((head) => { head.hidden = head.dataset.head !== view; });
    document.body.classList.toggle("summary", view === "summary");
    document.body.classList.toggle("every", view === "every");
    document.body.classList.toggle("t", ["access", "networks", "overview"].includes(view));
    highlight(null);
    panel(null);
    fit();
  }


  // Grey lines with a moving dot, drawn over a sheet at run time from where its boxes are.
  function painter(sheet) {
    sheet.querySelectorAll("svg.e-lines").forEach((old) => old.remove());
    const base = sheet.getBoundingClientRect();
    const rect = (el) => {
      if (!el) return null;
      const r = el.getBoundingClientRect();
      return { l: r.left - base.left, r: r.right - base.left, t: r.top - base.top,
               b: r.bottom - base.top, x: (r.left + r.right) / 2 - base.left,
               y: (r.top + r.bottom) / 2 - base.top };
    };
    const ns = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(ns, "svg");
    svg.setAttribute("class", "e-lines");
    svg.setAttribute("width", sheet.scrollWidth);
    svg.setAttribute("height", sheet.scrollHeight);
    svg.setAttribute("aria-hidden", "true");
    const quiet = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    let count = 0;
    const round = (pts) => {
      let d = `M${pts[0]}`;
      for (let i = 1; i < pts.length - 1; i++) {
        const [a, b, c] = [pts[i - 1], pts[i], pts[i + 1]];
        const l1 = Math.hypot(b[0] - a[0], b[1] - a[1]), l2 = Math.hypot(c[0] - b[0], c[1] - b[1]);
        const r = Math.min(9, l1 / 2, l2 / 2);
        d += ` L${b[0] + (a[0] - b[0]) / l1 * r},${b[1] + (a[1] - b[1]) / l1 * r}`;
        d += ` Q${b} ${b[0] + (c[0] - b[0]) / l2 * r},${b[1] + (c[1] - b[1]) / l2 * r}`;
      }
      return `${d} L${pts[pts.length - 1]}`;
    };
    const make = (tag, attrs) => {
      const el = document.createElementNS(ns, tag);
      Object.entries(attrs).forEach(([k, v]) => el.setAttribute(k, v));
      svg.append(el);
      return el;
    };
    function line(pts, kind, label, at, hues) {
      if (pts.some((p) => p.some((n) => Number.isNaN(n)))) return;
      const d = round(pts);
      const dash = kind === "tunnel" ? { "stroke-dasharray": "7 5" }
        : kind === "forward" ? { "stroke-dasharray": "2 5", "stroke-linecap": "round" } : {};
      make("path", { d, fill: "none", stroke: "#a6a6a6", "stroke-opacity": ".75", "stroke-width": "1.3", ...dash });
      const e = pts[pts.length - 1], p = pts[pts.length - 2];
      const dx = Math.sign(e[0] - p[0]), dy = Math.sign(e[1] - p[1]);
      make("path", { d: dx ? `M${e[0]} ${e[1]} l${-9 * dx} -5 l0 10z` : `M${e[0]} ${e[1]} l-5 ${-9 * dy} l10 0z`, fill: "#a6a6a6" });
      if (!quiet) {
        const colours = hues && hues.length ? hues : ["#a6a6a6"];
        const dur = 3 + count % 3;
        colours.forEach((colour, n) => {
          const dot = make("circle", { r: 3.4, fill: colour, class: "e-dot" });
          const move = document.createElementNS(ns, "animateMotion");
          move.setAttribute("dur", `${dur}s`);
          move.setAttribute("begin", `-${(count * 0.7 + n * dur / colours.length) % dur}s`);
          move.setAttribute("repeatCount", "indefinite");
          move.setAttribute("path", d);
          dot.append(move);
        });
      }
      count++;
      if (label) {
        const anchor = at[2] || "start";
        const x = at[0] + { start: 6, middle: 0, end: -6 }[anchor];
        const t = make("text", { class: "e-lab", x, y: at[1] - 5, "text-anchor": anchor });
        t.textContent = label;
      }
    }
    return { svg, line, rect };
  }

  // The colours of what a box holds: its categories on the Every app tab, else its server's bar.
  function hues(el) {
    if (!el) return [];
    const own = Array.from(el.querySelectorAll(".e-cat .e-a")).map((a) => a.style.getPropertyValue("--c").trim());
    const cats = Array.from(el.querySelectorAll(".e-cat")).map((c) => {
      const a = c.querySelector(".e-a");
      return a ? a.style.getPropertyValue("--c").trim() : "";
    });
    const list = (cats.length ? cats : own).filter(Boolean);
    if (list.length) return Array.from(new Set(list)).slice(0, 5);
    const bar = getComputedStyle(el).getPropertyValue("--hue").trim();
    return bar ? [bar] : [];
  }

  // The Access, Networks and Overview tabs: the markup lists each line (from, to, kind).
  function flows() {
    const pane = document.querySelector(`[data-pane="${view}"]`);
    const sheet = pane && pane.querySelector(".t-sheet");
    if (!sheet) return;
    const { svg, line, rect } = painter(sheet);
    const specs = all(`[data-pane="${view}"] .t-ln`);
    const seen = { from: {}, to: {} }, total = { from: {}, to: {} };
    const ends = (s) => [s.dataset.from, s.dataset.to].map((id) => rect(sheet.querySelector(`[data-node="${CSS.escape(id)}"]`)));
    // Lines out of the side of a box, or along a row, do not share its bottom edge.
    const spread = (s) => {
      const [a, b] = ends(s);
      return a && b && s.dataset.kind.split(":")[1] !== "trunk" && b.t > a.b + 10;
    };
    const shares = (s, k) => spread(s) && !(k === "from" && s.dataset.kind.split(":")[1] === "side");
    specs.forEach((s) => ["from", "to"].forEach((k) => {
      if (shares(s, k)) total[k][s.dataset[k]] = (total[k][s.dataset[k]] || 0) + 1;
    }));
    specs.forEach((s) => {
      const [a, b] = ends(s);
      if (!a || !b) return;
      const nth = (k) => {
        if (!shares(s, k)) return { i: 0, off: 0 };
        const id = s.dataset[k], i = seen[k][id] || 0;
        seen[k][id] = i + 1;
        return { i, off: (i - (total[k][id] - 1) / 2) * 16 };
      };
      const from = nth("from"), to = nth("to");
      const [kind, how] = s.dataset.kind.split(":");
      let pts, at;
      if (how === "trunk") {
        // Out of the side of the box, along its row, then down to the top of the server.
        const left = b.x < a.x, room = b.r - b.l - 48;
        const edge = left ? b.l + 24 : b.r - 24;
        const stops = Array.from(sheet.querySelectorAll(".e-node")).map(rect)
          .filter((n) => n && n.t > a.b && n.t < b.t);
        let ex = edge;
        stops.forEach((n) => { if (ex > n.l - 14 && ex < n.r + 14 && room > 0) ex = left ? n.l - 14 : n.r + 14; });
        ex = Math.min(b.r - 12, Math.max(b.l + 12, ex));
        const rank = specs.filter((o) => o.dataset.from === s.dataset.from && o.dataset.kind === s.dataset.kind
          && (rect(sheet.querySelector(`[data-node="${CSS.escape(o.dataset.to)}"]`)).x < a.x) === left)
          .map((o) => rect(sheet.querySelector(`[data-node="${CSS.escape(o.dataset.to)}"]`)))
          .sort((p, q) => Math.abs(q.x - a.x) - Math.abs(p.x - a.x)).findIndex((r) => r.x === b.x);
        const y = a.y - 8 + rank * 10, sx = left ? a.l : a.r;
        pts = [[sx, y], [ex, y], [ex, b.t]];
        at = [left ? ex + 4 : sx + 6, y];
        // No room before the box it leaves: the words go the other side of the upright.
        if (left && ex + 54 > a.l) at = [ex, y + 20, "end"];
      } else if (how === "side") {
        const ex = b.x + to.off;
        if (ex > a.r + 140) {
          pts = [[a.r, a.y], [ex, a.y], [ex, b.t]];
          at = [(a.r + b.x) / 2, a.y];
        } else {
          // A target under the front doors: go round them, so neither line nor words hide.
          const sx = a.r + 120, bus = rect(sheet.querySelector(".t-servers")).t - 20;
          pts = [[a.r, a.y], [sx, a.y], [sx, bus], [ex, bus], [ex, b.t]];
          at = [a.r, a.y];
        }
      } else if (b.t > a.b + 10) {
        const sx = Math.min(a.r - 10, Math.max(a.l + 10, a.x + from.off));
        const ex = Math.min(b.r - 10, Math.max(b.l + 10, b.x + to.off));
        const gap = b.t - a.b;
        const bus = gap > 70 ? a.b + 24 + from.i * 12 : a.b + gap / 2;
        // Nearly in line is one upright stroke. Keep under the 16 that lines sharing a bottom edge
        // start apart, or one can land on its neighbour.
        pts = Math.abs(sx - ex) < 9 ? [[ex, a.b], [ex, b.t]] : [[sx, a.b], [sx, bus], [ex, bus], [ex, b.t]];
        at = [Math.min(sx, ex) + 4, bus];
      } else {
        pts = [[a.r, a.y], [b.l, b.y]];
        at = [(a.r + b.l) / 2 - 20, a.y];
        // Boxes too close for the words to sit between them: they go above the row.
        if (b.l - a.r < 112) at = [(a.r + b.l) / 2, Math.min(a.t, b.t), "middle"];
      }
      line(pts, kind, s.textContent, at, hues(sheet.querySelector(`[data-node="${CSS.escape(s.dataset.to)}"]`)));
    });
    sheet.prepend(svg);
  }

  // The Every app tab: grey lines from the front doors into each server, with a moving dot.
  function lines() {
    const sheet = $("e-sheet");
    if (!sheet || view !== "every") return;
    const pills = Array.from(sheet.querySelectorAll(".e-pill"));
    $("e-top").style.marginBottom = `${pills.length * 12 + 40}px`;
    const { svg, line, rect } = painter(sheet);
    const node = (name) => rect(sheet.querySelector(`[data-node="${name}"]`));
    const vis = node("visitors"), cf = node("cloudflare"), rtr = node("router");
    const tr = node("traefik"), cs = node("crowdsec");
    const every = hues(sheet);
    if (vis && cf) line([[vis.x, vis.b], [cf.x, cf.t]], "web", "public DNS", [cf.x, (vis.b + cf.t) / 2 + 4], every);
    if (cf && tr) line([[cf.l + 30, cf.b], [cf.l + 30, cf.b + 22], [tr.r - 60, cf.b + 22], [tr.r - 60, tr.t]], "web", "https", [tr.r - 50, cf.b + 16], hues(sheet.querySelector(".e-tunnel")));
    if (rtr && tr) {
      // With no room along the foot of the line, the words sit beside its upright.
      const at = tr.l - rtr.x < 90 ? [rtr.x, rtr.b + 22] : [rtr.x + 8, tr.y - 6];
      line([[rtr.x, rtr.b], [rtr.x, tr.y], [tr.l, tr.y]], "forward", "port forward", at, every);
    }
    if (tr && cs) line([[tr.r, tr.y], [cs.l, cs.y]], "web");
    const servers = Array.from(sheet.querySelectorAll(".e-server")).map(rect);
    const found = pills.map((el) => {
      const box = el.closest(".e-server");
      return { via: el.dataset.via, p: rect(el), hue: hues(el.closest(".e-rail")), at: Array.from(sheet.querySelectorAll(".e-server")).indexOf(box) };
    });
    const first = found.filter((f) => f.at === 0).sort((a, b) => a.p.y - b.p.y);
    first.forEach((f, i) => {
      const tun = f.via === "tunnel", from = tun ? cf : tr;
      if (!from) return;
      const lane = servers[0].l - 14 - i * 12;
      const bus = tun ? tr.b + 4 : tr.b + 10 * (first.length - i) + 10;
      const sx = tun ? cf.l + 60 + i * 14 : tr.l + 20 + (first.length - i) * 12;
      line([[sx, from.b], [sx, bus], [lane, bus], [lane, f.p.y], [f.p.l - 2, f.p.y]], tun ? "tunnel" : "web", i === 0 ? (tun ? "tunnel" : "route") : "", [lane + 16, bus], f.hue);
    });
    found.filter((f) => f.at > 0).forEach((f, i) => {
      const tun = f.via === "tunnel", from = tun ? cf : tr;
      if (!from) return;
      const lane = servers[f.at].l - 14 - (tun ? 0 : 14);
      // Never lower than the top of the first row, however many servers there are.
      const bus = Math.min(tun ? tr.b + 66 + 10 * f.at : tr.b + 56, servers[0].t - 6);
      const sx = tun ? cf.l + 130 + i * 16 : tr.r - 20;
      line([[sx, from.b], [sx, bus], [lane, bus], [lane, f.p.y], [f.p.l - 2, f.p.y]], tun ? "tunnel" : "web", tun ? "" : "route", [sx + 8, bus], f.hue);
    });
    const back = $("e-backups"), end = back && back.firstElementChild;
    if (servers.length && end) {
      const s = rect($("e-servers")), b = rect(end);
      const x = Math.min(s.l + (s.r - s.l) * 0.3, b.r - 24);
      line([[x, s.b], [x, b.t]], "web", "backups", [x, (s.b + b.t) / 2], hues(end));
    }
    sheet.prepend(svg);
  }

  // Fills the width, but a narrow drawing is not blown up past one and three quarter times.
  function fit() {
    const room = $("views").clientWidth;
    all("#views svg:not(.e-lines)").forEach((svg) => {
      svg.style.width = `${Math.min(room, svg.viewBox.baseVal.width * 1.75) * zoom}px`;
    });
    lines();
    flows();
  }

  // Looks in the open tab first; typing also moves to the first tab that has it.
  function search(move) {
    const wanted = $("search").value.trim().toLowerCase();
    if (!wanted) { highlight(null); panel(null); return; }
    const order = move ? [view, ...views.order.filter((key) => key !== view)] : [view];
    const tests = [(label) => label === wanted];
    if (wanted.length > 1) tests.push((label) => label.includes(wanted));
    for (const test of tests) {
      for (const key of order) {
        const entry = views[key].entries.find((e) => test(e.label.toLowerCase()));
        if (entry) {
          if (key !== view) show(key);
          highlight(entry);
          panel(entry.box);
          return;
        }
      }
    }
    highlight(null);
    panel(null);
  }

  $("search").addEventListener("input", () => search(true));

  all("button[data-zoom]").forEach((button) => {
    button.addEventListener("click", () => {
      const step = { in: zoom * 1.25, out: zoom / 1.25, fit: 1 }[button.dataset.zoom];
      zoom = Math.min(6, Math.max(0.25, step));
      fit();
    });
  });
  window.addEventListener("resize", fit);
  fit();
})();
