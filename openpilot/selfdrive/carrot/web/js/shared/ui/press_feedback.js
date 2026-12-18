"use strict";

// Global press feedback for Web UI buttons (desktop + mobile touch).
(function () {
  var root = document.documentElement;
  var reduceMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)");
  if (reduceMotion && reduceMotion.matches) return;

  var TARGET_SELECTOR = [
    "button",
    "[role='button']",
    "a[href]",
    "[role='tab']",
    "[role='menuitem']",
    "[role='option']",
    "[onclick]",
    "summary"
  ].join(", ");

  var SKIP_SELECTOR = [
    "input",
    "textarea",
    "select",
    "option",
    "[contenteditable='']",
    "[contenteditable='true']",
    "[disabled]",
    "[aria-disabled='true']",
    ".disabled",
    ".c-switch",
    "[role='switch']",
    "[role='slider']",
    "[role='checkbox']",
    "[role='radio']",
    "[role='textbox']",
    "[data-press-fx='off']",
    "[class*='backdrop']",
    "[class*='Backdrop']",
    "[class*='scrim']",
    "[class*='Scrim']"
  ].join(", ");

  var PRESSED_SCALE = 0.93;
  var PRESSED_FILTER = "brightness(1.35)";
  var spring = "cubic-bezier(0.34, 1.56, 0.64, 1)";
  var active = Object.create ? Object.create(null) : {};
  var layer = null;
  var supportsAnimate = typeof Element.prototype.animate === "function";

  root.classList.add("press-fx");
  if (!supportsAnimate) root.classList.add("press-fx-fallback");

  // Inject the feedback CSS here too, so standalone pages that do not load
  // base.css (models.html / navigation.html) and cached CSS still work.
  (function ensureStyle() {
    if (document.getElementById("press-fx-style")) return;
    var style = document.createElement("style");
    style.id = "press-fx-style";
    style.textContent = [
      "#press-fx-layer{position:fixed;top:0;right:0;bottom:0;left:0;width:100%;height:100%;z-index:2147482600;overflow:hidden;pointer-events:none;contain:none;}",
      ".press-fx-ripple{position:absolute;border-radius:50%;background:radial-gradient(circle at center,rgba(255,255,255,0.5) 0%,rgba(255,255,255,0.28) 42%,rgba(255,255,255,0) 72%);transform:scale(0.22);opacity:0.95;pointer-events:none;will-change:transform,opacity;animation:press-fx-ripple 500ms cubic-bezier(0.2,0.7,0.3,1) forwards;}",
      "@keyframes press-fx-ripple{0%{transform:scale(0.22);opacity:0.95;}60%{opacity:0.6;}100%{transform:scale(1);opacity:0;}}",
      "html.press-fx .press-fx-down{transform:scale(0.93) !important;filter:brightness(1.35) !important;}",
      "html.press-fx-fallback button:not(:disabled):not([data-press-fx='off']),html.press-fx-fallback [role='button']:not([aria-disabled='true']):not([data-press-fx='off']),html.press-fx-fallback a[href],html.press-fx-fallback [role='tab'],html.press-fx-fallback [role='menuitem'],html.press-fx-fallback [role='option'],html.press-fx-fallback [onclick],html.press-fx-fallback summary{transition:transform 360ms cubic-bezier(0.34,1.56,0.64,1),filter 360ms cubic-bezier(0.34,1.56,0.64,1);}",
      "html.press-fx-fallback .press-fx-down{transition:transform 95ms cubic-bezier(0.2,0,0,1),filter 95ms cubic-bezier(0.2,0,0,1) !important;}",
      "html:not(.press-fx) button:not(:disabled):not([class*='backdrop']):not([class*='Backdrop']):not([data-press-fx='off']):active,html:not(.press-fx) [role='button']:not([aria-disabled='true']):not([class*='backdrop']):not([class*='Backdrop']):not([data-press-fx='off']):active,html:not(.press-fx) .btn:not(:disabled):active,html:not(.press-fx) .smallBtn:not(:disabled):active{transform:scale(0.93);filter:brightness(1.3);}",
      "@media (prefers-reduced-motion: reduce){.press-fx-ripple{display:none;}}"
    ].join("\n");
    (document.head || document.documentElement).appendChild(style);
  })();

  function matches(el, selector) {
    var fn = el.matches || el.webkitMatchesSelector || el.msMatchesSelector;
    return fn ? fn.call(el, selector) : false;
  }

  function closest(el, selector) {
    if (!el || el.nodeType !== 1) return null;
    if (el.closest) return el.closest(selector);
    var node = el;
    while (node && node.nodeType === 1) {
      if (matches(node, selector)) return node;
      node = node.parentElement;
    }
    return null;
  }

  function isBlocked(el) {
    return Boolean(el && closest(el, SKIP_SELECTOR));
  }

  function findTarget(node) {
    if (!node || node.nodeType !== 1) return null;
    if (isBlocked(node)) return null;

    var match = closest(node, TARGET_SELECTOR);
    if (match) return isBlocked(match) ? null : match;

    // Clickable cards / rows / tiles that are plain <div>/<li>/<span>.
    var el = node;
    var depth = 0;
    while (el && el !== document.body && el !== root && depth < 6) {
      var style = window.getComputedStyle(el);
      if (style.cursor === "pointer" && style.pointerEvents !== "none") {
        var rect = el.getBoundingClientRect();
        var area = rect.width * rect.height;
        var viewportArea = Math.max(1, window.innerWidth * window.innerHeight);
        if (area <= Math.max(90000, viewportArea * 0.28)) return el;
      }
      el = el.parentElement;
      depth += 1;
    }
    return null;
  }

  function getLayer() {
    if (layer && layer.parentNode) return layer;
    layer = document.createElement("div");
    layer.id = "press-fx-layer";
    layer.setAttribute("aria-hidden", "true");
    document.body.appendChild(layer);
    return layer;
  }

  function spawnRipple(el, x, y) {
    try {
      var host = getLayer();
      var rect = el.getBoundingClientRect ? el.getBoundingClientRect() : { left: 0, top: 0, width: 48, height: 48 };
      var width = rect.width || 48;
      var height = rect.height || 48;
      var size = Math.round(Math.max(64, Math.min(240, Math.max(width, height) * 1.2)));
      var vw = window.innerWidth || 0;
      var vh = window.innerHeight || 0;
      var px = typeof x === "number" && isFinite(x) ? Math.max(0, Math.min(vw, x)) : rect.left + width / 2;
      var py = typeof y === "number" && isFinite(y) ? Math.max(0, Math.min(vh, y)) : rect.top + height / 2;
      var ripple = document.createElement("span");
      ripple.className = "press-fx-ripple";
      ripple.style.left = px + "px";
      ripple.style.top = py + "px";
      ripple.style.width = size + "px";
      ripple.style.height = size + "px";
      ripple.style.marginLeft = (-size / 2) + "px";
      ripple.style.marginTop = (-size / 2) + "px";
      host.appendChild(ripple);
      var done = false;
      var cleanup = function () {
        if (done) return;
        done = true;
        if (ripple.parentNode) ripple.parentNode.removeChild(ripple);
      };
      ripple.addEventListener("animationend", cleanup, { once: true });
      window.setTimeout(cleanup, 750);
    } catch (err) {}
  }

  var keyframes = {
    up: [
      { transform: "scale(1)", filter: "brightness(1)" },
      { transform: "scale(" + PRESSED_SCALE + ")", filter: PRESSED_FILTER }
    ],
    release: [
      { transform: "scale(" + PRESSED_SCALE + ")", filter: PRESSED_FILTER },
      { transform: "scale(1)", filter: "brightness(1)" }
    ]
  };

  function press(el, id, x, y) {
    if (Object.prototype.hasOwnProperty.call(active, id)) return;
    var anim = null;
    var usedClass = false;
    if (supportsAnimate) {
      try {
        anim = el.animate(keyframes.up, {
          duration: 95,
          easing: "cubic-bezier(0.2, 0, 0, 1)",
          fill: "forwards"
        });
      } catch (err) {
        anim = null;
      }
    }
    if (!anim) {
      usedClass = true;
      root.classList.add("press-fx-fallback");
      el.classList.add("press-fx-down");
    }
    active[id] = { el: el, anim: anim, usedClass: usedClass };
    spawnRipple(el, x, y);
  }

  function release(id) {
    if (!Object.prototype.hasOwnProperty.call(active, id)) return;
    var record = active[id];
    delete active[id];
    var el = record.el;
    if (record.anim) {
      try { record.anim.cancel(); } catch (err) {}
      try {
        el.animate(keyframes.release, { duration: 360, easing: spring });
      } catch (err) {}
    }
    if (record.usedClass) {
      el.classList.remove("press-fx-down");
    }
  }

  function releaseAll() {
    var ids = [];
    for (var key in active) {
      if (Object.prototype.hasOwnProperty.call(active, key)) ids.push(key);
    }
    for (var i = 0; i < ids.length; i++) release(ids[i]);
  }

  var pointerEventsSeen = false;
  var lastTouchAt = 0;

  document.addEventListener("pointerdown", function (event) {
    pointerEventsSeen = true;
    if (event.pointerType === "mouse" && event.button !== 0) return;
    if (event.isPrimary === false) return;
    var el = findTarget(event.target);
    if (!el) return;
    press(el, "p:" + event.pointerId, event.clientX, event.clientY);
  }, true);

  document.addEventListener("pointerup", function (event) {
    release("p:" + event.pointerId);
  }, true);
  document.addEventListener("pointercancel", function (event) {
    release("p:" + event.pointerId);
  }, true);

  // Touch fallback for older mobile browsers / in-app WebViews.
  document.addEventListener("touchstart", function (event) {
    if (pointerEventsSeen) return;
    lastTouchAt = Date.now();
    var touches = event.changedTouches || [];
    for (var i = 0; i < touches.length; i++) {
      var touch = touches[i];
      var el = findTarget(touch.target);
      if (el) press(el, "t:" + touch.identifier, touch.clientX, touch.clientY);
    }
  }, { capture: true, passive: true });

  document.addEventListener("touchend", function (event) {
    var touches = event.changedTouches || [];
    for (var i = 0; i < touches.length; i++) release("t:" + touches[i].identifier);
  }, { capture: true, passive: true });
  document.addEventListener("touchcancel", function (event) {
    var touches = event.changedTouches || [];
    for (var i = 0; i < touches.length; i++) release("t:" + touches[i].identifier);
  }, { capture: true, passive: true });

  // Mouse fallback for browsers without Pointer Events.
  document.addEventListener("mousedown", function (event) {
    if (pointerEventsSeen || event.button !== 0) return;
    if (Date.now() - lastTouchAt < 700) return;
    var el = findTarget(event.target);
    if (el) press(el, "m:0", event.clientX, event.clientY);
  }, true);
  document.addEventListener("mouseup", function (event) {
    if (pointerEventsSeen || event.button !== 0) return;
    release("m:0");
  }, true);

  window.addEventListener("blur", releaseAll);
  document.addEventListener("visibilitychange", function () {
    if (document.hidden) releaseAll();
  });

  // Keyboard activation (Enter / Space).
  var KEY_ID = "keyboard";
  function isActivationKey(key) {
    return key === "Enter" || key === " " || key === "Spacebar";
  }
  document.addEventListener("keydown", function (event) {
    if (event.repeat || !isActivationKey(event.key)) return;
    var el = findTarget(event.target);
    if (el) press(el, KEY_ID, NaN, NaN);
  }, true);
  document.addEventListener("keyup", function (event) {
    if (isActivationKey(event.key)) release(KEY_ID);
  }, true);
})();
