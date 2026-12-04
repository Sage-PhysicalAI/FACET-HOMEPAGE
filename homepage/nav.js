/* FACET homepage — left section rail with a single sliding diamond marker.
   The marker glides to whichever item is active: instantly on click, and by
   scroll-spy while the page scrolls. Targets are measured live so asynchronous
   SVG/Plotly renders never drift the marker. */
document.addEventListener("DOMContentLoaded", function () {
  var nav = document.querySelector(".sidenav");
  if (!nav) return;
  var rail = nav.querySelector(".sidenav-rail");
  var marker = nav.querySelector(".marker");
  var links = Array.prototype.slice.call(nav.querySelectorAll("a"));
  var targets = links.map(function (a) { return document.getElementById(a.getAttribute("href").slice(1)); });
  if (!links.length || !marker || !rail) return;

  var current = -1;

  /* Move the marker to the vertical centre of item i, relative to the rail. */
  function placeMarker(i, animate) {
    if (i < 0 || !links[i]) return;
    var railBox = rail.getBoundingClientRect();
    var linkBox = links[i].getBoundingClientRect();
    var y = linkBox.top - railBox.top + linkBox.height / 2;
    if (animate === false) marker.style.transition = "none";
    marker.style.transform = "translateY(" + y.toFixed(1) + "px)";
    if (animate === false) { void marker.offsetWidth; marker.style.transition = ""; }
  }

  function setActive(i, animate) {
    if (i === current) return;
    current = i;
    links.forEach(function (a, j) { a.classList.toggle("on", j === i); });
    placeMarker(i, animate);
  }

  /* Which section owns the viewport right now. */
  function computeActive() {
    var threshold = Math.min(240, window.innerHeight * 0.28);
    var active = 0;
    var atBottom = window.innerHeight + window.scrollY >= document.documentElement.scrollHeight - 24;
    if (atBottom) return links.length - 1;
    for (var i = 0; i < targets.length; i++) {
      if (targets[i] && targets[i].getBoundingClientRect().top <= threshold) active = i;
    }
    return active;
  }

  function update() { setActive(computeActive(), true); }

  /* Click: the marker jumps to the target immediately, then the page scrolls to it.
     A short lock stops the scroll-spy from fighting the smooth scroll in between. */
  var lockUntil = 0;
  links.forEach(function (a, i) {
    a.addEventListener("click", function (e) {
      var el = targets[i];
      if (!el) return;
      e.preventDefault();
      setActive(i, true);
      lockUntil = Date.now() + 700;
      el.scrollIntoView({ behavior: "smooth", block: "start" });
      if (history.replaceState) history.replaceState(null, "", a.getAttribute("href"));
    });
  });

  window.addEventListener("scroll", function () {
    if (Date.now() < lockUntil) return;
    update();
  }, { passive: true });
  window.addEventListener("resize", function () { placeMarker(current, false); update(); });
  window.addEventListener("load", update);

  setActive(computeActive(), false);
});
