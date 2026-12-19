/* HomeService Platform Vanilla JS helpers (Fetch API polling & Geolocation) */
(function () {
    "use strict";

    function getCookie(name) {
        const value = `; ${document.cookie}`;
        const parts = value.split(`; ${name}=`);
        if (parts.length === 2) return parts.pop().split(";").shift();
        return "";
    }

    window.HS = {
        getCsrfToken: function () {
            const el = document.querySelector("[name=csrfmiddlewaretoken]");
            return (el && el.value) || getCookie("csrftoken");
        },

        startVisibilityPolling: function (callback, intervalMs) {
            let timer = null;
            function tick() {
                if (document.visibilityState === "visible") {
                    callback();
                }
            }
            function start() {
                if (!timer) {
                    timer = setInterval(tick, intervalMs);
                }
            }
            function stop() {
                if (timer) {
                    clearInterval(timer);
                    timer = null;
                }
            }
            document.addEventListener("visibilitychange", function () {
                if (document.visibilityState === "visible") {
                    tick();
                    start();
                } else {
                    stop();
                }
            });
            start();
            return stop;
        },

        requestLocation: function (onSuccess, onError) {
            if (!navigator.geolocation) {
                if (onError) onError("Browser geolocation is not supported.");
                return;
            }
            navigator.geolocation.getCurrentPosition(
                function (pos) {
                    onSuccess(pos.coords.latitude.toFixed(6), pos.coords.longitude.toFixed(6));
                },
                function (err) {
                    if (onError) onError(err.message || "Location permission denied.");
                },
                { enableHighAccuracy: true, timeout: 8000 }
            );
        }
    };

    document.addEventListener("DOMContentLoaded", function () {
        document.querySelectorAll(".toast").forEach(function (toastEl) {
            if (window.bootstrap && window.bootstrap.Toast) {
                new window.bootstrap.Toast(toastEl, { delay: 4000 }).show();
            } else {
                setTimeout(function () { toastEl.classList.remove("show"); }, 4000);
            }
        });

        const badge = document.getElementById("hs-notif-badge");
        if (badge) {
            window.HS.startVisibilityPolling(function () {
                fetch("/api/notifications/", { headers: { "X-Requested-With": "XMLHttpRequest" } })
                    .then(function (r) { return r.ok ? r.json() : null; })
                    .then(function (data) {
                        if (!data) return;
                        badge.textContent = data.unread_count;
                        badge.style.display = data.unread_count > 0 ? "inline-block" : "none";
                    })
                    .catch(function () {});
            }, 15000);
        }
    });
})();
