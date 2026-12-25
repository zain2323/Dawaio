/** @odoo-module **/

import { WebsiteSale } from "@website_sale/js/website_sale";
import wSaleUtils from "@website_sale/js/website_sale_utils";

const ALLOWED_RX_EXTS = [".pdf", ".jpg", ".jpeg", ".png", ".webp"];
const ALLOWED_RX_MIMES = new Set([
    "application/pdf",
    "image/jpeg",
    "image/png",
    "image/webp",
]);
const MAX_RX_BYTES = 10 * 1024 * 1024; // 10 MB

// ---------------------------------------------------------------------------
// 0. Dark / Light Theme Toggle (persisted in localStorage)
// ---------------------------------------------------------------------------
function initDawaioThemeToggle() {
    const buttons = Array.from(document.querySelectorAll(".dw-theme-toggle"));
    if (!buttons.length) {
        return;
    }

    const applyTheme = (theme) => {
        const isDark = theme === "dark";
        document.documentElement.setAttribute("data-dw-theme", isDark ? "dark" : "light");
        const label = isDark ? "Switch to light mode" : "Switch to dark mode";
        buttons.forEach((btn) => {
            btn.setAttribute("aria-pressed", isDark ? "true" : "false");
            btn.setAttribute("aria-label", label);
            btn.setAttribute("title", label);
        });
    };

    let initial = "light";
    try {
        if (localStorage.getItem("dw_theme") === "dark") {
            initial = "dark";
        }
    } catch {
        // Storage unavailable; stay on default light theme.
    }
    applyTheme(initial);

    buttons.forEach((btn) => {
        btn.addEventListener("click", () => {
            const current = document.documentElement.getAttribute("data-dw-theme");
            const next = current === "dark" ? "light" : "dark";
            try {
                localStorage.setItem("dw_theme", next);
            } catch {
                // Ignore storage quota / private mode restrictions.
            }
            applyTheme(next);
        });
    });
}

// ---------------------------------------------------------------------------
// 1. Dynamic category filter dropdowns (homepage /shop filter widget)
// ---------------------------------------------------------------------------
function initDawaioDropdowns() {
    const dropdowns = Array.from(document.querySelectorAll(".dw-cat-dd"));
    if (!dropdowns.length) {
        return;
    }

    const closeAll = (except) => {
        dropdowns.forEach((dd) => {
            if (dd !== except && dd.open) {
                dd.open = false;
            }
        });
    };

    dropdowns.forEach((dd) => {
        const input = dd.querySelector(".dw-cat-dd-filter");
        const items = Array.from(dd.querySelectorAll(".dw-cat-dd-item"));
        const noMatch = dd.querySelector(".dw-cat-dd-nomatch");

        dd.addEventListener("toggle", () => {
            if (dd.open) {
                closeAll(dd);
                if (input) {
                    input.value = "";
                    items.forEach((el) => {
                        el.hidden = false;
                    });
                    if (noMatch) {
                        noMatch.hidden = true;
                    }
                    window.requestAnimationFrame(() => input.focus());
                }
            }
        });

        if (input) {
            input.addEventListener("input", () => {
                const q = input.value.trim().toLowerCase();
                let visible = 0;
                items.forEach((el) => {
                    const name = el.dataset.name || el.textContent.toLowerCase();
                    const match = !q || name.includes(q);
                    el.hidden = !match;
                    if (match) {
                        visible += 1;
                    }
                });
                if (noMatch) {
                    noMatch.hidden = visible > 0;
                }
            });
        }
    });

    document.addEventListener("click", (ev) => {
        if (!ev.target.closest(".dw-cat-dd")) {
            closeAll(null);
        }
    });

    document.addEventListener("keydown", (ev) => {
        if (ev.key === "Escape") {
            const openDd = dropdowns.find((dd) => dd.open);
            if (openDd) {
                openDd.open = false;
                const trigger = openDd.querySelector("summary");
                if (trigger) {
                    trigger.focus();
                }
            }
        }
    });
}

