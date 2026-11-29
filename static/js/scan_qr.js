/* AttendAI QR scanner. Kept external so the strict CSP can block inline scripts. */
(function () {
    "use strict";

    function submitDirectQrForm() {
        const form = document.getElementById("direct-qr-form");
        if (form) {
            // requestSubmit preserves native validation and submit handlers.
            form.requestSubmit();
        }
    }

    function initScanner(scriptElement) {
        const status = document.getElementById("scan-status");
        const reader = document.getElementById("reader");
        if (!status || !reader) return;

        if (typeof window.Html5QrcodeScanner !== "function") {
            status.textContent = "QR scanner library could not load. Check your internet connection and refresh.";
            status.classList.remove("alert-info");
            status.classList.add("alert-danger");
            return;
        }

        let scannerStarted = false;
        const verifyUrl = scriptElement && scriptElement.dataset.verifyUrl;
        const csrfMeta = document.querySelector('meta[name="csrf-token"]');

        function onScanSuccess(decodedText) {
            if (scannerStarted) return;
            scannerStarted = true;
            status.textContent = "QR detected. Verifying...";

            try {
                const scannedUrl = new URL(decodedText, window.location.origin);
                const pathParts = scannedUrl.pathname.split("/").filter(Boolean);
                const token = scannedUrl.searchParams.get("token") || pathParts[pathParts.length - 1];
                if (!token || token === "scan" || !verifyUrl || !csrfMeta) {
                    throw new Error("Invalid QR token or missing verification configuration");
                }

                const form = document.createElement("form");
                form.method = "POST";
                form.action = verifyUrl;

                const csrf = document.createElement("input");
                csrf.type = "hidden";
                csrf.name = "csrf_token";
                csrf.value = csrfMeta.content;
                form.appendChild(csrf);

                const tokenInput = document.createElement("input");
                tokenInput.type = "hidden";
                tokenInput.name = "qr_token";
                tokenInput.value = token;
                form.appendChild(tokenInput);

                document.body.appendChild(form);
                form.requestSubmit();
            } catch (error) {
                scannerStarted = false;
                status.textContent = "Invalid QR code. Please scan the attendance QR displayed by your teacher.";
            }
        }

        function onScanFailure() {
            // html5-qrcode calls this continuously while searching; no UI update needed.
        }

        try {
            const scanner = new window.Html5QrcodeScanner("reader", {
                fps: 10,
                qrbox: { width: 250, height: 250 }
            }, false);
            scanner.render(onScanSuccess, onScanFailure);
        } catch (error) {
            status.textContent = "Unable to start the QR scanner. Allow camera access and refresh the page.";
            status.classList.remove("alert-info");
            status.classList.add("alert-danger");
        }
    }

    document.addEventListener("DOMContentLoaded", function () {
        const scriptElement = document.querySelector('script[src*="scan_qr.js"]');
        if (scriptElement && scriptElement.dataset.directSubmit === "true") {
            submitDirectQrForm();
            return;
        }
        initScanner(scriptElement);
    });
}());