// ---------------------------------------------------------------------------
// 2. Multi-level horizontal category navigation + nested flyouts + mobile drawer
// ---------------------------------------------------------------------------
function initDawaioCatNav() {
    const nav = document.querySelector(".dw-catnav");
    if (!nav) {
        return;
    }

    const mobileBtn = nav.querySelector(".dw-mobile-cat-btn");
    const isDesktop = () => window.matchMedia("(min-width: 761px)").matches;
    const closeTimers = new WeakMap();

    const clearTimer = (li) => {
        const timer = closeTimers.get(li);
        if (timer) {
            window.clearTimeout(timer);
            closeTimers.delete(li);
        }
    };

    const setExpanded = (li, open) => {
        li.classList.toggle("is-open", open);
        const toggle = li.querySelector(":scope > .dw-nav-head > .dw-nav-toggle, :scope > .dw-nav-subrow > .dw-nav-toggle");
        if (toggle) {
            toggle.setAttribute("aria-expanded", open ? "true" : "false");
        }
    };

    const closeSubtree = (root) => {
        root.querySelectorAll(".is-open").forEach((el) => setExpanded(el, false));
        setExpanded(root, false);
    };

    const adjustSubmenuPosition = (li) => {
        if (!isDesktop()) {
            return;
        }
        const menu = li.querySelector(":scope > .dw-nav-menu");
        if (!menu) {
            return;
        }
        const isFlyout = menu.classList.contains("dw-nav-flyout");
        menu.classList.remove("align-right", "flip-left");
        const rect = menu.getBoundingClientRect();
        if (rect.right > window.innerWidth - 12) {
            menu.classList.add(isFlyout ? "flip-left" : "align-right");
        }
    };

    const branchItems = Array.from(nav.querySelectorAll(".dw-nav-item.has-children, .dw-nav-subitem.has-children"));

    branchItems.forEach((li) => {
        li.addEventListener("mouseenter", () => {
            if (!isDesktop()) {
                return;
            }
            clearTimer(li);
            // Close sibling open menus immediately for crisp switching.
            if (li.parentElement) {
                Array.from(li.parentElement.children).forEach((sib) => {
                    if (sib !== li && sib.classList.contains("is-open")) {
                        clearTimer(sib);
                        closeSubtree(sib);
                    }
                });
            }
            setExpanded(li, true);
            adjustSubmenuPosition(li);
        });

        li.addEventListener("mouseleave", () => {
            if (!isDesktop()) {
                return;
            }
            clearTimer(li);
            const timer = window.setTimeout(() => {
                closeSubtree(li);
            }, 130);
            closeTimers.set(li, timer);
        });

        li.addEventListener("focusin", () => {
            if (isDesktop()) {
                adjustSubmenuPosition(li);
            }
        });

        const toggleBtn = li.querySelector(":scope > .dw-nav-head > .dw-nav-toggle, :scope > .dw-nav-subrow > .dw-nav-toggle");
        if (toggleBtn) {
            toggleBtn.addEventListener("click", (ev) => {
                ev.preventDefault();
                ev.stopPropagation();
                const willOpen = !li.classList.contains("is-open");
                if (li.parentElement) {
                    Array.from(li.parentElement.children).forEach((sib) => {
                        if (sib !== li && sib.classList.contains("is-open")) {
                            closeSubtree(sib);
                        }
                    });
                }
                if (willOpen) {
                    setExpanded(li, true);
                    adjustSubmenuPosition(li);
                } else {
                    closeSubtree(li);
                }
            });
        }
    });

    if (mobileBtn) {
        mobileBtn.addEventListener("click", () => {
            const willOpen = !nav.classList.contains("is-mobile-open");
            nav.classList.toggle("is-mobile-open", willOpen);
            mobileBtn.setAttribute("aria-expanded", willOpen ? "true" : "false");
            if (!willOpen) {
                branchItems.forEach((li) => setExpanded(li, false));
            }
        });
    }

    document.addEventListener("click", (ev) => {
        if (!ev.target.closest(".dw-catnav")) {
            branchItems.forEach((li) => setExpanded(li, false));
            if (nav.classList.contains("is-mobile-open")) {
                nav.classList.remove("is-mobile-open");
                if (mobileBtn) {
                    mobileBtn.setAttribute("aria-expanded", "false");
                }
            }
        }
    });

    document.addEventListener("keydown", (ev) => {
        if (ev.key === "Escape") {
            branchItems.forEach((li) => setExpanded(li, false));
            if (nav.classList.contains("is-mobile-open")) {
                nav.classList.remove("is-mobile-open");
                if (mobileBtn) {
                    mobileBtn.setAttribute("aria-expanded", "false");
                    mobileBtn.focus();
                }
            }
        }
    });
}

// ---------------------------------------------------------------------------
// 3. Prescription Upload Modal & Cart Interception
// ---------------------------------------------------------------------------
function formatBytes(bytes) {
    if (bytes < 1024) {
        return `${bytes} B`;
    }
    if (bytes < 1024 * 1024) {
        return `${(bytes / 1024).toFixed(1)} KB`;
    }
    return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function updateDawaioCartBadge(cartQty) {
    const qty = parseInt(cartQty || 0, 10);
    const cartLink = document.querySelector(".dw-header .dw-cart");
    if (!cartLink) {
        return;
    }
    let badge = cartLink.querySelector(".dw-cart-count");
    if (qty > 0) {
        if (!badge) {
            badge = document.createElement("span");
            badge.className = "dw-cart-count";
            cartLink.appendChild(badge);
        }
        badge.textContent = String(qty);
    } else if (badge) {
        badge.remove();
    }
}

let rxModalApi = null;

function initPrescriptionModal() {
    const modal = document.getElementById("dw-rx-modal");
    const form = document.getElementById("dw-rx-form");
    if (!modal || !form) {
        return null;
    }

    const fileInput = document.getElementById("dw-rx-file-input");
    const dropzone = document.getElementById("dw-rx-dropzone");
    const dropIdle = document.getElementById("dw-rx-drop-idle");
    const preview = document.getElementById("dw-rx-preview");
    const previewImg = document.getElementById("dw-rx-preview-img");
    const previewPdf = document.getElementById("dw-rx-preview-pdf");
    const previewName = document.getElementById("dw-rx-preview-name");
    const previewSize = document.getElementById("dw-rx-preview-size");
    const clearBtn = document.getElementById("dw-rx-clear-file");
    const productWrap = document.getElementById("dw-rx-product-wrap");
    const productNameEl = document.getElementById("dw-rx-product-name");
    const errorEl = document.getElementById("dw-rx-error");
    const submitBtn = document.getElementById("dw-rx-submit");
    const submitLabel = submitBtn.querySelector(".dw-rx-submit-label");

    let currentPayload = null;
    let currentCallbacks = null;
    let selectedFile = null;
    let previewUrl = null;
    let isSubmitting = false;

    const showError = (msg) => {
        if (!msg) {
            errorEl.hidden = true;
            errorEl.textContent = "";
            return;
        }
        errorEl.textContent = msg;
        errorEl.hidden = false;
    };

    const clearPreviewUrl = () => {
        if (previewUrl) {
            URL.revokeObjectURL(previewUrl);
            previewUrl = null;
        }
    };

    const resetFile = () => {
        clearPreviewUrl();
        selectedFile = null;
        fileInput.value = "";
        dropIdle.hidden = false;
        preview.hidden = true;
        previewImg.hidden = true;
        previewImg.removeAttribute("src");
        previewPdf.hidden = true;
        submitBtn.disabled = true;
        showError("");
    };

    const validateFile = (file) => {
        if (!file) {
            return "Please select a prescription file to upload.";
        }
        if (file.size <= 0) {
            return "The selected file is empty.";
        }
        if (file.size > MAX_RX_BYTES) {
            return "Prescription file is too large. Maximum allowed size is 10 MB.";
        }
        const lowerName = (file.name || "").toLowerCase();
        const extOk = ALLOWED_RX_EXTS.some((ext) => lowerName.endsWith(ext));
        const mimeOk = !file.type || ALLOWED_RX_MIMES.has(file.type);
        if (!extOk || !mimeOk) {
            return "Unsupported file type. Please upload a PDF, JPG, PNG, or WEBP file.";
        }
        return null;
    };

    const setFile = (file) => {
        showError("");
        const err = validateFile(file);
        if (err) {
            resetFile();
            showError(err);
            return;
        }
        clearPreviewUrl();
        selectedFile = file;
        previewName.textContent = file.name;
        previewSize.textContent = formatBytes(file.size);
        dropIdle.hidden = true;
        preview.hidden = false;

        const isPdf = file.name.toLowerCase().endsWith(".pdf") || file.type === "application/pdf";
        if (isPdf) {
            previewImg.hidden = true;
            previewPdf.hidden = false;
        } else {
            previewUrl = URL.createObjectURL(file);
            previewImg.src = previewUrl;
            previewImg.hidden = false;
            previewPdf.hidden = true;
        }
        submitBtn.disabled = false;
    };

    const closeModal = () => {
        if (isSubmitting) {
            return;
        }
        modal.hidden = true;
        document.body.classList.remove("dw-modal-open");
        resetFile();
        currentPayload = null;
        currentCallbacks = null;
    };

    const openModal = (payload, callbacks = {}) => {
        currentPayload = payload;
        currentCallbacks = callbacks;
        resetFile();
        if (payload.productName) {
            productNameEl.textContent = payload.productName;
            productWrap.hidden = false;
        } else {
            productWrap.hidden = true;
        }
        submitLabel.textContent = payload.line_id
            ? "Upload Prescription"
            : "Upload & Add to Cart";
        modal.hidden = false;
        document.body.classList.add("dw-modal-open");
        const closeBtn = modal.querySelector(".dw-rx-close");
        if (closeBtn) {
            window.requestAnimationFrame(() => closeBtn.focus());
        }
    };

    fileInput.addEventListener("change", () => {
        if (fileInput.files && fileInput.files.length) {
            setFile(fileInput.files[0]);
        }
    });

    clearBtn.addEventListener("click", (ev) => {
        ev.preventDefault();
        ev.stopPropagation();
        resetFile();
        fileInput.click();
    });

    ["dragenter", "dragover"].forEach((evtName) => {
        dropzone.addEventListener(evtName, (ev) => {
            ev.preventDefault();
            ev.stopPropagation();
            dropzone.classList.add("is-dragover");
        });
    });

    ["dragleave", "drop"].forEach((evtName) => {
        dropzone.addEventListener(evtName, (ev) => {
            ev.preventDefault();
            ev.stopPropagation();
            dropzone.classList.remove("is-dragover");
        });
    });

    dropzone.addEventListener("drop", (ev) => {
        const files = ev.dataTransfer && ev.dataTransfer.files;
        if (files && files.length) {
            setFile(files[0]);
        }
    });

    modal.querySelectorAll("[data-dw-rx-close]").forEach((el) => {
        el.addEventListener("click", closeModal);
    });

    document.addEventListener("keydown", (ev) => {
        if (ev.key === "Escape" && !modal.hidden) {
            closeModal();
        }
    });

    form.addEventListener("submit", async (ev) => {
        ev.preventDefault();
        if (isSubmitting || !currentPayload) {
            return;
        }
        const err = validateFile(selectedFile);
        if (err) {
            showError(err);
            return;
        }

        isSubmitting = true;
        submitBtn.disabled = true;
        const origLabel = submitLabel.textContent;
        submitLabel.textContent = "Uploading...";
        showError("");

        try {
            const fd = new FormData();
            const csrfInput = form.querySelector('input[name="csrf_token"]');
            if (csrfInput && csrfInput.value) {
                fd.append("csrf_token", csrfInput.value);
            }
            fd.append("prescription_file", selectedFile, selectedFile.name);
            fd.append("product_id", String(currentPayload.product_id));
            if (currentPayload.line_id) {
                fd.append("line_id", String(currentPayload.line_id));
            } else {
                fd.append("add_qty", String(currentPayload.add_qty || 1));
            }
            if (currentPayload.product_custom_attribute_values) {
                fd.append(
                    "product_custom_attribute_values",
                    currentPayload.product_custom_attribute_values
                );
            }
            if (currentPayload.no_variant_attribute_values) {
                fd.append(
                    "no_variant_attribute_values",
                    currentPayload.no_variant_attribute_values
                );
            }
            if (currentPayload.express) {
                fd.append("express", "1");
            }

            const resp = await fetch("/dawaio/prescription/upload_and_add", {
                method: "POST",
                body: fd,
                credentials: "same-origin",
            });

            let data = null;
            try {
                data = await resp.json();
            } catch {
                data = null;
            }

            if (!resp.ok || !data || !data.success) {
                showError(
                    (data && data.error) ||
                        "Could not upload prescription. Please try again."
                );
                return;
            }

            updateDawaioCartBadge(data.cart_quantity);
            const callbacks = currentCallbacks || {};
            const stayOnPage = Boolean(currentPayload.stayOnPage);
            const isCartLineUpdate = Boolean(currentPayload.line_id);

            isSubmitting = false;
            closeModal();

            if (isCartLineUpdate) {
                window.location.reload();
            } else if (stayOnPage && typeof callbacks.onStayOnPageSuccess === "function") {
                callbacks.onStayOnPageSuccess(data);
            } else {
                window.location.href = data.redirect_url || "/shop/cart";
            }
        } catch {
            showError("Network error while uploading prescription. Please try again.");
        } finally {
            isSubmitting = false;
            submitLabel.textContent = origLabel;
            submitBtn.disabled = !selectedFile;
        }
    });

    // Intercept homepage quick-add forms for prescription-required products.
    document.addEventListener("submit", (ev) => {
        const cardForm = ev.target.closest('form.dw-add[data-dw-rx-required="1"]');
        if (!cardForm) {
            return;
        }
        ev.preventDefault();
        const productIdInput = cardForm.querySelector('input[name="product_id"]');
        const qtyInput = cardForm.querySelector('input[name="add_qty"]');
        const productId = parseInt(productIdInput ? productIdInput.value : "0", 10);
        if (!productId) {
            return;
        }
        openModal({
            product_id: productId,
            add_qty: parseInt(qtyInput ? qtyInput.value : "1", 10) || 1,
            productName: cardForm.dataset.dwProductName || "",
            express: false,
            stayOnPage: false,
        });
    });

    // Handle "Upload prescription" button on /shop/cart for lines missing a prescription.
    document.addEventListener("click", (ev) => {
        const productUploadBtn = ev.target.closest(".dw-rx-product-upload");
        if (productUploadBtn) {
            ev.preventDefault();
            const productForm = productUploadBtn.closest("#product_details")?.querySelector(
                "form[action='/shop/cart/update']"
            ) || document.querySelector("#product_detail form[action='/shop/cart/update']");
            if (!productForm) {
                return;
            }
            const addToCartBtn = productForm.querySelector("#add_to_cart");
            if (addToCartBtn) {
                if (
                    addToCartBtn.classList.contains("disabled") ||
                    addToCartBtn.hasAttribute("disabled")
                ) {
                    return;
                }
                addToCartBtn.click();
                return;
            }
            const productIdInput = productForm.querySelector(
                'input[name="product_id"]:checked, input[name="product_id"]'
            );
            const qtyInput = productForm.querySelector('input[name="add_qty"]');
            const productId = parseInt(productIdInput ? productIdInput.value : "0", 10);
            if (!productId) {
                return;
            }
            openModal({
                product_id: productId,
                add_qty: parseInt(qtyInput ? qtyInput.value : "1", 10) || 1,
                productName:
                    productUploadBtn.dataset.dwProductName ||
                    productForm.dataset.dwProductName ||
                    document.querySelector("#product_detail h1")?.textContent?.trim() ||
                    "",
                express: false,
                stayOnPage: false,
            });
            return;
        }

        const btn = ev.target.closest(".dw-cart-rx-upload-btn");
        if (!btn) {
            return;
        }
        ev.preventDefault();
        const lineId = parseInt(btn.dataset.dwRxLineId || "0", 10);
        const productId = parseInt(btn.dataset.dwProductId || "0", 10);
        if (!lineId || !productId) {
            return;
        }
        openModal({
            line_id: lineId,
            product_id: productId,
            productName: btn.dataset.dwProductName || "",
            express: false,
            stayOnPage: false,
        });
    });

    return { openModal };
}

function getRxModal() {
    if (!rxModalApi) {
        rxModalApi = initPrescriptionModal();
    }
    return rxModalApi;
}

// ---------------------------------------------------------------------------
// 4. Patch Odoo WebsiteSale widget so product page & /shop grid intercept Rx products
// ---------------------------------------------------------------------------
WebsiteSale.include({
    _onChangeCombination(ev, $parent, combination) {
        const res = this._super(...arguments);
        if (combination && typeof combination.prescription_required !== "undefined") {
            const $form = $parent.closest("form[action='/shop/cart/update']");
            if ($form.length) {
                $form.attr("data-dw-rx-required", combination.prescription_required ? "1" : "0");
            }
        }
        return res;
    },

    _submitForm() {
        const $form = this.$form;
        const rxRequired = Boolean(
            $form && $form.length && $form.attr("data-dw-rx-required") === "1"
        );
        if (!rxRequired) {
            return this._super(...arguments);
        }

        const modalApi = getRxModal();
        if (!modalApi) {
            return this._super(...arguments);
        }

        const root = this.rootProduct || {};
        const params = {
            product_id: root.product_id,
            add_qty: root.quantity || 1,
            product_custom_attribute_values: JSON.stringify(
                root.product_custom_attribute_values || []
            ),
            no_variant_attribute_values: JSON.stringify(
                root.no_variant_attribute_values || []
            ),
            express: Boolean(this.isBuyNow),
            stayOnPage: Boolean(this.stayOnPageOption && !this.isBuyNow),
            productName:
                $form.attr("data-dw-product-name") ||
                document.querySelector("#product_detail h1")?.textContent?.trim() ||
                "",
        };

        modalApi.openModal(params, {
            onStayOnPageSuccess: (data) => {
                if (data.cart_quantity) {
                    wSaleUtils.updateCartNavBar(data);
                }
                if (data.notification_info) {
                    wSaleUtils.showCartNotification(
                        this.call.bind(this),
                        data.notification_info
                    );
                }
            },
        });
        return Promise.resolve();
    },
});

function initAll() {
    initDawaioThemeToggle();
    initDawaioDropdowns();
    initDawaioCatNav();
    getRxModal();
}

if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initAll);
} else {
    initAll();
}
